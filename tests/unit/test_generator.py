"""Unit, contract, and CLI tests for the deterministic RequestGenerator."""

import copy
import subprocess
import sys
from pathlib import Path
from typing import Any, Final

import pytest

from main import main as cli_main
from src.constants import (
    CLI_EXIT_ERROR,
    CLI_EXIT_OK,
    CSV_ENCODING,
    EXAMPLE_CONFIG_PATH,
    HALF_FACTOR,
    PROJECT_ROOT,
    STRESS_BURST_CENTERS,
    STRESS_BURST_WINDOW_FRACTION,
)
from src.generator import RequestGenerator, TrafficProfile
from src.models import SimulationConfig
from src.validation import ContractValidator

TEST_COUNT_STANDARD: Final[int] = 200
TEST_COUNT_SMALL: Final[int] = 25
TEST_DURATION_S: Final[float] = 300.0
ZERO_DURATION_S: Final[float] = 0.0
ALT_SEED: Final[int] = 999
EXPECTED_MIN_PEAK_RATIO: Final[float] = 0.65
EXPECTED_MIN_BURST_RATIO: Final[float] = 0.55
EXPECTED_MIN_INTERFLOOR_RATIO: Final[float] = 0.35
LOBBY_FLOOR: Final[int] = 0
INVALID_COUNT_ZERO: Final[int] = 0
NEGATIVE_DURATION_S: Final[float] = -10.0
BURST_BOUNDARY_TOLERANCE_S: Final[float] = 1.0
FIRST_ELEVATOR_IDX: Final[int] = 0
DISJOINT_LOW_MAX: Final[int] = 9
DISJOINT_LOW_MIN: Final[int] = -2


@pytest.fixture(scope="module")
def validator() -> ContractValidator:
    """
    Provide a shared ContractValidator for generator verification.

    Input:
        None.
    Output:
        ContractValidator: Initialized strict contract validator.
    """
    return ContractValidator()


@pytest.fixture(scope="module")
def ariel_config(validator: ContractValidator) -> SimulationConfig:
    """
    Load and validate the canonical Ariel Tower SimulationConfig.

    Input:
        validator (ContractValidator): Shared contract validator.
    Output:
        SimulationConfig: Validated Ariel Tower configuration.
    """
    return validator.validate_config_file(EXAMPLE_CONFIG_PATH)


@pytest.mark.unit
def test_generator_is_bit_deterministic_for_same_seed(
    ariel_config: SimulationConfig,
    validator: ContractValidator,
    tmp_path: Path,
) -> None:
    """
    Verify identical seeds produce byte-identical requests.csv files while
    different seeds produce distinct streams.

    Input:
        ariel_config (SimulationConfig): Validated Ariel Tower config.
        validator (ContractValidator): Strict contract validator.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if determinism fails.
    """
    gen_a = RequestGenerator(ariel_config)
    gen_b = RequestGenerator(ariel_config)
    gen_alt = RequestGenerator(ariel_config, seed=ALT_SEED)

    reqs_a = gen_a.generate(
        count=TEST_COUNT_SMALL,
        duration_s=TEST_DURATION_S,
        profile=TrafficProfile.MIXED,
    )
    reqs_b = gen_b.generate(
        count=TEST_COUNT_SMALL,
        duration_s=TEST_DURATION_S,
        profile=TrafficProfile.MIXED,
    )
    reqs_alt = gen_alt.generate(
        count=TEST_COUNT_SMALL,
        duration_s=TEST_DURATION_S,
        profile=TrafficProfile.MIXED,
    )

    csv_a = tmp_path / "run_a.csv"
    csv_b = tmp_path / "run_b.csv"
    RequestGenerator.write_requests_csv(reqs_a, csv_a)
    RequestGenerator.write_requests_csv(reqs_b, csv_b)

    assert csv_a.read_text(encoding=CSV_ENCODING) == csv_b.read_text(
        encoding=CSV_ENCODING
    )
    assert reqs_a != reqs_alt

    reloaded = RequestGenerator.read_requests_csv(csv_a, ariel_config, validator)
    assert reloaded == reqs_a


@pytest.mark.unit
def test_traffic_profiles_exhibit_expected_distributions(
    ariel_config: SimulationConfig,
    validator: ContractValidator,
    tmp_path: Path,
) -> None:
    """
    Verify morning_up_peak, evening_down_peak, mixed, and stress_test profiles
    follow their intended lobby/inter-floor and burst distributions and remain
    100% contract valid.

    Input:
        ariel_config (SimulationConfig): Validated Ariel Tower office config.
        validator (ContractValidator): Strict contract validator.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if profile statistics violate expectations.
    """
    gen = RequestGenerator(ariel_config)

    morning = gen.generate(
        count=TEST_COUNT_STANDARD,
        duration_s=TEST_DURATION_S,
        profile=TrafficProfile.MORNING_UP_PEAK,
    )
    morning_from_lobby = sum(1 for r in morning if r.src == LOBBY_FLOOR)
    assert morning_from_lobby / len(morning) >= EXPECTED_MIN_PEAK_RATIO

    evening = gen.generate(
        count=TEST_COUNT_STANDARD,
        duration_s=TEST_DURATION_S,
        profile=TrafficProfile.EVENING_DOWN_PEAK,
    )
    evening_to_lobby = sum(1 for r in evening if r.dst == LOBBY_FLOOR)
    assert evening_to_lobby / len(evening) >= EXPECTED_MIN_PEAK_RATIO

    mixed = gen.generate(
        count=TEST_COUNT_STANDARD,
        duration_s=TEST_DURATION_S,
        profile=TrafficProfile.MIXED,
    )
    interfloor = sum(
        1 for r in mixed if r.src != LOBBY_FLOOR and r.dst != LOBBY_FLOOR
    )
    assert interfloor / len(mixed) >= EXPECTED_MIN_INTERFLOOR_RATIO

    stress = gen.generate(
        count=TEST_COUNT_STANDARD,
        duration_s=TEST_DURATION_S,
        profile=TrafficProfile.STRESS_TEST,
    )
    half_win = STRESS_BURST_WINDOW_FRACTION * HALF_FACTOR * TEST_DURATION_S
    in_burst = sum(
        1
        for r in stress
        if any(
            abs(r.time_s - center * TEST_DURATION_S)
            <= half_win + BURST_BOUNDARY_TOLERANCE_S
            for center in STRESS_BURST_CENTERS
        )
    )
    assert in_burst / len(stress) >= EXPECTED_MIN_BURST_RATIO

    # Every profile CSV must pass full Section-11 & Section-13 validation
    for profile, reqs in (
        (TrafficProfile.MORNING_UP_PEAK, morning),
        (TrafficProfile.EVENING_DOWN_PEAK, evening),
        (TrafficProfile.MIXED, mixed),
        (TrafficProfile.STRESS_TEST, stress),
    ):
        out_path = tmp_path / f"{profile.value}.csv"
        RequestGenerator.write_requests_csv(reqs, out_path)
        validated = validator.validate_requests_csv(out_path, ariel_config)
        assert len(validated) == TEST_COUNT_STANDARD


@pytest.mark.contract
def test_zoned_disjoint_elevators_never_generate_unservable_trips(
    example_config_dict: dict[str, Any],
    validator: ContractValidator,
    tmp_path: Path,
) -> None:
    """
    Verify RequestGenerator filters strictly to co-servable (src, dst) pairs in
    buildings with disjoint elevator banks (Section 13 Rule #6).

    Input:
        example_config_dict (dict[str, Any]): Base config dictionary.
        validator (ContractValidator): Strict contract validator.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if any unservable trip is generated.
    """
    disjoint_raw = copy.deepcopy(example_config_dict)
    disjoint_raw["building"]["elevators"][FIRST_ELEVATOR_IDX]["floors"] = {
        "min": DISJOINT_LOW_MIN,
        "max": DISJOINT_LOW_MAX,
    }
    disjoint_cfg = validator.validate_config_dict(disjoint_raw)

    gen = RequestGenerator(disjoint_cfg)
    for profile in TrafficProfile:
        reqs = gen.generate(
            count=TEST_COUNT_STANDARD,
            duration_s=TEST_DURATION_S,
            profile=profile,
        )
        csv_path = tmp_path / f"disjoint_{profile.value}.csv"
        RequestGenerator.write_requests_csv(reqs, csv_path)
        validated = validator.validate_requests_csv(csv_path, disjoint_cfg)
        assert len(validated) == TEST_COUNT_STANDARD
        for req in validated:
            assert disjoint_cfg.building.eligible_elevators(req.src, req.dst)


@pytest.mark.unit
def test_generator_edge_cases_zero_duration_and_invalid_inputs(
    example_config_dict: dict[str, Any],
    ariel_config: SimulationConfig,
    validator: ContractValidator,
    tmp_path: Path,
) -> None:
    """
    Verify tie-breaking at duration_s=0.0 obeys Section 11 (time_s, request_id)
    ordering, and invalid buildings/parameters raise clear ValueErrors.

    Input:
        example_config_dict (dict[str, Any]): Base config dictionary.
        ariel_config (SimulationConfig): Validated Ariel Tower config.
        validator (ContractValidator): Strict contract validator.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if edge cases are mishandled.
    """
    gen = RequestGenerator(ariel_config)
    tied = gen.generate(
        count=TEST_COUNT_SMALL,
        duration_s=ZERO_DURATION_S,
        profile=TrafficProfile.MIXED,
    )
    tied_csv = tmp_path / "tied.csv"
    RequestGenerator.write_requests_csv(tied, tied_csv)
    validated = validator.validate_requests_csv(tied_csv, ariel_config)
    assert len(validated) == TEST_COUNT_SMALL

    with pytest.raises(ValueError):
        gen.generate(count=INVALID_COUNT_ZERO, duration_s=TEST_DURATION_S)

    with pytest.raises(ValueError):
        gen.generate(count=TEST_COUNT_SMALL, duration_s=NEGATIVE_DURATION_S)

    # Single-floor building has zero valid src != dst pairs
    one_floor_raw = copy.deepcopy(example_config_dict)
    one_floor_raw["building"]["floors"] = [LOBBY_FLOOR]
    one_floor_raw["building"]["metadata"]["lobby_floor"] = LOBBY_FLOOR
    one_floor_raw["building"]["elevators"] = [
        one_floor_raw["building"]["elevators"][FIRST_ELEVATOR_IDX]
    ]
    one_floor_raw["building"]["elevators"][FIRST_ELEVATOR_IDX]["floors"] = [
        LOBBY_FLOOR
    ]
    one_floor_raw["building"]["elevators"][FIRST_ELEVATOR_IDX][
        "initial_floor"
    ] = LOBBY_FLOOR
    one_floor_cfg = validator.validate_config_dict(one_floor_raw)
    with pytest.raises(ValueError):
        RequestGenerator(one_floor_cfg)


@pytest.mark.e2e
def test_cli_generate_command_end_to_end(
    ariel_config: SimulationConfig,
    validator: ContractValidator,
    tmp_path: Path,
) -> None:
    """
    Verify 'python main.py generate' produces a strictly valid requests.csv
    and returns non-zero on invalid inputs.

    Input:
        ariel_config (SimulationConfig): Validated Ariel Tower config.
        validator (ContractValidator): Strict contract validator.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if CLI execution fails.
    """
    out_csv = tmp_path / "cli_requests.csv"
    proc = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "main.py"),
            "generate",
            "--config",
            str(EXAMPLE_CONFIG_PATH),
            "--output",
            str(out_csv),
            "--count",
            str(TEST_COUNT_SMALL),
            "--duration",
            str(TEST_DURATION_S),
            "--profile",
            TrafficProfile.MORNING_UP_PEAK.value,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == CLI_EXIT_OK, proc.stderr
    assert out_csv.is_file()
    validated = validator.validate_requests_csv(out_csv, ariel_config)
    assert len(validated) == TEST_COUNT_SMALL

    # Invalid count returns CLI_EXIT_ERROR cleanly without traceback crash
    bad_code = cli_main(
        [
            "generate",
            "--config",
            str(EXAMPLE_CONFIG_PATH),
            "--output",
            str(tmp_path / "unused.csv"),
            "--count",
            str(INVALID_COUNT_ZERO),
        ]
    )
    assert bad_code == CLI_EXIT_ERROR
