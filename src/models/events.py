"""Runtime message and event models matching CONTRACT.md Sections 8-12."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

from src.constants import (
    CSV_TIME_DECIMAL_PLACES,
    DIRECTION_DOWN,
    DIRECTION_UP,
    ELEVATOR_STATUS_BOARDING_ALIGHTING,
    ELEVATOR_STATUS_DOOR_CLOSING,
    ELEVATOR_STATUS_DOOR_OPENING,
    ELEVATOR_STATUS_IDLE,
    ELEVATOR_STATUS_MOVING,
    EVENT_ASSIGN,
    EVENT_DROPOFF,
    EVENT_PICKUP,
    MIN_VALID_TIME_S,
    ZERO_FLOAT,
    ZERO_INT,
)
from src.models.building import is_strict_number, require_strict_float
from src.models.floor_set import is_strict_int


class EventType(str, Enum):
    """
    Canonical output.csv lifecycle event types defined in CONTRACT.md Section 12.

    Input:
        value (str): Event string literal ('ASSIGN', 'PICKUP', or 'DROPOFF').
    Output:
        EventType: Enum member matching the contract event literal.
    """

    ASSIGN = EVENT_ASSIGN
    PICKUP = EVENT_PICKUP
    DROPOFF = EVENT_DROPOFF


class ElevatorStatus(str, Enum):
    """
    Discrete finite-state machine states of a simulated elevator car.

    Input:
        value (str): State identifier string.
    Output:
        ElevatorStatus: Enum member representing current elevator operational state.
    """

    IDLE = ELEVATOR_STATUS_IDLE
    MOVING = ELEVATOR_STATUS_MOVING
    DOOR_OPENING = ELEVATOR_STATUS_DOOR_OPENING
    BOARDING_ALIGHTING = ELEVATOR_STATUS_BOARDING_ALIGHTING
    DOOR_CLOSING = ELEVATOR_STATUS_DOOR_CLOSING


@dataclass(frozen=True)
class Request:
    """
    Single-passenger Destination Dispatch request matching CONTRACT.md Section 9.

    Input:
        request_id (str): Unique non-empty request identifier (e.g., 'R1').
        time_s (float): Non-negative arrival timestamp in simulation seconds.
        src (int): Origin floor integer.
        dst (int): Destination floor integer (must differ from src).
    Output:
        Request: Validated immutable Request instance.
    """

    request_id: str
    time_s: float
    src: int
    dst: int

    def __post_init__(self) -> None:
        """
        Validate request field types, non-negative timestamp, and src != dst.

        Input:
            None.
        Output:
            None: Raises ValueError if any request invariant is violated.
        """
        if not isinstance(self.request_id, str) or not self.request_id:
            raise ValueError("Request.request_id must be a non-empty string.")
        if not is_strict_number(self.time_s) or self.time_s < MIN_VALID_TIME_S:
            raise ValueError("Request.time_s must be a non-negative finite number.")
        if not is_strict_int(self.src) or not is_strict_int(self.dst):
            raise ValueError("Request src and dst must be strict integers.")
        if self.src == self.dst:
            raise ValueError(
                f"Section 13 Rule #6 violation: src and dst cannot both be {self.src}."
            )

    def direction(self) -> int:
        """
        Return the intended travel direction (+1 up, -1 down).

        Input:
            None.
        Output:
            int: DIRECTION_UP (+1) if dst > src else DIRECTION_DOWN (-1).
        """
        return DIRECTION_UP if self.dst > self.src else DIRECTION_DOWN

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Request:
        """
        Construct a Request from a contract JSON dictionary.

        Input:
            data (dict[str, Any]): Dictionary matching CONTRACT.md Request $def.
        Output:
            Request: Validated Request instance.
        """
        return cls(
            request_id=data["request_id"],
            time_s=require_strict_float(data["time_s"], "time_s"),
            src=data["src"],
            dst=data["dst"],
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize Request to exact CONTRACT.md JSON keys.

        Input:
            None.
        Output:
            dict[str, Any]: Contract-compliant Request dictionary.
        """
        return {
            "request_id": self.request_id,
            "time_s": self.time_s,
            "src": self.src,
            "dst": self.dst,
        }

    def to_csv_row(self) -> tuple[str, str, int, int]:
        """
        Format Request as a tuple matching requests.csv column order.

        Input:
            None.
        Output:
            tuple[str, str, int, int]: (request_id, formatted_time_s, src, dst).
        """
        normalized_time = self.time_s + ZERO_FLOAT
        return (
            self.request_id,
            f"{normalized_time:.{CSV_TIME_DECIMAL_PLACES}f}",
            self.src,
            self.dst,
        )


@dataclass(frozen=True)
class Response:
    """
    Irrevocable elevator assignment returned by an AllocationAlgorithm,
    matching CONTRACT.md Section 10.

    Input:
        request_id (str): Identifier of the request being answered.
        elevator_id (str): Identifier of the assigned elevator.
    Output:
        Response: Validated immutable Response instance.
    """

    request_id: str
    elevator_id: str

    def __post_init__(self) -> None:
        """
        Validate that response identifiers are strings.

        Input:
            None.
        Output:
            None: Raises ValueError if request_id or elevator_id is invalid.
        """
        if not isinstance(self.request_id, str) or not self.request_id:
            raise ValueError("Response.request_id must be a non-empty string.")
        if not isinstance(self.elevator_id, str) or not self.elevator_id:
            raise ValueError("Response.elevator_id must be a non-empty string.")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Response:
        """
        Construct a Response from a contract JSON dictionary.

        Input:
            data (dict[str, Any]): Dictionary matching CONTRACT.md Response $def.
        Output:
            Response: Validated Response instance.
        """
        return cls(
            request_id=data["request_id"],
            elevator_id=data["elevator_id"],
        )

    def to_dict(self) -> dict[str, str]:
        """
        Serialize Response to exact CONTRACT.md JSON keys.

        Input:
            None.
        Output:
            dict[str, str]: Contract-compliant Response dictionary.
        """
        return {
            "request_id": self.request_id,
            "elevator_id": self.elevator_id,
        }


@dataclass(frozen=True)
class ElevatorState:
    """
    Dynamic elevator sensor snapshot matching CONTRACT.md Section 8.
    Per Section 8, floor is strictly an integer (last passed floor while moving).

    Input:
        elevator_id (str): Elevator identifier matching ElevatorConfig.id.
        time_s (float): Non-negative snapshot timestamp in seconds.
        floor (int): Strict integer current/last-passed floor.
        queue (tuple[int, ...]): Ordered sequence of upcoming stop floors.
        persons (Optional[int]): Optional onboard passenger count (>= 0).
        load_kg (Optional[float]): Optional cabin weight reading in kg (>= 0).
    Output:
        ElevatorState: Validated immutable ElevatorState instance.
    """

    elevator_id: str
    time_s: float
    floor: int
    queue: tuple[int, ...]
    persons: Optional[int] = None
    load_kg: Optional[float] = None

    def __post_init__(self) -> None:
        """
        Enforce strict integer floor, integer stop queue, and non-negative sensor fields.

        Input:
            None.
        Output:
            None: Raises ValueError if any ElevatorState constraint is violated.
        """
        if not isinstance(self.elevator_id, str) or not self.elevator_id:
            raise ValueError("ElevatorState.elevator_id must be a non-empty string.")
        if not is_strict_number(self.time_s) or self.time_s < MIN_VALID_TIME_S:
            raise ValueError("ElevatorState.time_s must be non-negative.")
        if not is_strict_int(self.floor):
            raise ValueError(
                "ElevatorState.floor must be strictly an int (CONTRACT.md Section 8)."
            )
        if not all(is_strict_int(stop) for stop in self.queue):
            raise ValueError("All entries in ElevatorState.queue must be strict ints.")
        if self.persons is not None and (
            not is_strict_int(self.persons) or self.persons < ZERO_INT
        ):
            raise ValueError("ElevatorState.persons must be a non-negative integer.")
        if self.load_kg is not None and (
            not is_strict_number(self.load_kg) or self.load_kg < ZERO_FLOAT
        ):
            raise ValueError("ElevatorState.load_kg must be a non-negative number.")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ElevatorState:
        """
        Construct an ElevatorState from a contract JSON dictionary.

        Input:
            data (dict[str, Any]): Dictionary matching CONTRACT.md ElevatorState $def.
        Output:
            ElevatorState: Validated ElevatorState instance.
        """
        load_raw = data.get("load_kg")
        return cls(
            elevator_id=data["elevator_id"],
            time_s=require_strict_float(data["time_s"], "time_s"),
            floor=data["floor"],
            queue=tuple(data["queue"]),
            persons=data.get("persons"),
            load_kg=(
                require_strict_float(load_raw, "load_kg")
                if load_raw is not None
                else None
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize ElevatorState to exact CONTRACT.md JSON keys (omitting None optionals).

        Input:
            None.
        Output:
            dict[str, Any]: Contract-compliant ElevatorState dictionary.
        """
        payload: dict[str, Any] = {
            "elevator_id": self.elevator_id,
            "time_s": self.time_s,
            "floor": self.floor,
            "queue": list(self.queue),
        }
        if self.persons is not None:
            payload["persons"] = self.persons
        if self.load_kg is not None:
            payload["load_kg"] = self.load_kg
        return payload


@dataclass(frozen=True)
class OutputRow:
    """
    Single event record in output.csv matching CONTRACT.md Section 12.

    Input:
        request_id (str): Request identifier.
        time_s (float): Non-negative event timestamp (door-open time for PICKUP/DROPOFF).
        src (int): Passenger origin floor.
        dst (int): Passenger destination floor.
        elevator_id (str): Serving elevator identifier.
        event (EventType): Lifecycle event (ASSIGN, PICKUP, or DROPOFF).
        floor (int): Floor where the event occurred (src for ASSIGN/PICKUP, dst for DROPOFF).
    Output:
        OutputRow: Validated immutable OutputRow instance.
    """

    request_id: str
    time_s: float
    src: int
    dst: int
    elevator_id: str
    event: EventType
    floor: int

    def __post_init__(self) -> None:
        """
        Validate OutputRow field types and floor consistency with event type.

        Input:
            None.
        Output:
            None: Raises ValueError if any OutputRow field is invalid.
        """
        if not isinstance(self.request_id, str) or not self.request_id:
            raise ValueError("OutputRow.request_id must be a non-empty string.")
        if not is_strict_number(self.time_s) or self.time_s < MIN_VALID_TIME_S:
            raise ValueError("OutputRow.time_s must be non-negative.")
        if not (
            is_strict_int(self.src)
            and is_strict_int(self.dst)
            and is_strict_int(self.floor)
        ):
            raise ValueError("OutputRow src, dst, and floor must be strict integers.")
        if not isinstance(self.elevator_id, str) or not self.elevator_id:
            raise ValueError("OutputRow.elevator_id must be a non-empty string.")
        if not isinstance(self.event, EventType):
            raise ValueError("OutputRow.event must be an EventType enum member.")
        expected_floor = self.dst if self.event == EventType.DROPOFF else self.src
        if self.floor != expected_floor:
            raise ValueError(
                f"OutputRow event '{self.event.value}' expects floor {expected_floor}, "
                f"got {self.floor}."
            )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OutputRow:
        """
        Construct an OutputRow from a contract JSON dictionary.

        Input:
            data (dict[str, Any]): Dictionary matching CONTRACT.md OutputCsvRow $def.
        Output:
            OutputRow: Validated OutputRow instance.
        """
        return cls(
            request_id=data["request_id"],
            time_s=require_strict_float(data["time_s"], "time_s"),
            src=data["src"],
            dst=data["dst"],
            elevator_id=data["elevator_id"],
            event=EventType(data["event"]),
            floor=data["floor"],
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize OutputRow to exact CONTRACT.md OutputCsvRow JSON keys.

        Input:
            None.
        Output:
            dict[str, Any]: Contract-compliant OutputCsvRow dictionary.
        """
        return {
            "request_id": self.request_id,
            "time_s": self.time_s,
            "src": self.src,
            "dst": self.dst,
            "elevator_id": self.elevator_id,
            "event": self.event.value,
            "floor": self.floor,
        }

    def to_csv_row(self) -> tuple[str, str, int, int, str, str, int]:
        """
        Format OutputRow as a tuple matching output.csv column order.

        Input:
            None.
        Output:
            tuple[str, str, int, int, str, str, int]: Ordered CSV field values.
        """
        normalized_time = self.time_s + ZERO_FLOAT
        return (
            self.request_id,
            f"{normalized_time:.{CSV_TIME_DECIMAL_PLACES}f}",
            self.src,
            self.dst,
            self.elevator_id,
            self.event.value,
            self.floor,
        )
