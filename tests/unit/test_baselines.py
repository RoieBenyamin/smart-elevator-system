"""Unit tests for AllocationAlgorithm ABC, ShadowElevator, FCFS, SCAN, and Factory."""

from typing import Any, Final

import pytest

from src.algorithms import (
    AlgorithmFactory,
    AllocationAlgorithm,
    FCFSAlgorithm,
    SCANAlgorithm,
)
from src.constants import ALGO_FCFS, ALGO_SCAN, EXAMPLE_CONFIG_PATH
from src.models import ElevatorState, Request, SimulationConfig
from src.simulator import ElevatorAllocatorProtocol
from src.validation import ContractValidator

FLOOR_ZERO: Final[int] = 0
FLOOR_TWO: Final[int] = 2
FLOOR_FIVE: Final[int] = 5
FLOOR_EIGHT: Final[int] = 8
FLOOR_TEN: Final[int] = 10
FLOOR_TWELVE: Final[int] = 12
FLOOR_FIFTEEN: Final[int] = 15
TIME_ONE: Final[float] = 1.0
TIME_FIVE: Final[float] = 5.0
LOAD_FULL_PERSONS: Final[int] = 13
LOAD_FULL_KG: Final[float] = 975.0
LOAD_EMPTY_PERSONS: Final[int] = 0
LOAD_EMPTY_KG: Final[float] = 0.0


@pytest.fixture(scope="module")
def ariel_config() -> SimulationConfig:
    """
    Load and validate Ariel Tower SimulationConfig for algorithm unit tests.

    Input:
        None.
    Output:
        SimulationConfig: Validated Ariel Tower configuration.
    """
    return ContractValidator().validate_config_file(EXAMPLE_CONFIG_PATH)


@pytest.mark.unit
def test_strategy_pattern_factory_and_protocol_conformance() -> None:
    """
    Verify AllocationAlgorithm cannot be instantiated directly, AlgorithmFactory
    creates FCFS and SCAN instances, and both satisfy ElevatorAllocatorProtocol.

    Input:
        None.
    Output:
        None: Raises AssertionError on interface mismatch.
    """
    with pytest.raises(TypeError):
        AllocationAlgorithm()  # type: ignore[abstract]

    fcfs = AlgorithmFactory.create(ALGO_FCFS)
    scan = AlgorithmFactory.create(ALGO_SCAN)

    assert isinstance(fcfs, FCFSAlgorithm)
    assert isinstance(scan, SCANAlgorithm)
    assert isinstance(fcfs, ElevatorAllocatorProtocol)
    assert isinstance(scan, ElevatorAllocatorProtocol)
    assert fcfs.name == ALGO_FCFS
    assert scan.name == ALGO_SCAN

    with pytest.raises(ValueError):
        AlgorithmFactory.create("nonexistent_algorithm")


@pytest.mark.unit
def test_fcfs_and_scan_strictly_respect_floor_subsets(
    ariel_config: SimulationConfig,
) -> None:
    """
    Verify both FCFSAlgorithm and SCANAlgorithm assign floor-subset-restricted
    trips exclusively to eligible elevators (Section 13 Rule #8).

    Input:
        ariel_config (SimulationConfig): Validated Ariel Tower config where E2 skips 1..9.
    Output:
        None: Raises AssertionError if an ineligible elevator is assigned.
    """
    validator = ContractValidator()
    low_zone_req = Request(
        request_id="R_LOW",
        time_s=TIME_ONE,
        src=FLOOR_FIVE,
        dst=FLOOR_TWELVE,
    )

    for algo_name in (ALGO_FCFS, ALGO_SCAN):
        algo = AlgorithmFactory.create(algo_name)
        algo.initialize(ariel_config)
        resp = algo.allocate(low_zone_req)
        validator.validate_response(resp.to_dict(), low_zone_req, ariel_config)
        assert resp.elevator_id == "E1"


@pytest.mark.unit
def test_baselines_prefer_available_capacity_car_via_elevator_state_sync(
    ariel_config: SimulationConfig,
) -> None:
    """
    Verify FCFS and SCAN sync from ElevatorState and avoid a full elevator (E1)
    in favor of an eligible elevator with available capacity (E2).

    Input:
        ariel_config (SimulationConfig): Validated Ariel Tower configuration.
    Output:
        None: Raises AssertionError if saturated car is chosen over free eligible car.
    """
    req_shared = Request(
        request_id="R_SHARED",
        time_s=TIME_FIVE,
        src=FLOOR_ZERO,
        dst=FLOOR_FIFTEEN,
    )

    for algo_name in (ALGO_FCFS, ALGO_SCAN):
        algo = AlgorithmFactory.create(algo_name)
        algo.initialize(ariel_config)
        # Report E1 as completely full at floor 0, E2 as empty at floor 10
        algo.update_state(
            ElevatorState(
                elevator_id="E1",
                time_s=TIME_FIVE,
                floor=FLOOR_ZERO,
                queue=(FLOOR_FIFTEEN,),
                persons=LOAD_FULL_PERSONS,
                load_kg=LOAD_FULL_KG,
            )
        )
        algo.update_state(
            ElevatorState(
                elevator_id="E2",
                time_s=TIME_FIVE,
                floor=FLOOR_TEN,
                queue=(),
                persons=LOAD_EMPTY_PERSONS,
                load_kg=LOAD_EMPTY_KG,
            )
        )
        resp = algo.allocate(req_shared)
        assert resp.elevator_id == "E2"


@pytest.mark.unit
def test_scan_prefers_car_sweeping_toward_passenger_direction() -> None:
    """
    Verify SCANAlgorithm picks an elevator sweeping UP past the passenger's
    floor over an elevator moving AWAY downward.

    Input:
        None.
    Output:
        None: Raises AssertionError if SCAN ignores sweep direction.
    """
    raw: dict[str, Any] = {
        "seed": 1,
        "building": {
            "name": "Twin Car Tower",
            "floors": {"min": FLOOR_ZERO, "max": FLOOR_FIFTEEN},
            "elevators": [
                {
                    "id": "E1",
                    "floors": {"min": FLOOR_ZERO, "max": FLOOR_FIFTEEN},
                    "initial_floor": FLOOR_ZERO,
                    "max_weight_kg": 1000.0,
                    "max_persons": 10,
                    "door_open_s": 2.0,
                    "door_close_s": 2.0,
                    "max_speed_floors_per_s": 1.0,
                    "acceleration_floors_per_s2": 0.5,
                    "boarding_time_s": {"mean": 1.0, "std": 0.0, "min": 0.5},
                },
                {
                    "id": "E2",
                    "floors": {"min": FLOOR_ZERO, "max": FLOOR_FIFTEEN},
                    "initial_floor": FLOOR_TEN,
                    "max_weight_kg": 1000.0,
                    "max_persons": 10,
                    "door_open_s": 2.0,
                    "door_close_s": 2.0,
                    "max_speed_floors_per_s": 1.0,
                    "acceleration_floors_per_s2": 0.5,
                    "boarding_time_s": {"mean": 1.0, "std": 0.0, "min": 0.5},
                },
            ],
        },
    }
    config = ContractValidator().validate_config_dict(raw)
    scan = SCANAlgorithm()
    scan.initialize(config)

    # E1 moving UP from floor 2 toward 12; E2 moving DOWN from floor 10 toward 0
    scan.update_state(
        ElevatorState(
            elevator_id="E1",
            time_s=TIME_ONE,
            floor=FLOOR_TWO,
            queue=(FLOOR_TWELVE,),
            persons=1,
            load_kg=75.0,
        )
    )
    scan.update_state(
        ElevatorState(
            elevator_id="E2",
            time_s=TIME_ONE,
            floor=FLOOR_TEN,
            queue=(FLOOR_ZERO,),
            persons=1,
            load_kg=75.0,
        )
    )

    # Passenger at floor 8 going UP to 15 should get E1 (sweeping UP right into 8)
    req_up = Request(
        request_id="R_UP",
        time_s=TIME_ONE,
        src=FLOOR_EIGHT,
        dst=FLOOR_FIFTEEN,
    )
    resp = scan.allocate(req_up)
    assert resp.elevator_id == "E1"


@pytest.mark.unit
def test_scan_reverse_sweep_does_not_double_count_intermediate_stops() -> None:
    """
    Verify SCANAlgorithm._compute_sweep_metrics counts each queued stop at most
    once across the forward and return legs on opposite-direction sweeps.

    Input:
        None.
    Output:
        None: Raises AssertionError if intermediate stops are double-counted.
    """
    # Car at floor 5 sweeping UP with stops [8, 12, 3]; reverse request at src=2 going DOWN
    # Forward leg (>5): {8, 12} -> 2 stops; Return leg (2 < fl <= 5): {3} -> 1 stop; +1 penalty = 4
    dist_up, stops_up = SCANAlgorithm._compute_sweep_metrics(
        pos=FLOOR_FIVE,
        direction=1,
        stop_queue=[FLOOR_EIGHT, FLOOR_TWELVE, 3, FLOOR_EIGHT],
        src=FLOOR_TWO,
        req_dir=-1,
    )
    assert dist_up == pytest.approx(float((12 - 5) + (12 - 2)))
    assert stops_up == 4

    # Car at floor 10 sweeping DOWN with stops [2, 6, 12]; reverse request at src=15 going UP
    # Forward leg (<10): {2, 6} -> 2 stops; Return leg (10 <= fl < 15): {12} -> 1 stop; +1 penalty = 4
    dist_down, stops_down = SCANAlgorithm._compute_sweep_metrics(
        pos=FLOOR_TEN,
        direction=-1,
        stop_queue=[FLOOR_TWO, 6, FLOOR_TWELVE],
        src=FLOOR_FIFTEEN,
        req_dir=1,
    )
    assert dist_down == pytest.approx(float((10 - 2) + (15 - 2)))
    assert stops_down == 4
