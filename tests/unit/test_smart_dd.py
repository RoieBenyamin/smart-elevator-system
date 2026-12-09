"""Unit tests for SmartDestinationDispatchAlgorithm (Marginal Cost Insertion)."""

from typing import Any, Final

import pytest

from src.algorithms import (
    AlgorithmFactory,
    SmartDestinationDispatchAlgorithm,
)
from src.constants import ALGO_SMART_DD, EXAMPLE_CONFIG_PATH
from src.models import ElevatorState, Request, SimulationConfig
from src.validation import ContractValidator

FLOOR_ZERO: Final[int] = 0
FLOOR_THREE: Final[int] = 3
FLOOR_FOUR: Final[int] = 4
FLOOR_FIVE: Final[int] = 5
FLOOR_TEN: Final[int] = 10
FLOOR_TWELVE: Final[int] = 12
FLOOR_FOURTEEN: Final[int] = 14
FLOOR_FIFTEEN: Final[int] = 15
FLOOR_TWENTY: Final[int] = 20
TIME_ZERO: Final[float] = 0.0
TIME_ONE: Final[float] = 1.0
TIME_TWO: Final[float] = 2.0
CAPACITY_FULL_PERSONS: Final[int] = 13
CAPACITY_FULL_KG: Final[float] = 975.0
CAPACITY_EMPTY_PERSONS: Final[int] = 0
CAPACITY_EMPTY_KG: Final[float] = 0.0
GROUP_PASSENGER_COUNT: Final[int] = 3


def _make_two_car_office_config() -> SimulationConfig:
    """
    Build a symmetric 2-car office building config for deterministic Smart DD unit tests.

    Input:
        None.
    Output:
        SimulationConfig: Validated 2-car office configuration.
    """
    raw: dict[str, Any] = {
        "seed": 42,
        "building": {
            "name": "Symmetric Office Tower",
            "floors": {"min": FLOOR_ZERO, "max": FLOOR_TWENTY},
            "metadata": {
                "building_type": "office",
                "lobby_floor": FLOOR_ZERO,
                "occupants": 500,
            },
            "elevators": [
                {
                    "id": elev_id,
                    "floors": {"min": FLOOR_ZERO, "max": FLOOR_TWENTY},
                    "initial_floor": FLOOR_ZERO,
                    "max_weight_kg": 1000.0,
                    "max_persons": 10,
                    "door_open_s": 2.0,
                    "door_close_s": 2.0,
                    "max_speed_floors_per_s": 1.0,
                    "acceleration_floors_per_s2": 0.4,
                    "boarding_time_s": {"mean": 1.0, "std": 0.0, "min": 0.5},
                }
                for elev_id in ("E1", "E2")
            ],
        },
    }
    return ContractValidator().validate_config_dict(raw)


@pytest.mark.unit
def test_smart_dd_factory_registration_and_destination_grouping() -> None:
    """
    Verify SmartDestinationDispatchAlgorithm groups passengers sharing the same
    destination into the same elevator rather than splitting across cars.

    Input:
        None.
    Output:
        None: Raises AssertionError if destination grouping fails.
    """
    algo = AlgorithmFactory.create(ALGO_SMART_DD)
    assert isinstance(algo, SmartDestinationDispatchAlgorithm)
    assert algo.name == ALGO_SMART_DD

    config = _make_two_car_office_config()
    algo.initialize(config)

    # R1 goes 0 -> 14 (assigned E1); R2 goes 0 -> 4 (different destination -> E2)
    r1 = Request(request_id="R1", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FOURTEEN)
    resp1 = algo.allocate(r1)
    assert resp1.elevator_id == "E1"

    r2 = Request(request_id="R2", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FOUR)
    resp2 = algo.allocate(r2)
    assert resp2.elevator_id == "E2"

    # R3 also goes 0 -> 14: MUST group with R1 into E1 (zero extra stop penalty!)
    r3 = Request(request_id="R3", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FOURTEEN)
    resp3 = algo.allocate(r3)
    assert resp3.elevator_id == "E1"

    # R4 goes 0 -> 4: MUST group with R2 into E2
    r4 = Request(request_id="R4", time_s=TIME_ZERO, src=FLOOR_ZERO, dst=FLOOR_FOUR)
    resp4 = algo.allocate(r4)
    assert resp4.elevator_id == "E2"


@pytest.mark.unit
def test_smart_dd_marginal_delay_protects_loaded_car() -> None:
    """
    Verify Smart DD avoids adding an intermediate detour stop to a heavily
    loaded car even when that car is closer to src, choosing a slightly farther
    empty car to protect existing riders from marginal delay.

    Input:
        None.
    Output:
        None: Raises AssertionError if marginal delay on existing riders is ignored.
    """
    config = _make_two_car_office_config()
    algo = SmartDestinationDispatchAlgorithm()
    algo.initialize(config)

    # Park E2 at floor 4 so all 3 lobby->15 riders group onto lobby car E1 first
    algo.update_state(
        ElevatorState(
            elevator_id="E2",
            time_s=TIME_ZERO,
            floor=FLOOR_FOUR,
            queue=(),
            persons=CAPACITY_EMPTY_PERSONS,
            load_kg=CAPACITY_EMPTY_KG,
        )
    )
    for idx in range(GROUP_PASSENGER_COUNT):
        req = Request(
            request_id=f"G{idx}",
            time_s=TIME_ZERO,
            src=FLOOR_ZERO,
            dst=FLOOR_FIFTEEN,
        )
        resp = algo.allocate(req)
        assert resp.elevator_id == "E1"

    # Now E1 is AT floor 0 (0 floors from src=0) carrying 3 riders to floor 15,
    # while E2 is IDLE at floor 4. A new passenger 0 -> 3 would delay all 3 riders
    # on E1 by a full stop cycle, so Smart DD MUST choose E2!
    short_req = Request(
        request_id="R_SHORT",
        time_s=TIME_ONE,
        src=FLOOR_ZERO,
        dst=FLOOR_THREE,
    )
    resp_short = algo.allocate(short_req)
    assert resp_short.elevator_id == "E2"


@pytest.mark.unit
def test_smart_dd_enforces_floor_subsets_and_capacity_via_state_sync() -> None:
    """
    Verify Smart DD strictly enforces Rule #8 (floor subsets) on Ariel Tower and
    avoids full cars reported via ElevatorState.

    Input:
        None.
    Output:
        None: Raises AssertionError if floor subset or capacity checks fail.
    """
    validator = ContractValidator()
    ariel = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    algo = SmartDestinationDispatchAlgorithm()
    algo.initialize(ariel)

    # Floor 5 -> 12 only served by E1
    req_low = Request(
        request_id="R_LOW",
        time_s=TIME_ONE,
        src=FLOOR_FIVE,
        dst=FLOOR_TWELVE,
    )
    resp_low = algo.allocate(req_low)
    validator.validate_response(resp_low.to_dict(), req_low, ariel)
    assert resp_low.elevator_id == "E1"

    # Report E1 full at floor 0, E2 empty at floor 10 -> 0 -> 15 must pick E2
    algo.update_state(
        ElevatorState(
            elevator_id="E1",
            time_s=TIME_TWO,
            floor=FLOOR_ZERO,
            queue=(FLOOR_TWELVE,),
            persons=CAPACITY_FULL_PERSONS,
            load_kg=CAPACITY_FULL_KG,
        )
    )
    algo.update_state(
        ElevatorState(
            elevator_id="E2",
            time_s=TIME_TWO,
            floor=FLOOR_TEN,
            queue=(),
            persons=CAPACITY_EMPTY_PERSONS,
            load_kg=CAPACITY_EMPTY_KG,
        )
    )
    req_shared = Request(
        request_id="R_HIGH",
        time_s=TIME_TWO,
        src=FLOOR_ZERO,
        dst=FLOOR_FIFTEEN,
    )
    resp_high = algo.allocate(req_shared)
    assert resp_high.elevator_id == "E2"


@pytest.mark.unit
def test_smart_dd_uses_building_metadata_lobby_idle_preservation() -> None:
    """
    Verify that when two identical idle cars are equidistant from a non-lobby
    request (one parked at lobby_floor=0, one parked at floor 10, request at floor 5),
    Smart DD preserves the idle lobby car in an office building.

    Input:
        None.
    Output:
        None: Raises AssertionError if BuildingMetadata idle-lobby bias is ignored.
    """
    config = _make_two_car_office_config()
    algo = SmartDestinationDispatchAlgorithm()
    algo.initialize(config)

    # E1 idle at lobby (0), E2 idle at floor 10 — both 5 floors away from src=5
    algo.update_state(
        ElevatorState(
            elevator_id="E1",
            time_s=TIME_ONE,
            floor=FLOOR_ZERO,
            queue=(),
            persons=CAPACITY_EMPTY_PERSONS,
            load_kg=CAPACITY_EMPTY_KG,
        )
    )
    algo.update_state(
        ElevatorState(
            elevator_id="E2",
            time_s=TIME_ONE,
            floor=FLOOR_TEN,
            queue=(),
            persons=CAPACITY_EMPTY_PERSONS,
            load_kg=CAPACITY_EMPTY_KG,
        )
    )

    req_mid = Request(
        request_id="R_MID",
        time_s=TIME_ONE,
        src=FLOOR_FIVE,
        dst=FLOOR_TWELVE,
    )
    resp = algo.allocate(req_mid)
    assert resp.elevator_id == "E2"


@pytest.mark.unit
def test_shadow_sync_door_closing_and_untracked_full_car_rollout() -> None:
    """
    Verify two critical Smart DD shadow-state invariants:
    1. A passenger assigned while the car is at src with doors closing (within
       door_open_s + door_close_s) stays waiting (not dropped or prematurely marked
       boarded when onboard_persons == 0).
    2. Untracked onboard riders reported by ElevatorState (queue=(15,)) are NOT
       released on an earlier intermediate stop (src=5), so Smart DD properly detects
       capacity overflow on E1 and routes the new rider to free E2.

    Input:
        None.
    Output:
        None: Raises AssertionError if shadow reconciliation or rollout overflows E1.
    """
    config = _make_two_car_office_config()
    algo = SmartDestinationDispatchAlgorithm()
    algo.initialize(config)

    # 1. Assign R_DOOR at t=1.0 while E1 is at floor 0; then sync E1 at t=2.0 with 0 onboard
    req_door = Request(
        request_id="R_DOOR",
        time_s=TIME_ONE,
        src=FLOOR_ZERO,
        dst=FLOOR_TEN,
    )
    resp_door = algo.allocate(req_door)
    shadow = algo._shadows[resp_door.elevator_id]
    algo.update_state(
        ElevatorState(
            elevator_id=resp_door.elevator_id,
            time_s=TIME_TWO,
            floor=FLOOR_ZERO,
            queue=(FLOOR_ZERO, FLOOR_TEN),
            persons=CAPACITY_EMPTY_PERSONS,
            load_kg=CAPACITY_EMPTY_KG,
        )
    )
    assert any(p.request_id == "R_DOOR" and not p.boarded for p in shadow.active_passengers)

    # 2. Fresh allocator where E1 is full (10/10) heading from 0 to 15, E2 is free at floor 10
    algo_cap = SmartDestinationDispatchAlgorithm()
    algo_cap.initialize(config)
    algo_cap.update_state(
        ElevatorState(
            elevator_id="E1",
            time_s=TIME_ONE,
            floor=FLOOR_FOUR,
            queue=(FLOOR_FIFTEEN,),
            persons=10,
            load_kg=750.0,
        )
    )
    algo_cap.update_state(
        ElevatorState(
            elevator_id="E2",
            time_s=TIME_ONE,
            floor=FLOOR_TWENTY,
            queue=(),
            persons=CAPACITY_EMPTY_PERSONS,
            load_kg=CAPACITY_EMPTY_KG,
        )
    )
    req_mid = Request(
        request_id="R_FULL_CHECK",
        time_s=TIME_ONE,
        src=FLOOR_FIVE,
        dst=FLOOR_TWELVE,
    )
    # E1 is right next to floor 5 (1 floor away), but is full until floor 15 -> must pick E2
    resp_cap = algo_cap.allocate(req_mid)
    assert resp_cap.elevator_id == "E2"
