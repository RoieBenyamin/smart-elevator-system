"""Comprehensive edge-case, mid-flight diversion, multi-bank, and high-load stress tests."""

from pathlib import Path
from typing import Any, Final

import pytest

from src.algorithms import AlgorithmFactory
from src.constants import (
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
    CSV_ENCODING,
    EXAMPLE_CONFIG_PATH,
)
from src.generator import RequestGenerator, TrafficProfile
from src.models import EventType, Request, SimulationConfig, is_strict_int
from src.simulator import SimulationEngine
from src.validation import ContractValidator

FLOOR_BASEMENT: Final[int] = -2
FLOOR_ZERO: Final[int] = 0
FLOOR_SIX: Final[int] = 6
FLOOR_SEVEN: Final[int] = 7
FLOOR_TEN: Final[int] = 10
FLOOR_FOURTEEN: Final[int] = 14
FLOOR_FIFTEEN: Final[int] = 15
FLOOR_TWENTY_FIVE: Final[int] = 25
TIME_ZERO: Final[float] = 0.0
TIME_DURING_OPEN_DOORS: Final[float] = 2.5
TIME_DIVERT: Final[float] = 11.0
ZERO_TIME_S: Final[float] = 0.0
HALF_SECOND_S: Final[float] = 0.5
DOOR_OPEN_STANDARD_S: Final[float] = 2.0
DOOR_CLOSE_STANDARD_S: Final[float] = 2.0
BOARD_LONG_DWELL_S: Final[float] = 2.0
V_MAX_ONE: Final[float] = 1.0
ACCEL_HALF: Final[float] = 0.5
DISJOINT_REQ_COUNT: Final[int] = 60
DISJOINT_DURATION_S: Final[float] = 200.0
STRESS_REQ_COUNT: Final[int] = 160
STRESS_DURATION_S: Final[float] = 300.0
EVENTS_PER_REQUEST: Final[int] = 3


def _make_disjoint_three_bank_config() -> SimulationConfig:
    """
    Create a 3-bank disjoint-zone building where NO single elevator serves all floors:
    E1 serves [-2..6], E2 serves [0, 7..14], E3 serves [0, 15..25].

    Input:
        None.
    Output:
        SimulationConfig: Validated 3-bank zoned SimulationConfig.
    """
    raw: dict[str, Any] = {
        "seed": 101,
        "building": {
            "name": "Tri-Bank Zoned Tower",
            "floors": {"min": FLOOR_BASEMENT, "max": FLOOR_TWENTY_FIVE},
            "metadata": {
                "building_type": "office",
                "lobby_floor": FLOOR_ZERO,
                "occupants": 1800,
            },
            "elevators": [
                {
                    "id": "E1",
                    "floors": {"min": FLOOR_BASEMENT, "max": FLOOR_SIX},
                    "initial_floor": FLOOR_ZERO,
                    "max_weight_kg": 1000.0,
                    "max_persons": 13,
                    "door_open_s": 2.0,
                    "door_close_s": 2.0,
                    "max_speed_floors_per_s": 0.9,
                    "acceleration_floors_per_s2": 0.35,
                    "boarding_time_s": {"mean": 1.0, "std": 0.2, "min": 0.3},
                },
                {
                    "id": "E2",
                    "floors": [FLOOR_ZERO]
                    + list(range(FLOOR_SEVEN, FLOOR_FOURTEEN + 1)),
                    "initial_floor": FLOOR_ZERO,
                    "max_weight_kg": 1200.0,
                    "max_persons": 16,
                    "door_open_s": 1.8,
                    "door_close_s": 2.0,
                    "max_speed_floors_per_s": 1.2,
                    "acceleration_floors_per_s2": 0.45,
                    "boarding_time_s": {"mean": 1.0, "std": 0.2, "min": 0.3},
                },
                {
                    "id": "E3",
                    "floors": [FLOOR_ZERO]
                    + list(range(FLOOR_FIFTEEN, FLOOR_TWENTY_FIVE + 1)),
                    "initial_floor": FLOOR_ZERO,
                    "max_weight_kg": 1400.0,
                    "max_persons": 18,
                    "door_open_s": 1.8,
                    "door_close_s": 2.0,
                    "max_speed_floors_per_s": 1.5,
                    "acceleration_floors_per_s2": 0.5,
                    "boarding_time_s": {"mean": 1.0, "std": 0.2, "min": 0.3},
                },
            ],
        },
    }
    return ContractValidator().validate_config_dict(raw)


@pytest.mark.integration
def test_zero_door_times_and_zero_std_boundary_condition() -> None:
    """
    Verify simulator handles boundary values door_open_s=0, door_close_s=0,
    boarding std=0, and boarding min=0 across FCFS, SCAN, and Smart DD cleanly.

    Input:
        None.
    Output:
        None: Raises AssertionError if zero-boundary parameters cause failures.
    """
    raw: dict[str, Any] = {
        "seed": 7,
        "building": {
            "name": "Instant Door Lab",
            "floors": {"min": FLOOR_ZERO, "max": FLOOR_TEN},
            "elevators": [
                {
                    "id": "E1",
                    "floors": {"min": FLOOR_ZERO, "max": FLOOR_TEN},
                    "initial_floor": FLOOR_ZERO,
                    "max_weight_kg": 1000.0,
                    "max_persons": 10,
                    "door_open_s": ZERO_TIME_S,
                    "door_close_s": ZERO_TIME_S,
                    "max_speed_floors_per_s": V_MAX_ONE,
                    "acceleration_floors_per_s2": ACCEL_HALF,
                    "boarding_time_s": {
                        "mean": HALF_SECOND_S,
                        "std": ZERO_TIME_S,
                        "min": ZERO_TIME_S,
                    },
                }
            ],
        },
    }
    validator = ContractValidator()
    config = validator.validate_config_dict(raw)
    reqs = [
        Request(request_id="R1", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_TEN),
        Request(request_id="R2", time_s=HALF_SECOND_S, src=FLOOR_TEN, dst=FLOOR_ZERO),
    ]

    for alg_name in (ALGO_FCFS, ALGO_SCAN, ALGO_SMART_DD):
        result = SimulationEngine(
            config, AlgorithmFactory.create(alg_name), validator
        ).run(reqs)
        assert result.summary.completed_requests == len(reqs)
        assert result.summary.avg_waiting_time_s >= ZERO_TIME_S
        assert result.summary.avg_ride_time_s > ZERO_TIME_S


@pytest.mark.integration
def test_empty_request_stream_returns_clean_zero_summary(
    tmp_path: Path,
) -> None:
    """
    Verify SimulationEngine.run([]) completes gracefully with zero KPIs and a
    header-only valid output.csv.

    Input:
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if empty workload fails.
    """
    validator = ContractValidator()
    config = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    result = SimulationEngine(
        config, AlgorithmFactory.create(ALGO_SMART_DD), validator
    ).run([])

    assert result.summary.total_requests == 0
    assert result.summary.completed_requests == 0
    assert result.summary.avg_total_time_s == ZERO_TIME_S
    assert len(result.output_rows) == 0

    out_csv = tmp_path / "empty_output.csv"
    out_csv.write_text(result.output_csv_text, encoding=CSV_ENCODING)
    assert validator.validate_output_csv(out_csv, config) == []


@pytest.mark.integration
def test_boarding_while_doors_open_and_midflight_diversion() -> None:
    """
    Verify both (1) a late-arriving passenger boarding during an active open-door
    dwell window and (2) mid-flight safe kinematic diversion to an intermediate floor.

    Input:
        None.
    Output:
        None: Raises AssertionError if open-door boarding or mid-flight diversion fails.
    """
    raw: dict[str, Any] = {
        "seed": 11,
        "building": {
            "name": "Kinematics Edge Tower",
            "floors": {"min": FLOOR_ZERO, "max": FLOOR_FIFTEEN},
            "elevators": [
                {
                    "id": "E1",
                    "floors": {"min": FLOOR_ZERO, "max": FLOOR_FIFTEEN},
                    "initial_floor": FLOOR_ZERO,
                    "max_weight_kg": 1000.0,
                    "max_persons": 10,
                    "door_open_s": DOOR_OPEN_STANDARD_S,
                    "door_close_s": DOOR_CLOSE_STANDARD_S,
                    "max_speed_floors_per_s": V_MAX_ONE,
                    "acceleration_floors_per_s2": ACCEL_HALF,
                    "boarding_time_s": {
                        "mean": BOARD_LONG_DWELL_S,
                        "std": ZERO_TIME_S,
                        "min": HALF_SECOND_S,
                    },
                }
            ],
        },
    }
    validator = ContractValidator()
    config = validator.validate_config_dict(raw)

    # R1 calls at t=0.0 -> doors open at t=2.0, dwell runs [2.0, 4.0].
    # R2 calls at t=2.5 (while doors are open at floor 0!) -> boards immediately!
    # Car departs floor 0 at t=8.0 toward floor 15; R3 calls at t=11.0 while car is
    # MOVING upward at pos=2.0 (v=1.0, braking distance=1.0 <= 8.0) -> diverts mid-flight
    # to floor 10 before reaching floor 15!
    reqs = [
        Request(
            request_id="R1",
            time_s=TIME_ZERO,
            src=FLOOR_ZERO,
            dst=FLOOR_FIFTEEN,
        ),
        Request(
            request_id="R2",
            time_s=TIME_DURING_OPEN_DOORS,
            src=FLOOR_ZERO,
            dst=FLOOR_FIFTEEN,
        ),
        Request(
            request_id="R3",
            time_s=TIME_DIVERT,
            src=FLOOR_TEN,
            dst=FLOOR_FIFTEEN,
        ),
    ]
    result = SimulationEngine(
        config, AlgorithmFactory.create(ALGO_SMART_DD), validator
    ).run(reqs)

    assert result.summary.completed_requests == len(reqs)
    r2_pickup = next(
        row
        for row in result.output_rows
        if row.request_id == "R2" and row.event == EventType.PICKUP
    )
    assert r2_pickup.time_s == pytest.approx(TIME_DURING_OPEN_DOORS)

    # Verify true mid-flight diversion occurred: partial segment ending < floor 10
    # followed by a continuation segment starting with initial_speed > 0 ending at floor 10
    diverted_continuation = [
        seg
        for seg in result.trace_segments
        if seg.initial_speed_floors_per_s > ZERO_TIME_S
        and seg.end_floor == pytest.approx(float(FLOOR_TEN))
    ]
    assert diverted_continuation, "Expected a mid-flight diverted MOVING segment to floor 10."

    r3_pickup = next(
        row
        for row in result.output_rows
        if row.request_id == "R3" and row.event == EventType.PICKUP
    )
    r1_dropoff = next(
        row
        for row in result.output_rows
        if row.request_id == "R1" and row.event == EventType.DROPOFF
    )
    assert r3_pickup.time_s < r1_dropoff.time_s


@pytest.mark.integration
@pytest.mark.parametrize("alg_name", [ALGO_FCFS, ALGO_SCAN, ALGO_SMART_DD])
def test_three_bank_disjoint_tower_respects_all_rules_across_algorithms(
    alg_name: str,
    tmp_path: Path,
) -> None:
    """
    Verify FCFS, SCAN, and Smart DD complete 100% of trips in a 3-bank disjoint
    express tower with zero Rule #6 or Rule #8 violations.

    Input:
        alg_name (str): Algorithm name under test.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError on any contract or completion failure.
    """
    validator = ContractValidator()
    config = _make_disjoint_three_bank_config()
    reqs = RequestGenerator(config).generate(
        count=DISJOINT_REQ_COUNT,
        duration_s=DISJOINT_DURATION_S,
        profile=TrafficProfile.MIXED,
    )
    result = SimulationEngine(
        config, AlgorithmFactory.create(alg_name), validator
    ).run(reqs)

    assert result.summary.completed_requests == DISJOINT_REQ_COUNT
    out_csv = tmp_path / f"tribank_{alg_name}.csv"
    out_csv.write_text(result.output_csv_text, encoding=CSV_ENCODING)
    validated = validator.validate_output_csv(out_csv, config)
    assert len(validated) >= DISJOINT_REQ_COUNT * EVENTS_PER_REQUEST


@pytest.mark.integration
def test_high_load_burst_stress_test_ariel_tower(tmp_path: Path) -> None:
    """
    Run a 160-request high-burst stress_test on Ariel Tower using Smart DD,
    verifying 100% completion, strict integer ElevatorState.floor, and valid output.csv.

    Input:
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if stress workload deadlocks or violates contract.
    """
    validator = ContractValidator()
    ariel = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    reqs = RequestGenerator(ariel).generate(
        count=STRESS_REQ_COUNT,
        duration_s=STRESS_DURATION_S,
        profile=TrafficProfile.STRESS_TEST,
    )
    result = SimulationEngine(
        ariel, AlgorithmFactory.create(ALGO_SMART_DD), validator
    ).run(reqs)

    assert result.summary.completed_requests == STRESS_REQ_COUNT
    for state in result.state_history:
        assert is_strict_int(state.floor)

    out_csv = tmp_path / "stress_output.csv"
    out_csv.write_text(result.output_csv_text, encoding=CSV_ENCODING)
    validated = validator.validate_output_csv(out_csv, ariel)
    assert len(validated) >= STRESS_REQ_COUNT * EVENTS_PER_REQUEST
