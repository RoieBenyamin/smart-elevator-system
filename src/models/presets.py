"""Built-in contract-validated building presets shared across CLI, benchmarks, and Web GUI."""

from __future__ import annotations

import json
from typing import Any, Final

from src.constants import (
    BUILDING_TYPE_MIXED,
    BUILDING_TYPE_OFFICE,
    CSV_ENCODING_BOM_SAFE,
    DEFAULT_SEED,
    EXAMPLE_CONFIG_PATH,
    RANGE_INCLUSIVE_OFFSET,
)
from src.models.floor_set import FLOOR_RANGE_MAX_KEY, FLOOR_RANGE_MIN_KEY

PRESET_TIMEZONE: Final[str] = "Asia/Jerusalem"
OFFICE_FLOORS_MIN: Final[int] = 0
OFFICE_FLOORS_MAX: Final[int] = 20
OFFICE_CAR_COUNT: Final[int] = 4
OFFICE_FIRST_CAR: Final[int] = 1
OFFICE_OCCUPANTS: Final[int] = 1200
OFFICE_WEIGHT_KG: Final[float] = 1200.0
OFFICE_PERSONS: Final[int] = 16
OFFICE_DOOR_OPEN_S: Final[float] = 2.0
OFFICE_DOOR_CLOSE_S: Final[float] = 2.0
OFFICE_SPEED: Final[float] = 1.0
OFFICE_ACCEL: Final[float] = 0.4
OFFICE_BOARD_MEAN: Final[float] = 1.0
OFFICE_BOARD_STD: Final[float] = 0.2
OFFICE_BOARD_MIN: Final[float] = 0.3

HIGHRISE_MIN_FLOOR: Final[int] = -1
HIGHRISE_MAX_FLOOR: Final[int] = 24
HIGHRISE_LOW_MAX: Final[int] = 12
HIGHRISE_EXPRESS_FLOORS: Final[list[int]] = [OFFICE_FLOORS_MIN] + list(
    range(HIGHRISE_LOW_MAX, HIGHRISE_MAX_FLOOR + RANGE_INCLUSIVE_OFFSET)
)
HIGHRISE_OCCUPANTS: Final[int] = 1500
HIGHRISE_EXPRESS_SPEED: Final[float] = 1.5
HIGHRISE_EXPRESS_ACCEL: Final[float] = 0.5
HIGHRISE_LOCAL_SPEED: Final[float] = 0.9
HIGHRISE_LOCAL_ACCEL: Final[float] = 0.35
HIGHRISE_EXPRESS_WEIGHT: Final[float] = 1600.0
HIGHRISE_EXPRESS_PERSONS: Final[int] = 20
HIGHRISE_LOCAL_WEIGHT: Final[float] = 1000.0
HIGHRISE_LOCAL_PERSONS: Final[int] = 13


def _build_elevator_preset(
    elevator_id: str,
    floors: dict[str, int] | list[int],
    initial_floor: int,
    max_weight_kg: float,
    max_persons: int,
    max_speed: float,
    acceleration: float,
) -> dict[str, Any]:
    """
    Construct one contract-compliant elevator dictionary with shared door/boarding defaults.

    Input:
        elevator_id (str): Unique elevator identifier (e.g., 'E1').
        floors (dict[str, int] | list[int]): Range object or explicit floor list.
        initial_floor (int): Starting floor at t=0.
        max_weight_kg (float): Weight capacity in kg.
        max_persons (int): Maximum passenger count.
        max_speed (float): Maximum speed in floors/s.
        acceleration (float): Constant acceleration/deceleration in floors/s^2.
    Output:
        dict[str, Any]: Contract-compliant Elevator dictionary.
    """
    return {
        "id": elevator_id,
        "floors": floors,
        "initial_floor": initial_floor,
        "max_weight_kg": max_weight_kg,
        "max_persons": max_persons,
        "door_open_s": OFFICE_DOOR_OPEN_S,
        "door_close_s": OFFICE_DOOR_CLOSE_S,
        "max_speed_floors_per_s": max_speed,
        "acceleration_floors_per_s2": acceleration,
        "boarding_time_s": {
            "mean": OFFICE_BOARD_MEAN,
            "std": OFFICE_BOARD_STD,
            "min": OFFICE_BOARD_MIN,
        },
    }


def _build_office_four_car_preset() -> dict[str, Any]:
    """
    Construct the 4-car homogeneous office tower preset configuration.

    Input:
        None.
    Output:
        dict[str, Any]: Contract-compliant SimulationConfig dictionary.
    """
    floor_range = {
        FLOOR_RANGE_MIN_KEY: OFFICE_FLOORS_MIN,
        FLOOR_RANGE_MAX_KEY: OFFICE_FLOORS_MAX,
    }
    elevators = [
        _build_elevator_preset(
            elevator_id=f"E{idx}",
            floors=dict(floor_range),
            initial_floor=OFFICE_FLOORS_MIN,
            max_weight_kg=OFFICE_WEIGHT_KG,
            max_persons=OFFICE_PERSONS,
            max_speed=OFFICE_SPEED,
            acceleration=OFFICE_ACCEL,
        )
        for idx in range(OFFICE_FIRST_CAR, OFFICE_FIRST_CAR + OFFICE_CAR_COUNT)
    ]
    return {
        "seed": DEFAULT_SEED,
        "building": {
            "name": "Destination Dispatch Tower (4 Cars)",
            "address": "100 Innovation Blvd",
            "floors": floor_range,
            "metadata": {
                "building_type": BUILDING_TYPE_OFFICE,
                "lobby_floor": OFFICE_FLOORS_MIN,
                "occupants": OFFICE_OCCUPANTS,
                "timezone": PRESET_TIMEZONE,
            },
            "elevators": elevators,
        },
    }


def _build_skyline_zoned_preset() -> dict[str, Any]:
    """
    Construct the 3-car zoned high-rise preset configuration.

    Input:
        None.
    Output:
        dict[str, Any]: Contract-compliant SimulationConfig dictionary.
    """
    low_range = {FLOOR_RANGE_MIN_KEY: HIGHRISE_MIN_FLOOR, FLOOR_RANGE_MAX_KEY: HIGHRISE_LOW_MAX}
    full_range = {FLOOR_RANGE_MIN_KEY: HIGHRISE_MIN_FLOOR, FLOOR_RANGE_MAX_KEY: HIGHRISE_MAX_FLOOR}
    elevators = [
        _build_elevator_preset(
            "E1", low_range, OFFICE_FLOORS_MIN, HIGHRISE_LOCAL_WEIGHT,
            HIGHRISE_LOCAL_PERSONS, HIGHRISE_LOCAL_SPEED, HIGHRISE_LOCAL_ACCEL,
        ),
        _build_elevator_preset(
            "E2", list(HIGHRISE_EXPRESS_FLOORS), HIGHRISE_LOW_MAX, HIGHRISE_EXPRESS_WEIGHT,
            HIGHRISE_EXPRESS_PERSONS, HIGHRISE_EXPRESS_SPEED, HIGHRISE_EXPRESS_ACCEL,
        ),
        _build_elevator_preset(
            "E3", full_range, OFFICE_FLOORS_MIN, HIGHRISE_LOCAL_WEIGHT,
            HIGHRISE_LOCAL_PERSONS, OFFICE_SPEED, OFFICE_ACCEL,
        ),
    ]
    return {
        "seed": DEFAULT_SEED,
        "building": {
            "name": "Skyline Express Tower (3 Zoned Cars)",
            "address": "42 Tower Plaza",
            "floors": full_range,
            "metadata": {
                "building_type": BUILDING_TYPE_MIXED,
                "lobby_floor": OFFICE_FLOORS_MIN,
                "occupants": HIGHRISE_OCCUPANTS,
                "timezone": PRESET_TIMEZONE,
            },
            "elevators": elevators,
        },
    }


def load_building_presets() -> list[dict[str, Any]]:
    """
    Return the curated list of contract-valid building configuration presets
    (including the canonical Ariel Tower example.config.json).

    Input:
        None.
    Output:
        list[dict[str, Any]]: List of preset descriptor dicts {id, label, description, config}.
    """
    with EXAMPLE_CONFIG_PATH.open("r", encoding=CSV_ENCODING_BOM_SAFE) as cfg_file:
        ariel_config: dict[str, Any] = json.load(cfg_file)

    return [
        {
            "id": "office_4car",
            "label": "Destination Dispatch Tower (4 Cars, 21 Floors)",
            "description": "4 homogeneous cars ideal for Algorithm Race & Destination Grouping comparison.",
            "config": _build_office_four_car_preset(),
        },
        {
            "id": "ariel_tower",
            "label": "Ariel Tower (CONTRACT.md Reference)",
            "description": "Official CONTRACT.md example config with full-range E1 and high-zone express E2.",
            "config": ariel_config,
        },
        {
            "id": "skyline_zoned",
            "label": "Skyline Express Tower (3 Zoned Cars, 26 Floors)",
            "description": "Low-rise local E1, high-rise express E2, and all-floor service E3.",
            "config": _build_skyline_zoned_preset(),
        },
    ]
