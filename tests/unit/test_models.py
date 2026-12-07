"""Unit tests for all domain models in src/models."""

from typing import Any, Final

import pytest

from src.constants import (
    DIRECTION_DOWN,
    DIRECTION_UP,
    EVENT_ASSIGN,
    EVENT_DROPOFF,
    EVENT_PICKUP,
)
from src.models import (
    BoardingTimeConfig,
    BuildingMetadata,
    ElevatorMetrics,
    ElevatorState,
    EventType,
    FloorSet,
    OutputRow,
    Request,
    RequestMetrics,
    Response,
    SimulationConfig,
    SimulationSummary,
)

MIN_FLOOR: Final[int] = -2
MAX_FLOOR: Final[int] = 5
OUTSIDE_FLOOR: Final[int] = 99
EXPECTED_RANGE_LEN: Final[int] = 8
ARRAY_FLOORS_UNSORTED: Final[list[int]] = [10, 0, 12]
ARRAY_FLOORS_SORTED: Final[tuple[int, ...]] = (0, 10, 12)
ASSIGN_TIME_S: Final[float] = 3.10
PICKUP_TIME_S: Final[float] = 5.10
DROPOFF_TIME_S: Final[float] = 22.22
EXPECTED_WAIT_S: Final[float] = 2.00
EXPECTED_RIDE_S: Final[float] = 17.12
EXPECTED_TOTAL_S: Final[float] = 19.12
BOARDING_MEAN_S: Final[float] = 1.2
BOARDING_STD_S: Final[float] = 0.3
BOARDING_MIN_S: Final[float] = 0.3
BOARDING_MIN_TOO_HIGH_S: Final[float] = 2.0
REQ_ID: Final[str] = "R1"
ELEV_ID: Final[str] = "E1"
SRC_FLOOR: Final[int] = 0
DST_FLOOR: Final[int] = 7
FLOAT_FLOOR_INVALID: Final[float] = 3.5
PERSONS_COUNT: Final[int] = 3
LOAD_KG: Final[float] = 225.0
ZERO_RETRIES: Final[int] = 0
SINGLE_REQUEST_COUNT: Final[int] = 1
TOTAL_STOPS_COUNT: Final[int] = 2
FLOORS_TRAVELED_COUNT: Final[int] = 7


@pytest.mark.unit
def test_floor_set_range_and_array_behavior() -> None:
    """
    Verify FloorSet supports inclusive range and explicit array representations,
    membership checks, subset checks, and contract serialization.

    Input:
        None.
    Output:
        None: Raises AssertionError on behavioral mismatch.
    """
    range_floors = FloorSet.from_raw({"min": MIN_FLOOR, "max": MAX_FLOOR})
    assert range_floors.is_range is True
    assert len(range_floors) == EXPECTED_RANGE_LEN
    assert range_floors.contains(MIN_FLOOR)
    assert MAX_FLOOR in range_floors
    assert not range_floors.contains(OUTSIDE_FLOOR)
    assert not range_floors.contains(True)  # type: ignore[arg-type]
    assert range_floors.to_contract_raw() == {"min": MIN_FLOOR, "max": MAX_FLOOR}

    array_floors = FloorSet.from_raw(ARRAY_FLOORS_UNSORTED)
    assert array_floors.is_range is False
    assert array_floors.sorted_floors() == ARRAY_FLOORS_SORTED
    assert array_floors.to_contract_raw() == list(ARRAY_FLOORS_SORTED)

    superset = FloorSet.from_raw({"min": MIN_FLOOR, "max": ARRAY_FLOORS_SORTED[-1]})
    assert array_floors.is_subset_of(superset)
    assert not superset.is_subset_of(array_floors)


@pytest.mark.unit
def test_floor_set_rejects_invalid_inputs() -> None:
    """
    Verify FloorSet rejects inverted ranges, duplicates, empty arrays, and booleans.

    Input:
        None.
    Output:
        None: Raises AssertionError if invalid FloorSet inputs succeed.
    """
    with pytest.raises(ValueError):
        FloorSet.from_raw({"min": MAX_FLOOR, "max": MIN_FLOOR})

    with pytest.raises(ValueError):
        FloorSet.from_raw([])

    with pytest.raises(ValueError):
        FloorSet.from_raw([SRC_FLOOR, SRC_FLOOR])

    with pytest.raises(ValueError):
        FloorSet.from_raw([True, DST_FLOOR])  # type: ignore[list-item]

    with pytest.raises(ValueError):
        FloorSet.from_raw({"min": True, "max": MAX_FLOOR})


@pytest.mark.unit
def test_simulation_config_round_trip(
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify SimulationConfig parses example.config.json cleanly and serializes
    back to identical contract-compliant JSON keys.

    Input:
        example_config_dict (dict[str, Any]): Loaded Ariel Tower example config.
    Output:
        None: Raises AssertionError on serialization or lookup mismatch.
    """
    config = SimulationConfig.from_dict(example_config_dict)
    assert config.seed == example_config_dict["seed"]
    assert config.building.name == "Ariel Tower"
    assert config.building.get_elevator("E1").serves_trip(MIN_FLOOR, DST_FLOOR)
    assert not config.building.get_elevator("E2").serves_trip(MIN_FLOOR, DST_FLOOR)

    eligible_low = config.building.eligible_elevators(MIN_FLOOR, DST_FLOOR)
    assert [e.id for e in eligible_low] == ["E1"]

    eligible_express = config.building.eligible_elevators(SRC_FLOOR, 15)
    assert [e.id for e in eligible_express] == ["E1", "E2"]

    assert config.to_dict() == example_config_dict


@pytest.mark.unit
def test_boarding_time_and_metadata_invariants() -> None:
    """
    Verify BoardingTimeConfig rejects min > mean and BuildingMetadata omits None keys.

    Input:
        None.
    Output:
        None: Raises AssertionError if invariants are not upheld.
    """
    valid_boarding = BoardingTimeConfig(
        mean=BOARDING_MEAN_S,
        std=BOARDING_STD_S,
        min=BOARDING_MIN_S,
    )
    assert valid_boarding.to_dict() == {
        "mean": BOARDING_MEAN_S,
        "std": BOARDING_STD_S,
        "min": BOARDING_MIN_S,
    }

    with pytest.raises(ValueError):
        BoardingTimeConfig(
            mean=BOARDING_MEAN_S,
            std=BOARDING_STD_S,
            min=BOARDING_MIN_TOO_HIGH_S,
        )

    sparse_meta = BuildingMetadata(building_type="office", lobby_floor=SRC_FLOOR)
    assert sparse_meta.to_dict() == {
        "building_type": "office",
        "lobby_floor": SRC_FLOOR,
    }

    with pytest.raises(ValueError):
        BuildingMetadata(building_type="spaceship")


@pytest.mark.unit
def test_runtime_event_models_and_strict_int_floor() -> None:
    """
    Verify Request, Response, ElevatorState (strict int floor), OutputRow, and
    RequestMetrics/SimulationSummary calculations and CSV row formatting.

    Input:
        None.
    Output:
        None: Raises AssertionError if runtime models violate contract semantics.
    """
    req_up = Request(
        request_id=REQ_ID,
        time_s=ASSIGN_TIME_S,
        src=SRC_FLOOR,
        dst=DST_FLOOR,
    )
    assert req_up.direction() == DIRECTION_UP
    assert req_up.to_csv_row() == (REQ_ID, "3.10", SRC_FLOOR, DST_FLOOR)

    req_down = Request(
        request_id="R2",
        time_s=ASSIGN_TIME_S,
        src=DST_FLOOR,
        dst=SRC_FLOOR,
    )
    assert req_down.direction() == DIRECTION_DOWN

    with pytest.raises(ValueError):
        Request(request_id="R3", time_s=ASSIGN_TIME_S, src=SRC_FLOOR, dst=SRC_FLOOR)

    response = Response(request_id=REQ_ID, elevator_id=ELEV_ID)
    assert response.to_dict() == {"request_id": REQ_ID, "elevator_id": ELEV_ID}

    state = ElevatorState(
        elevator_id=ELEV_ID,
        time_s=PICKUP_TIME_S,
        floor=SRC_FLOOR,
        queue=(SRC_FLOOR, DST_FLOOR),
        persons=PERSONS_COUNT,
        load_kg=LOAD_KG,
    )
    assert state.to_dict() == {
        "elevator_id": ELEV_ID,
        "time_s": PICKUP_TIME_S,
        "floor": SRC_FLOOR,
        "queue": [SRC_FLOOR, DST_FLOOR],
        "persons": PERSONS_COUNT,
        "load_kg": LOAD_KG,
    }

    # Section 8 strict integer floor check
    with pytest.raises(ValueError):
        ElevatorState(
            elevator_id=ELEV_ID,
            time_s=PICKUP_TIME_S,
            floor=FLOAT_FLOOR_INVALID,  # type: ignore[arg-type]
            queue=(DST_FLOOR,),
        )

    out_row = OutputRow(
        request_id=REQ_ID,
        time_s=DROPOFF_TIME_S,
        src=SRC_FLOOR,
        dst=DST_FLOOR,
        elevator_id=ELEV_ID,
        event=EventType(EVENT_DROPOFF),
        floor=DST_FLOOR,
    )
    assert out_row.to_csv_row() == (
        REQ_ID,
        "22.22",
        SRC_FLOOR,
        DST_FLOOR,
        ELEV_ID,
        EVENT_DROPOFF,
        DST_FLOOR,
    )

    req_metrics = RequestMetrics(
        request_id=REQ_ID,
        elevator_id=ELEV_ID,
        assign_time_s=ASSIGN_TIME_S,
        pickup_time_s=PICKUP_TIME_S,
        dropoff_time_s=DROPOFF_TIME_S,
    )
    assert req_metrics.waiting_time_s == pytest.approx(EXPECTED_WAIT_S)
    assert req_metrics.ride_time_s == pytest.approx(EXPECTED_RIDE_S)
    assert req_metrics.total_journey_time_s == pytest.approx(EXPECTED_TOTAL_S)

    elev_metrics = ElevatorMetrics(
        elevator_id=ELEV_ID,
        served_passengers=SINGLE_REQUEST_COUNT,
        total_stops=TOTAL_STOPS_COUNT,
        total_floors_traveled=FLOORS_TRAVELED_COUNT,
        peak_persons=SINGLE_REQUEST_COUNT,
    )
    summary = SimulationSummary(
        algorithm_name="smart_dd",
        total_requests=SINGLE_REQUEST_COUNT,
        completed_requests=SINGLE_REQUEST_COUNT,
        overflow_requeues=ZERO_RETRIES,
        avg_waiting_time_s=EXPECTED_WAIT_S,
        avg_ride_time_s=EXPECTED_RIDE_S,
        avg_total_time_s=EXPECTED_TOTAL_S,
        p95_total_time_s=EXPECTED_TOTAL_S,
        max_total_time_s=EXPECTED_TOTAL_S,
        avg_end_to_end_passenger_time_s=EXPECTED_TOTAL_S,
        simulation_end_time_s=DROPOFF_TIME_S,
        elevator_metrics=(elev_metrics,),
    )
    assert summary.to_dict()["avg_total_time_s"] == pytest.approx(EXPECTED_TOTAL_S)
    assert EventType.ASSIGN.value == EVENT_ASSIGN
    assert EventType.PICKUP.value == EVENT_PICKUP
