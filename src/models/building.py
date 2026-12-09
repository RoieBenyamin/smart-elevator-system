"""Building, Elevator, Metadata, and SimulationConfig domain models."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional

from src.constants import (
    MIN_BUILDING_ELEVATORS,
    MIN_ELEVATOR_PERSONS,
    MIN_OCCUPANTS,
    VALID_BUILDING_TYPES,
    ZERO_FLOAT,
)
from src.models.floor_set import FloorSet, is_strict_int


def is_strict_number(value: Any) -> bool:
    """
    Check whether a value is a finite real number (int or float) and not a bool.

    Input:
        value (Any): Candidate numeric value.
    Output:
        bool: True if value is a finite non-boolean int or float.
    """
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def require_strict_float(value: Any, field_name: str) -> float:
    """
    Convert a validated non-boolean finite number into a normalized float
    (mapping negative zero -0.0 to 0.0).

    Input:
        value (Any): Raw numeric value from a parsed dictionary.
        field_name (str): Field name for error diagnostics.
    Output:
        float: Normalized finite floating-point number.
    """
    if not is_strict_number(value):
        raise ValueError(f"Field '{field_name}' must be a finite non-boolean number.")
    return float(value) + ZERO_FLOAT


@dataclass(frozen=True)
class BoardingTimeConfig:
    """
    Clamped normal distribution parameters for single-passenger boarding and
    alighting durations, matching CONTRACT.md Section 7.

    Input:
        mean (float): Positive mean duration in seconds.
        std (float): Non-negative standard deviation in seconds.
        min (float): Non-negative minimum clamp in seconds (min <= mean).
    Output:
        BoardingTimeConfig: Validated immutable boarding-time configuration.
    """

    mean: float
    std: float
    min: float

    def __post_init__(self) -> None:
        """
        Validate positivity, non-negativity, and Section 13 Rule #5 (min <= mean).

        Input:
            None.
        Output:
            None: Raises ValueError if any constraint is violated.
        """
        if not (
            is_strict_number(self.mean)
            and is_strict_number(self.std)
            and is_strict_number(self.min)
        ):
            raise ValueError("BoardingTimeConfig fields must be finite numbers.")
        if self.mean <= ZERO_FLOAT:
            raise ValueError("boarding_time_s.mean must be strictly positive.")
        if self.std < ZERO_FLOAT:
            raise ValueError("boarding_time_s.std must be non-negative.")
        if self.min < ZERO_FLOAT:
            raise ValueError("boarding_time_s.min must be non-negative.")
        if self.min > self.mean:
            raise ValueError(
                f"Section 13 Rule #5 violation: min ({self.min}) > mean ({self.mean})."
            )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BoardingTimeConfig:
        """
        Construct a BoardingTimeConfig from a validated dictionary.

        Input:
            data (dict[str, Any]): Dictionary with keys 'mean', 'std', and 'min'.
        Output:
            BoardingTimeConfig: Parsed BoardingTimeConfig instance.
        """
        return cls(
            mean=require_strict_float(data["mean"], "boarding_time_s.mean"),
            std=require_strict_float(data["std"], "boarding_time_s.std"),
            min=require_strict_float(data["min"], "boarding_time_s.min"),
        )

    def to_dict(self) -> dict[str, float]:
        """
        Serialize BoardingTimeConfig to exact CONTRACT.md JSON keys.

        Input:
            None.
        Output:
            dict[str, float]: Dictionary with keys 'mean', 'std', 'min'.
        """
        return {
            "mean": self.mean,
            "std": self.std,
            "min": self.min,
        }


@dataclass(frozen=True)
class ElevatorConfig:
    """
    Static configuration of one elevator car, matching CONTRACT.md Section 7.

    Input:
        id (str): Unique non-empty elevator identifier (e.g., 'E1').
        floors (FloorSet): Subset of building floors served by this elevator.
        initial_floor (int): Starting resting floor at t=0 (must be in floors).
        max_weight_kg (float): Maximum passenger weight capacity in kg (> 0).
        max_persons (int): Maximum passenger count (>= 1).
        door_open_s (float): Door opening time in seconds (>= 0).
        door_close_s (float): Door closing time in seconds (>= 0).
        max_speed_floors_per_s (float): Maximum speed in floors/s (> 0).
        acceleration_floors_per_s2 (float): Constant accel/decel in floors/s^2 (> 0).
        boarding_time_s (BoardingTimeConfig): Per-passenger boarding/alighting config.
    Output:
        ElevatorConfig: Validated immutable elevator configuration.
    """

    id: str
    floors: FloorSet
    initial_floor: int
    max_weight_kg: float
    max_persons: int
    door_open_s: float
    door_close_s: float
    max_speed_floors_per_s: float
    acceleration_floors_per_s2: float
    boarding_time_s: BoardingTimeConfig

    def __post_init__(self) -> None:
        """
        Validate all static elevator fields and Section 13 Rule #3.

        Input:
            None.
        Output:
            None: Raises ValueError if any elevator invariant is violated.
        """
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("Elevator id must be a non-empty string.")
        if not is_strict_int(self.initial_floor):
            raise ValueError("Elevator initial_floor must be a strict integer.")
        if not self.floors.contains(self.initial_floor):
            raise ValueError(
                f"Section 13 Rule #3 violation: initial_floor ({self.initial_floor}) "
                f"is not served by elevator '{self.id}'."
            )
        if not is_strict_number(self.max_weight_kg) or self.max_weight_kg <= ZERO_FLOAT:
            raise ValueError("Elevator max_weight_kg must be strictly positive.")
        if not is_strict_int(self.max_persons) or self.max_persons < MIN_ELEVATOR_PERSONS:
            raise ValueError("Elevator max_persons must be an integer >= 1.")
        if not is_strict_number(self.door_open_s) or self.door_open_s < ZERO_FLOAT:
            raise ValueError("Elevator door_open_s must be non-negative.")
        if not is_strict_number(self.door_close_s) or self.door_close_s < ZERO_FLOAT:
            raise ValueError("Elevator door_close_s must be non-negative.")
        if (
            not is_strict_number(self.max_speed_floors_per_s)
            or self.max_speed_floors_per_s <= ZERO_FLOAT
        ):
            raise ValueError("Elevator max_speed_floors_per_s must be strictly positive.")
        if (
            not is_strict_number(self.acceleration_floors_per_s2)
            or self.acceleration_floors_per_s2 <= ZERO_FLOAT
        ):
            raise ValueError(
                "Elevator acceleration_floors_per_s2 must be strictly positive."
            )

    def serves_trip(self, src: int, dst: int) -> bool:
        """
        Check whether this elevator serves both origin and destination floors.

        Input:
            src (int): Origin floor number.
            dst (int): Destination floor number.
        Output:
            bool: True if both src and dst belong to self.floors.
        """
        return self.floors.contains(src) and self.floors.contains(dst)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ElevatorConfig:
        """
        Construct an ElevatorConfig from a contract JSON dictionary.

        Input:
            data (dict[str, Any]): Dictionary matching CONTRACT.md Elevator $def.
        Output:
            ElevatorConfig: Validated ElevatorConfig instance.
        """
        return cls(
            id=data["id"],
            floors=FloorSet.from_raw(data["floors"]),
            initial_floor=data["initial_floor"],
            max_weight_kg=require_strict_float(data["max_weight_kg"], "max_weight_kg"),
            max_persons=data["max_persons"],
            door_open_s=require_strict_float(data["door_open_s"], "door_open_s"),
            door_close_s=require_strict_float(data["door_close_s"], "door_close_s"),
            max_speed_floors_per_s=require_strict_float(
                data["max_speed_floors_per_s"], "max_speed_floors_per_s"
            ),
            acceleration_floors_per_s2=require_strict_float(
                data["acceleration_floors_per_s2"], "acceleration_floors_per_s2"
            ),
            boarding_time_s=BoardingTimeConfig.from_dict(data["boarding_time_s"]),
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize ElevatorConfig to exact CONTRACT.md JSON keys.

        Input:
            None.
        Output:
            dict[str, Any]: Contract-compliant Elevator dictionary.
        """
        return {
            "id": self.id,
            "floors": self.floors.to_contract_raw(),
            "initial_floor": self.initial_floor,
            "max_weight_kg": self.max_weight_kg,
            "max_persons": self.max_persons,
            "door_open_s": self.door_open_s,
            "door_close_s": self.door_close_s,
            "max_speed_floors_per_s": self.max_speed_floors_per_s,
            "acceleration_floors_per_s2": self.acceleration_floors_per_s2,
            "boarding_time_s": self.boarding_time_s.to_dict(),
        }


@dataclass(frozen=True)
class BuildingMetadata:
    """
    Optional structured metadata providing traffic hints about a building,
    matching CONTRACT.md Section 6.

    Input:
        building_type (Optional[str]): One of office, residential, hotel, hospital, mixed.
        lobby_floor (Optional[int]): Main entrance floor (must be in building floors).
        occupants (Optional[int]): Estimated building occupant count (>= 0).
        timezone (Optional[str]): IANA timezone string for display.
        notes (Optional[str]): Free-text human notes.
    Output:
        BuildingMetadata: Validated immutable BuildingMetadata instance.
    """

    building_type: Optional[str] = None
    lobby_floor: Optional[int] = None
    occupants: Optional[int] = None
    timezone: Optional[str] = None
    notes: Optional[str] = None

    def __post_init__(self) -> None:
        """
        Validate optional metadata fields against CONTRACT.md constraints.

        Input:
            None.
        Output:
            None: Raises ValueError if any provided metadata value is invalid.
        """
        if (
            self.building_type is not None
            and self.building_type not in VALID_BUILDING_TYPES
        ):
            raise ValueError(
                f"Invalid building_type '{self.building_type}'. "
                f"Must be one of {sorted(VALID_BUILDING_TYPES)}."
            )
        if self.lobby_floor is not None and not is_strict_int(self.lobby_floor):
            raise ValueError("metadata.lobby_floor must be a strict integer.")
        if self.occupants is not None and (
            not is_strict_int(self.occupants) or self.occupants < MIN_OCCUPANTS
        ):
            raise ValueError("metadata.occupants must be an integer >= 0.")
        if self.timezone is not None and not isinstance(self.timezone, str):
            raise ValueError("metadata.timezone must be a string.")
        if self.notes is not None and not isinstance(self.notes, str):
            raise ValueError("metadata.notes must be a string.")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BuildingMetadata:
        """
        Construct a BuildingMetadata instance from a dictionary.

        Input:
            data (dict[str, Any]): Dictionary matching CONTRACT.md BuildingMetadata.
        Output:
            BuildingMetadata: Validated BuildingMetadata instance.
        """
        return cls(
            building_type=data.get("building_type"),
            lobby_floor=data.get("lobby_floor"),
            occupants=data.get("occupants"),
            timezone=data.get("timezone"),
            notes=data.get("notes"),
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize only populated metadata fields to exact CONTRACT.md JSON keys.

        Input:
            None.
        Output:
            dict[str, Any]: Contract-compliant BuildingMetadata dictionary.
        """
        payload: dict[str, Any] = {}
        if self.building_type is not None:
            payload["building_type"] = self.building_type
        if self.lobby_floor is not None:
            payload["lobby_floor"] = self.lobby_floor
        if self.occupants is not None:
            payload["occupants"] = self.occupants
        if self.timezone is not None:
            payload["timezone"] = self.timezone
        if self.notes is not None:
            payload["notes"] = self.notes
        return payload


@dataclass(frozen=True)
class BuildingConfig:
    """
    Complete building definition including floors, metadata, and elevator fleet,
    matching CONTRACT.md Section 5.

    Input:
        name (str): Non-empty building name.
        floors (FloorSet): All floors existing in the building.
        elevators (tuple[ElevatorConfig, ...]): Non-empty tuple of elevator configs.
        address (Optional[str]): Optional display address.
        metadata (Optional[BuildingMetadata]): Optional structured building metadata.
    Output:
        BuildingConfig: Validated immutable BuildingConfig instance.
    """

    name: str
    floors: FloorSet
    elevators: tuple[ElevatorConfig, ...]
    address: Optional[str] = None
    metadata: Optional[BuildingMetadata] = None

    def __post_init__(self) -> None:
        """
        Enforce building invariants and Section 13 Rules #1, #2, and #7.

        Input:
            None.
        Output:
            None: Raises ValueError if any building-level rule is violated.
        """
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Building name must be a non-empty string.")
        if self.address is not None and not isinstance(self.address, str):
            raise ValueError("Building address must be a string when provided.")
        if len(self.elevators) < MIN_BUILDING_ELEVATORS:
            raise ValueError("Building must define at least one elevator.")

        seen_ids: set[str] = set()
        for elevator in self.elevators:
            if elevator.id in seen_ids:
                raise ValueError(
                    f"Section 13 Rule #1 violation: duplicate elevator id '{elevator.id}'."
                )
            seen_ids.add(elevator.id)
            if not elevator.floors.is_subset_of(self.floors):
                raise ValueError(
                    f"Section 13 Rule #2 violation: elevator '{elevator.id}' serves "
                    "floors outside the building's floor set."
                )

        if (
            self.metadata is not None
            and self.metadata.lobby_floor is not None
            and not self.floors.contains(self.metadata.lobby_floor)
        ):
            raise ValueError(
                f"Section 13 Rule #7 violation: lobby_floor ({self.metadata.lobby_floor}) "
                "is not in the building's floor set."
            )

    def get_elevator(self, elevator_id: str) -> ElevatorConfig:
        """
        Look up an elevator configuration by its unique string identifier.

        Input:
            elevator_id (str): Unique elevator ID (e.g., 'E1').
        Output:
            ElevatorConfig: Matching ElevatorConfig instance.
        """
        for elevator in self.elevators:
            if elevator.id == elevator_id:
                return elevator
        raise KeyError(f"Unknown elevator_id '{elevator_id}'.")

    def eligible_elevators(self, src: int, dst: int) -> tuple[ElevatorConfig, ...]:
        """
        Return all elevators that serve both origin and destination floors.

        Input:
            src (int): Origin floor number.
            dst (int): Destination floor number.
        Output:
            tuple[ElevatorConfig, ...]: Tuple of eligible ElevatorConfig instances.
        """
        return tuple(
            elevator
            for elevator in self.elevators
            if elevator.serves_trip(src, dst)
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BuildingConfig:
        """
        Construct a BuildingConfig from a contract JSON dictionary.

        Input:
            data (dict[str, Any]): Dictionary matching CONTRACT.md Building $def.
        Output:
            BuildingConfig: Validated BuildingConfig instance.
        """
        metadata_raw = data.get("metadata")
        metadata = (
            BuildingMetadata.from_dict(metadata_raw)
            if metadata_raw is not None
            else None
        )
        elevators = tuple(
            ElevatorConfig.from_dict(item) for item in data["elevators"]
        )
        return cls(
            name=data["name"],
            floors=FloorSet.from_raw(data["floors"]),
            elevators=elevators,
            address=data.get("address"),
            metadata=metadata,
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize BuildingConfig to exact CONTRACT.md JSON keys.

        Input:
            None.
        Output:
            dict[str, Any]: Contract-compliant Building dictionary.
        """
        payload: dict[str, Any] = {
            "name": self.name,
            "floors": self.floors.to_contract_raw(),
            "elevators": [elevator.to_dict() for elevator in self.elevators],
        }
        if self.address is not None:
            payload["address"] = self.address
        if self.metadata is not None:
            payload["metadata"] = self.metadata.to_dict()
        return payload


@dataclass(frozen=True)
class SimulationConfig:
    """
    Root simulation configuration containing deterministic seed and building spec,
    matching CONTRACT.md Section 4.

    Input:
        seed (int): Deterministic integer RNG seed.
        building (BuildingConfig): Validated building and elevator fleet config.
    Output:
        SimulationConfig: Validated immutable SimulationConfig instance.
    """

    seed: int
    building: BuildingConfig

    def __post_init__(self) -> None:
        """
        Validate that seed is a strict integer.

        Input:
            None.
        Output:
            None: Raises ValueError if seed is not a strict integer.
        """
        if not is_strict_int(self.seed):
            raise ValueError("SimulationConfig.seed must be a strict integer.")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SimulationConfig:
        """
        Construct a SimulationConfig from a contract JSON dictionary.

        Input:
            data (dict[str, Any]): Dictionary matching CONTRACT.md SimulationConfig.
        Output:
            SimulationConfig: Validated SimulationConfig instance.
        """
        return cls(
            seed=data["seed"],
            building=BuildingConfig.from_dict(data["building"]),
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize SimulationConfig to exact CONTRACT.md JSON keys.

        Input:
            None.
        Output:
            dict[str, Any]: Contract-compliant root SimulationConfig dictionary.
        """
        return {
            "seed": self.seed,
            "building": self.building.to_dict(),
        }
