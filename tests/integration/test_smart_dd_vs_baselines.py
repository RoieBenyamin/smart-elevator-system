"""Comparative integration and CLI tests proving Smart DD beats FCFS and SCAN."""

import subprocess
import sys
from pathlib import Path
from typing import Any, Final

import pytest

from src.algorithms import AlgorithmFactory
from src.constants import (
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
    CLI_EXIT_OK,
    CSV_ENCODING,
    EXAMPLE_CONFIG_PATH,
    PROJECT_ROOT,
)
from src.generator import RequestGenerator, TrafficProfile
from src.models import SimulationConfig
from src.simulator import SimulationEngine
from src.validation import ContractValidator

OFFICE_CAR_COUNT: Final[int] = 4
OFFICE_MIN_FLOOR: Final[int] = 0
OFFICE_MAX_FLOOR: Final[int] = 20
BENCH_REQUEST_COUNT: Final[int] = 80
BENCH_DURATION_S: Final[float] = 240.0
CLI_REQUEST_COUNT: Final[int] = 25
CLI_DURATION_S: Final[float] = 150.0
EVENTS_PER_REQUEST: Final[int] = 3
MULTI_SEEDS: Final[tuple[int, ...]] = (1, 7, 42)


def _make_four_car_office_config() -> SimulationConfig:
    """
    Construct a 4-elevator 20-story Destination Dispatch office tower config.

    Input:
        None.
    Output:
        SimulationConfig: Validated 4-elevator SimulationConfig.
    """
    raw: dict[str, Any] = {
        "seed": 42,
        "building": {
            "name": "Destination Dispatch Tower",
            "floors": {"min": OFFICE_MIN_FLOOR, "max": OFFICE_MAX_FLOOR},
            "metadata": {
                "building_type": "office",
                "lobby_floor": OFFICE_MIN_FLOOR,
                "occupants": 1200,
            },
            "elevators": [
                {
                    "id": f"E{idx}",
                    "floors": {"min": OFFICE_MIN_FLOOR, "max": OFFICE_MAX_FLOOR},
                    "initial_floor": OFFICE_MIN_FLOOR,
                    "max_weight_kg": 1200.0,
                    "max_persons": 16,
                    "door_open_s": 2.0,
                    "door_close_s": 2.0,
                    "max_speed_floors_per_s": 1.0,
                    "acceleration_floors_per_s2": 0.4,
                    "boarding_time_s": {"mean": 1.0, "std": 0.2, "min": 0.3},
                }
                for idx in range(1, OFFICE_CAR_COUNT + 1)
            ],
        },
    }
    return ContractValidator().validate_config_dict(raw)


@pytest.mark.integration
@pytest.mark.parametrize(
    "profile",
    [
        TrafficProfile.MORNING_UP_PEAK,
        TrafficProfile.EVENING_DOWN_PEAK,
        TrafficProfile.MIXED,
    ],
)
def test_smart_dd_outperforms_fcfs_and_scan_in_office_tower(
    profile: TrafficProfile,
) -> None:
    """
    Verify SmartDestinationDispatchAlgorithm achieves significantly lower average
    Total Journey Time (DROPOFF - ASSIGN) than BOTH FCFS and SCAN across
    multiple seeds and traffic profiles.

    Input:
        profile (TrafficProfile): Traffic distribution profile under test.
    Output:
        None: Raises AssertionError if Smart DD fails to beat both baselines.
    """
    validator = ContractValidator()
    config = _make_four_car_office_config()

    totals: dict[str, list[float]] = {
        ALGO_FCFS: [],
        ALGO_SCAN: [],
        ALGO_SMART_DD: [],
    }

    for seed in MULTI_SEEDS:
        reqs = RequestGenerator(config, seed=seed).generate(
            count=BENCH_REQUEST_COUNT,
            duration_s=BENCH_DURATION_S,
            profile=profile,
        )
        for alg_name in (ALGO_FCFS, ALGO_SCAN, ALGO_SMART_DD):
            res = SimulationEngine(
                config,
                AlgorithmFactory.create(alg_name),
                validator,
            ).run(reqs)
            assert res.summary.completed_requests == BENCH_REQUEST_COUNT
            totals[alg_name].append(res.summary.avg_total_time_s)

    avg_fcfs = sum(totals[ALGO_FCFS]) / len(MULTI_SEEDS)
    avg_scan = sum(totals[ALGO_SCAN]) / len(MULTI_SEEDS)
    avg_smart = sum(totals[ALGO_SMART_DD]) / len(MULTI_SEEDS)

    assert avg_smart < avg_fcfs, (
        f"Expected smart_dd ({avg_smart:.2f}s) < fcfs ({avg_fcfs:.2f}s)"
    )
    assert avg_smart < avg_scan, (
        f"Expected smart_dd ({avg_smart:.2f}s) < scan ({avg_scan:.2f}s)"
    )


@pytest.mark.integration
def test_smart_dd_outperforms_baselines_on_ariel_tower_morning_peak(
    tmp_path: Path,
) -> None:
    """
    Verify SmartDestinationDispatchAlgorithm beats FCFS and SCAN on Ariel Tower
    (example.config.json) morning peak and exports a strictly valid output.csv.

    Input:
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError on performance regression or invalid output.csv.
    """
    validator = ContractValidator()
    ariel = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    reqs = RequestGenerator(ariel).generate(
        count=BENCH_REQUEST_COUNT,
        duration_s=BENCH_DURATION_S,
        profile=TrafficProfile.MORNING_UP_PEAK,
    )

    fcfs_res = SimulationEngine(
        ariel, AlgorithmFactory.create(ALGO_FCFS), validator
    ).run(reqs)
    scan_res = SimulationEngine(
        ariel, AlgorithmFactory.create(ALGO_SCAN), validator
    ).run(reqs)
    smart_res = SimulationEngine(
        ariel, AlgorithmFactory.create(ALGO_SMART_DD), validator
    ).run(reqs)

    assert smart_res.summary.completed_requests == BENCH_REQUEST_COUNT
    assert smart_res.summary.avg_total_time_s < fcfs_res.summary.avg_total_time_s
    assert smart_res.summary.avg_total_time_s < scan_res.summary.avg_total_time_s

    out_csv = tmp_path / "ariel_smart_dd.csv"
    out_csv.write_text(smart_res.output_csv_text, encoding=CSV_ENCODING)
    validated = validator.validate_output_csv(out_csv, ariel)
    assert len(validated) >= BENCH_REQUEST_COUNT * EVENTS_PER_REQUEST


@pytest.mark.e2e
def test_cli_simulate_defaults_to_smart_dd_and_validates_output(
    tmp_path: Path,
) -> None:
    """
    Verify 'python main.py simulate' defaults to smart_dd and writes a valid output.csv.

    Input:
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if CLI run or validation fails.
    """
    req_csv = tmp_path / "requests.csv"
    out_csv = tmp_path / "output_smart.csv"

    gen_proc = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "main.py"),
            "generate",
            "--config",
            str(EXAMPLE_CONFIG_PATH),
            "--output",
            str(req_csv),
            "--count",
            str(CLI_REQUEST_COUNT),
            "--duration",
            str(CLI_DURATION_S),
            "--profile",
            TrafficProfile.MORNING_UP_PEAK.value,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert gen_proc.returncode == CLI_EXIT_OK, gen_proc.stderr

    sim_proc = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "main.py"),
            "simulate",
            "--config",
            str(EXAMPLE_CONFIG_PATH),
            "--requests",
            str(req_csv),
            "--output",
            str(out_csv),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert sim_proc.returncode == CLI_EXIT_OK, sim_proc.stderr
    assert f"[{ALGO_SMART_DD}]" in sim_proc.stdout

    validator = ContractValidator()
    ariel = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    validated = validator.validate_output_csv(out_csv, ariel)
    assert len(validated) >= CLI_REQUEST_COUNT * EVENTS_PER_REQUEST
