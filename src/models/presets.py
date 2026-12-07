"""Built-in contract-validated building presets shared across CLI, benchmarks, and Web GUI."""

from __future__ import annotations

import json
from typing import Any, Final

from src.constants import (
    CSV_ENCODING,
    DEFAULT_SEED,
    EXAMPLE_CONFIG_PATH,
    RANGE_INCLUSIVE_OFFSET,
)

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


def load_building_presets() -> list[dict[str, Any]]:
    """
    Return the curated list of contract-valid building configuration presets
    (including the canonical Ariel Tower example.config.json).

    Input:
        None.
    Output:
        list[dict[str, Any]]: List of preset descriptor dicts {id, label, description, config}.
    """
    with EXAMPLE_CONFIG_PATH.open("r", encoding=CSV_ENCODING) as cfg_file:
        ariel_config: dict[str, Any] = json.load(cfg_file)

    office_four_car: dict[str, Any] = {
        "seed": DEFAULT_SEED,
        "building": {
            "name": "Destination Dispatch Tower (4 Cars)",
            "address": "100 Innovation Blvd",
            "floors": {"min": OFFICE_FLOORS_MIN, "max": OFFICE_FLOORS_MAX},
            "metadata": {
                "building_type": "office",
                "lobby_floor": OFFICE_FLOORS_MIN,
                "occupants": OFFICE_OCCUPANTS,
                "timezone": "Asia/Jerusalem",
            },
            "elevators": [
                {
                    "id": f"E{idx}",
                    "floors": {
                        "min": OFFICE_FLOORS_MIN,
                        "max": OFFICE_FLOORS_MAX,
                    },
                    "initial_floor": OFFICE_FLOORS_MIN,
                    "max_weight_kg": OFFICE_WEIGHT_KG,
                    "max_persons": OFFICE_PERSONS,
                    "door_open_s": OFFICE_DOOR_OPEN_S,
                    "door_close_s": OFFICE_DOOR_CLOSE_S,
                    "max_speed_floors_per_s": OFFICE_SPEED,
                    "acceleration_floors_per_s2": OFFICE_ACCEL,
                    "boarding_time_s": {
                        "mean": OFFICE_BOARD_MEAN,
                        "std": OFFICE_BOARD_STD,
                        "min": OFFICE_BOARD_MIN,
                    },
                }
                for idx in range(
                    OFFICE_FIRST_CAR, OFFICE_FIRST_CAR + OFFICE_CAR_COUNT
                )
            ],
        },
    }

    zoned_highrise: dict[str, Any] = {
        "seed": DEFAULT_SEED,
        "building": {
            "name": "Skyline Express Tower (3 Zoned Cars)",
            "address": "42 Tower Plaza",
            "floors": {"min": HIGHRISE_MIN_FLOOR, "max": HIGHRISE_MAX_FLOOR},
            "metadata": {
                "building_type": "mixed",
                "lobby_floor": OFFICE_FLOORS_MIN,
                "occupants": HIGHRISE_OCCUPANTS,
                "timezone": "Asia/Jerusalem",
            },
            "elevators": [
                {
                    "id": "E1",
                    "floors": {
                        "min": HIGHRISE_MIN_FLOOR,
                        "max": HIGHRISE_LOW_MAX,
                    },
                    "initial_floor": OFFICE_FLOORS_MIN,
                    "max_weight_kg": HIGHRISE_LOCAL_WEIGHT,
                    "max_persons": HIGHRISE_LOCAL_PERSONS,
                    "door_open_s": OFFICE_DOOR_OPEN_S,
                    "door_close_s": OFFICE_DOOR_CLOSE_S,
                    "max_speed_floors_per_s": HIGHRISE_LOCAL_SPEED,
                    "acceleration_floors_per_s2": HIGHRISE_LOCAL_ACCEL,
                    "boarding_time_s": {
                        "mean": OFFICE_BOARD_MEAN,
                        "std": OFFICE_BOARD_STD,
                        "min": OFFICE_BOARD_MIN,
                    },
                },
                {
                    "id": "E2",
                    "floors": list(HIGHRISE_EXPRESS_FLOORS),
                    "initial_floor": HIGHRISE_LOW_MAX,
                    "max_weight_kg": HIGHRISE_EXPRESS_WEIGHT,
                    "max_persons": HIGHRISE_EXPRESS_PERSONS,
                    "door_open_s": OFFICE_DOOR_OPEN_S,
                    "door_close_s": OFFICE_DOOR_CLOSE_S,
                    "max_speed_floors_per_s": HIGHRISE_EXPRESS_SPEED,
                    "acceleration_floors_per_s2": HIGHRISE_EXPRESS_ACCEL,
                    "boarding_time_s": {
                        "mean": OFFICE_BOARD_MEAN,
                        "std": OFFICE_BOARD_STD,
                        "min": OFFICE_BOARD_MIN,
                    },
                },
                {
                    "id": "E3",
                    "floors": {
                        "min": HIGHRISE_MIN_FLOOR,
                        "max": HIGHRISE_MAX_FLOOR,
                    },
                    "initial_floor": OFFICE_FLOORS_MIN,
                    "max_weight_kg": HIGHRISE_LOCAL_WEIGHT,
                    "max_persons": HIGHRISE_LOCAL_PERSONS,
                    "door_open_s": OFFICE_DOOR_OPEN_S,
                    "door_close_s": OFFICE_DOOR_CLOSE_S,
                    "max_speed_floors_per_s": OFFICE_SPEED,
                    "acceleration_floors_per_s2": OFFICE_ACCEL,
                    "boarding_time_s": {
                        "mean": OFFICE_BOARD_MEAN,
                        "std": OFFICE_BOARD_STD,
                        "min": OFFICE_BOARD_MIN,
                    },
                },
            ],
        },
    }

    return [
        {
            "id": "office_4car",
            "label": "Destination Dispatch Tower (4 Cars, 21 Floors)",
            "description": "4 homogeneous cars ideal for Algorithm Race & Destination Grouping comparison.",
            "config": office_four_car,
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
            "config": zoned_highrise,
        },
    ]
