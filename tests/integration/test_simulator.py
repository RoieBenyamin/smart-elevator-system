"""Integration and E2E tests for the discrete-event SimulationEngine."""

import subprocess
import sys
from pathlib import Path
from typing import Any, Final

import pytest

from src.constants import (
    CLI_EXIT_OK,
    CSV_ENCODING,
    EXAMPLE_CONFIG_PATH,
    PROJECT_ROOT,
)
from src.generator import RequestGenerator, TrafficProfile
from src.models import EventType, Request, SimulationConfig, is_strict_int
from src.physics import KinematicsEngine
from src.simulator import SimpleRoundRobinAllocator, SimulationEngine
from src.validation import ContractValidator

SEED_DETERMINISTIC: Final[int] = 42
FLOOR_ZERO: Final[int] = 0
FLOOR_FOUR: Final[int] = 4
FLOOR_FIVE: Final[int] = 5
FLOOR_TEN: Final[int] = 10
DOOR_OPEN_S: Final[float] = 2.0
DOOR_CLOSE_S: Final[float] = 2.5
BOARDING_MEAN_S: Final[float] = 1.0
BOARDING_STD_ZERO: Final[float] = 0.0
BOARDING_MIN_S: Final[float] = 0.5
V_MAX_SINGLE: Final[float] = 1.0
ACCEL_SINGLE: Final[float] = 0.5
WEIGHT_STANDARD_KG: Final[float] = 1000.0
WEIGHT_ONE_PERSON_KG: Final[float] = 100.0
WEIGHT_IMPOSSIBLE_KG: Final[float] = 50.0
MAX_PERSONS_ONE: Final[int] = 1
MAX_PERSONS_TEN: Final[int] = 10
TIME_ZERO: Final[float] = 0.0
TIME_THREE: Final[float] = 3.0
COUNT_FORTY: Final[int] = 40
COUNT_TWENTY: Final[int] = 20
DURATION_TWO_HUNDRED: Final[float] = 200.0
EXPECTED_TWO_COMPLETED: Final[int] = 2
EXPECTED_ONE_RETRY: Final[int] = 1
EXPECTED_ZERO_RETRIES: Final[int] = 0


def _make_single_car_config(
    max_persons: int = MAX_PERSONS_TEN,
    max_weight_kg: float = WEIGHT_STANDARD_KG,
    boarding_std: float = BOARDING_STD_ZERO,
    seed: int = SEED_DETERMINISTIC,
) -> SimulationConfig:
    """
    Build a deterministic single-elevator SimulationConfig for exact analytical checks.

    Input:
        max_persons (int): Cabin person limit.
        max_weight_kg (float): Cabin weight limit in kg.
        boarding_std (float): Standard deviation for boarding_time_s.
        seed (int): Deterministic RNG seed for boarding_time_s sampling.
    Output:
        SimulationConfig: Validated single-elevator SimulationConfig.
    """
    raw: dict[str, Any] = {
        "seed": seed,
        "building": {
            "name": "Test Tower",
            "floors": {"min": FLOOR_ZERO, "max": FLOOR_TEN},
            "metadata": {"building_type": "office", "lobby_floor": FLOOR_ZERO},
            "elevators": [
                {
                    "id": "E1",
                    "floors": {"min": FLOOR_ZERO, "max": FLOOR_TEN},
                    "initial_floor": FLOOR_ZERO,
                    "max_weight_kg": max_weight_kg,
                    "max_persons": max_persons,
                    "door_open_s": DOOR_OPEN_S,
                    "door_close_s": DOOR_CLOSE_S,
                    "max_speed_floors_per_s": V_MAX_SINGLE,
                    "acceleration_floors_per_s2": ACCEL_SINGLE,
                    "boarding_time_s": {
                        "mean": BOARDING_MEAN_S,
                        "std": boarding_std,
                        "min": BOARDING_MIN_S,
                    },
                }
            ],
        },
    }
    return ContractValidator().validate_config_dict(raw)


@pytest.mark.integration
def test_exact_single_passenger_hand_calculated_timeline(
    tmp_path: Path,
) -> None:
    """
    Verify ASSIGN, PICKUP (exact door-open time), and DROPOFF (exact door-open
    time) match analytical kinematics and door/boarding math to 1e-6 precision.

    Input:
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if simulated timestamps diverge.
    """
    config = _make_single_car_config()
    req = Request(
        request_id="R1",
        time_s=TIME_THREE,
        src=FLOOR_ZERO,
        dst=FLOOR_FIVE,
    )
    engine = SimulationEngine(config, SimpleRoundRobinAllocator())
    result = engine.run([req])

    expected_assign = TIME_THREE
    expected_pickup = expected_assign + DOOR_OPEN_S
    travel_0_to_5 = KinematicsEngine.travel_time(
        float(FLOOR_FIVE), V_MAX_SINGLE, ACCEL_SINGLE
    )
    expected_dropoff = (
        expected_pickup
        + BOARDING_MEAN_S
        + DOOR_CLOSE_S
        + travel_0_to_5
        + DOOR_OPEN_S
    )

    by_event = {row.event: row for row in result.output_rows}
    assert by_event[EventType.ASSIGN].time_s == pytest.approx(expected_assign)
    assert by_event[EventType.PICKUP].time_s == pytest.approx(expected_pickup)
    assert by_event[EventType.DROPOFF].time_s == pytest.approx(expected_dropoff)
    assert by_event[EventType.ASSIGN].floor == FLOOR_ZERO
    assert by_event[EventType.PICKUP].floor == FLOOR_ZERO
    assert by_event[EventType.DROPOFF].floor == FLOOR_FIVE

    assert result.summary.avg_waiting_time_s == pytest.approx(DOOR_OPEN_S)
    assert result.summary.avg_total_time_s == pytest.approx(
        expected_dropoff - expected_assign
    )

    out_csv = tmp_path / "output.csv"
    out_csv.write_text(result.output_csv_text, encoding=CSV_ENCODING)
    validated_rows = ContractValidator().validate_output_csv(out_csv, config)
    assert len(validated_rows) == 3


@pytest.mark.integration
def test_same_stop_passengers_share_exact_door_open_timestamp() -> None:
    """
    Verify multiple passengers boarding and alighting at the same physical stop
    share identical (elevator_id, floor, time_s) timestamps per Section 12.

    Input:
        None.
    Output:
        None: Raises AssertionError if stop timestamps differ.
    """
    config = _make_single_car_config()
    reqs = [
        Request(request_id="R1", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FIVE),
        Request(request_id="R2", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FIVE),
    ]
    result = SimulationEngine(config, SimpleRoundRobinAllocator()).run(reqs)

    pickups = [r for r in result.output_rows if r.event == EventType.PICKUP]
    dropoffs = [r for r in result.output_rows if r.event == EventType.DROPOFF]
    assert len(pickups) == EXPECTED_TWO_COMPLETED
    assert len(dropoffs) == EXPECTED_TWO_COMPLETED
    assert pickups[0].time_s == pytest.approx(pickups[1].time_s)
    assert dropoffs[0].time_s == pytest.approx(dropoffs[1].time_s)


@pytest.mark.integration
def test_alighting_frees_capacity_before_boarding_at_same_stop() -> None:
    """
    Verify onboard passengers exit before waiting passengers board so a 1-person
    car swaps passengers at floor 5 with zero overflow retries.

    Input:
        None.
    Output:
        None: Raises AssertionError if alighting-before-boarding fails.
    """
    config = _make_single_car_config(max_persons=MAX_PERSONS_ONE)
    reqs = [
        Request(request_id="R1", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FIVE),
        Request(request_id="R2", time_s=TIME_ZERO, src=FLOOR_FIVE, dst=FLOOR_TEN),
    ]
    result = SimulationEngine(config, SimpleRoundRobinAllocator()).run(reqs)

    assert result.summary.completed_requests == EXPECTED_TWO_COMPLETED
    assert result.summary.overflow_requeues == EXPECTED_ZERO_RETRIES


@pytest.mark.integration
def test_full_elevator_triggers_deterministic_section_9_retry() -> None:
    """
    Verify that when a max_persons=1 car arrives full for a second waiting
    passenger, Section-9 emits a deterministic retry ID (R2_retry1) and serves
    both passengers without deadlock.

    Input:
        None.
    Output:
        None: Raises AssertionError if Section-9 retry behavior fails.
    """
    config = _make_single_car_config(max_persons=MAX_PERSONS_ONE)
    reqs = [
        Request(request_id="R1", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FOUR),
        Request(request_id="R2", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FOUR),
    ]
    result = SimulationEngine(config, SimpleRoundRobinAllocator()).run(reqs)

    assert result.summary.overflow_requeues == EXPECTED_ONE_RETRY
    assert result.summary.completed_requests == EXPECTED_TWO_COMPLETED
    retry_rows = [r for r in result.output_rows if r.request_id == "R2_retry1"]
    assert {r.event for r in retry_rows} == {
        EventType.ASSIGN,
        EventType.PICKUP,
        EventType.DROPOFF,
    }
    # Passenger-level KPIs: R2's clock starts at its original call (t=0), not
    # at the retry, so the worst total time is R2_retry1's DROPOFF - 0.
    retry_dropoff = next(
        r.time_s for r in retry_rows if r.event == EventType.DROPOFF
    )
    assert result.summary.max_total_time_s == pytest.approx(retry_dropoff - TIME_ZERO)
    assert result.summary.avg_total_time_s == pytest.approx(
        result.summary.avg_waiting_time_s + result.summary.avg_ride_time_s
    )


@pytest.mark.integration
def test_different_seeds_vary_boarding_times_and_heavy_burst_survives() -> None:
    """
    Verify (1) two different config seeds with boarding_std > 0 produce different
    boarding/dropoff timestamps on identical requests while staying individually
    repeatable, and (2) 25 simultaneous requests on a max_persons=1 car complete
    without tripping a false-positive overflow crash.

    Input:
        None.
    Output:
        None: Raises AssertionError if seed variance or heavy-burst survival fails.
    """
    seed_a: int = 1
    seed_b: int = 2
    stochastic_std_s: float = 0.6
    burst_count: int = 25

    cfg_a = _make_single_car_config(seed=seed_a, boarding_std=stochastic_std_s)
    cfg_b = _make_single_car_config(seed=seed_b, boarding_std=stochastic_std_s)
    reqs = [
        Request(
            request_id=f"R{idx}",
            time_s=TIME_ZERO,
            src=FLOOR_ZERO,
            dst=FLOOR_FOUR,
        )
        for idx in range(MAX_PERSONS_ONE, MAX_PERSONS_TEN)
    ]

    res_a1 = SimulationEngine(cfg_a, SimpleRoundRobinAllocator()).run(reqs)
    res_a2 = SimulationEngine(cfg_a, SimpleRoundRobinAllocator()).run(reqs)
    res_b = SimulationEngine(cfg_b, SimpleRoundRobinAllocator()).run(reqs)
    assert res_a1.output_csv_text == res_a2.output_csv_text
    assert res_a1.output_csv_text != res_b.output_csv_text

    # 25 simultaneous passengers on a single 1-person elevator must all complete
    tiny_car_cfg = _make_single_car_config(max_persons=MAX_PERSONS_ONE)
    burst_reqs = [
        Request(
            request_id=f"B{idx}",
            time_s=TIME_ZERO,
            src=FLOOR_ZERO,
            dst=FLOOR_FOUR,
        )
        for idx in range(MAX_PERSONS_ONE, burst_count + MAX_PERSONS_ONE)
    ]
    burst_res = SimulationEngine(tiny_car_cfg, SimpleRoundRobinAllocator()).run(
        burst_reqs
    )
    assert burst_res.summary.completed_requests == burst_count


@pytest.mark.integration
def test_weight_limit_enforcement_and_max_retry_guard() -> None:
    """
    Verify max_weight_kg blocks boarding even when max_persons has space, and
    MAX_OVERFLOW_RETRIES prevents infinite loops on impossible weight configs.

    Input:
        None.
    Output:
        None: Raises AssertionError if weight enforcement or retry guard fails.
    """
    # 100 kg limit fits 1 passenger (75 kg) but blocks the 2nd (150 kg > 100 kg)
    weight_cfg = _make_single_car_config(
        max_persons=MAX_PERSONS_TEN,
        max_weight_kg=WEIGHT_ONE_PERSON_KG,
    )
    reqs = [
        Request(request_id="R1", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FOUR),
        Request(request_id="R2", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FOUR),
    ]
    result = SimulationEngine(weight_cfg, SimpleRoundRobinAllocator()).run(reqs)
    assert result.summary.overflow_requeues == EXPECTED_ONE_RETRY
    assert result.summary.completed_requests == EXPECTED_TWO_COMPLETED

    # Impossible 50 kg limit (< 75 kg passenger weight) must trip max-retry guard
    impossible_cfg = _make_single_car_config(
        max_persons=MAX_PERSONS_TEN,
        max_weight_kg=WEIGHT_IMPOSSIBLE_KG,
    )
    with pytest.raises(RuntimeError, match="Max overflow retries"):
        SimulationEngine(impossible_cfg, SimpleRoundRobinAllocator()).run(
            [Request(request_id="R1", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FOUR)]
        )


@pytest.mark.integration
def test_ariel_tower_determinism_and_strict_int_elevator_state_floor(
    tmp_path: Path,
) -> None:
    """
    Verify two identical runs on Ariel Tower produce byte-identical output.csv,
    pass strict output.csv validation, and emit strictly int ElevatorState.floor.

    Input:
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError on non-determinism or contract violation.
    """
    validator = ContractValidator()
    config = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    requests = RequestGenerator(config).generate(
        count=COUNT_FORTY,
        duration_s=DURATION_TWO_HUNDRED,
        profile=TrafficProfile.MORNING_UP_PEAK,
    )

    res_a = SimulationEngine(config, SimpleRoundRobinAllocator(), validator).run(
        requests
    )
    res_b = SimulationEngine(config, SimpleRoundRobinAllocator(), validator).run(
        requests
    )

    assert res_a.output_csv_text == res_b.output_csv_text
    assert res_a.summary == res_b.summary
    assert res_a.summary.completed_requests == COUNT_FORTY

    # Section 8: every emitted ElevatorState.floor must be strictly int
    assert len(res_a.state_history) > 0
    for state in res_a.state_history:
        assert is_strict_int(state.floor)
        validator.validate_elevator_state(state.to_dict(), config)

    out_csv = tmp_path / "ariel_output.csv"
    out_csv.write_text(res_a.output_csv_text, encoding=CSV_ENCODING)
    validator.validate_output_csv(out_csv, config)


@pytest.mark.e2e
def test_cli_generate_and_simulate_end_to_end(tmp_path: Path) -> None:
    """
    Verify 'python main.py generate' followed by 'python main.py simulate'
    produces contract-validated requests.csv and output.csv end-to-end.

    Input:
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if either CLI command fails.
    """
    req_csv = tmp_path / "requests.csv"
    out_csv = tmp_path / "output.csv"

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
            str(COUNT_TWENTY),
            "--duration",
            str(DURATION_TWO_HUNDRED),
            "--profile",
            TrafficProfile.MIXED.value,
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
    assert out_csv.is_file()

    validator = ContractValidator()
    config = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    validated_out = validator.validate_output_csv(out_csv, config)
    assert len(validated_out) >= COUNT_TWENTY * 3
