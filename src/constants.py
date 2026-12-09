"""Centralized system constants for the Smart Elevator Allocation System.

All numeric thresholds, file paths, CSV headers, contract literals, physics
factors, traffic profile parameters, ESP32 endpoints, and Web GUI defaults live
here to enforce a strict zero-magic-numbers policy across the entire codebase.
"""

from pathlib import Path
from typing import Final

# ==============================================================================
# Project & Contract File Paths
# ==============================================================================
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
CONTRACTS_DIR: Final[Path] = PROJECT_ROOT / "contracts"
CONTRACT_DOC_PATH: Final[Path] = CONTRACTS_DIR / "CONTRACT.md"
SCHEMA_PATH: Final[Path] = CONTRACTS_DIR / "elevator-contract.schema.json"
EXAMPLE_CONFIG_PATH: Final[Path] = (
    CONTRACTS_DIR / "examples" / "example.config.json"
)
DOCS_DIR: Final[Path] = PROJECT_ROOT / "docs"
FIRMWARE_DIR: Final[Path] = PROJECT_ROOT / "firmware"

# ==============================================================================
# JSON Schema Definition Keys (CONTRACT.md Part B)
# ==============================================================================
SCHEMA_META_KEY: Final[str] = "$schema"
SCHEMA_REF_KEY: Final[str] = "$ref"
SCHEMA_DEFS_KEY: Final[str] = "$defs"
SCHEMA_DEF_FLOORS: Final[str] = "Floors"
SCHEMA_DEF_SIMULATION_CONFIG: Final[str] = "SimulationConfig"
SCHEMA_DEF_BUILDING: Final[str] = "Building"
SCHEMA_DEF_BUILDING_METADATA: Final[str] = "BuildingMetadata"
SCHEMA_DEF_ELEVATOR: Final[str] = "Elevator"
SCHEMA_DEF_ELEVATOR_STATE: Final[str] = "ElevatorState"
SCHEMA_DEF_REQUEST: Final[str] = "Request"
SCHEMA_DEF_RESPONSE: Final[str] = "Response"
SCHEMA_DEF_REQUESTS_CSV_ROW: Final[str] = "RequestsCsvRow"
SCHEMA_DEF_OUTPUT_CSV_ROW: Final[str] = "OutputCsvRow"

REQUIRED_SCHEMA_DEFS: Final[frozenset[str]] = frozenset(
    {
        SCHEMA_DEF_FLOORS,
        SCHEMA_DEF_SIMULATION_CONFIG,
        SCHEMA_DEF_BUILDING,
        SCHEMA_DEF_BUILDING_METADATA,
        SCHEMA_DEF_ELEVATOR,
        SCHEMA_DEF_ELEVATOR_STATE,
        SCHEMA_DEF_REQUEST,
        SCHEMA_DEF_RESPONSE,
        SCHEMA_DEF_REQUESTS_CSV_ROW,
        SCHEMA_DEF_OUTPUT_CSV_ROW,
    }
)

# ==============================================================================
# Contract Enumerations & Structural Limits
# ==============================================================================
BUILDING_TYPE_OFFICE: Final[str] = "office"
BUILDING_TYPE_RESIDENTIAL: Final[str] = "residential"
BUILDING_TYPE_HOTEL: Final[str] = "hotel"
BUILDING_TYPE_HOSPITAL: Final[str] = "hospital"
BUILDING_TYPE_MIXED: Final[str] = "mixed"

VALID_BUILDING_TYPES: Final[frozenset[str]] = frozenset(
    {
        BUILDING_TYPE_OFFICE,
        BUILDING_TYPE_RESIDENTIAL,
        BUILDING_TYPE_HOTEL,
        BUILDING_TYPE_HOSPITAL,
        BUILDING_TYPE_MIXED,
    }
)

EVENT_ASSIGN: Final[str] = "ASSIGN"
EVENT_PICKUP: Final[str] = "PICKUP"
EVENT_DROPOFF: Final[str] = "DROPOFF"

ELEVATOR_STATUS_IDLE: Final[str] = "IDLE"
ELEVATOR_STATUS_MOVING: Final[str] = "MOVING"
ELEVATOR_STATUS_DOOR_OPENING: Final[str] = "DOOR_OPENING"
ELEVATOR_STATUS_BOARDING_ALIGHTING: Final[str] = "BOARDING_ALIGHTING"
ELEVATOR_STATUS_DOOR_CLOSING: Final[str] = "DOOR_CLOSING"

VALID_OUTPUT_EVENTS: Final[frozenset[str]] = frozenset(
    {
        EVENT_ASSIGN,
        EVENT_PICKUP,
        EVENT_DROPOFF,
    }
)

MIN_FLOOR_ITEMS: Final[int] = 1
MIN_BUILDING_ELEVATORS: Final[int] = 1
MIN_ELEVATOR_PERSONS: Final[int] = 1
MIN_OCCUPANTS: Final[int] = 0
MIN_DISTINCT_FLOORS_FOR_TRIP: Final[int] = 2
RANGE_INCLUSIVE_OFFSET: Final[int] = 1
ZERO_INT: Final[int] = 0
ZERO_FLOAT: Final[float] = 0.0
UNIT_STEP: Final[int] = 1
FIRST_INDEX: Final[int] = 0
LAST_INDEX: Final[int] = -1
MIN_UNIT_FRACTION: Final[float] = 0.0
MAX_UNIT_FRACTION: Final[float] = 1.0

# Contract Section 13 Semantic Rule Numbers
RULE_UNIQUE_ELEVATOR_IDS: Final[int] = 1
RULE_ELEVATOR_FLOORS_SUBSET: Final[int] = 2
RULE_INITIAL_FLOOR_IN_ELEVATOR: Final[int] = 3
RULE_FLOOR_RANGE_ORDER: Final[int] = 4
RULE_BOARDING_MIN_LE_MEAN: Final[int] = 5
RULE_REQUEST_VALID_AND_SERVABLE: Final[int] = 6
RULE_LOBBY_FLOOR_IN_BUILDING: Final[int] = 7
RULE_RESPONSE_ELIGIBLE_ELEVATOR: Final[int] = 8

# ==============================================================================
# CSV Format Specification (CONTRACT.md Sections 11 & 12)
# ==============================================================================
CSV_ENCODING: Final[str] = "utf-8"
CSV_ENCODING_BOM_SAFE: Final[str] = "utf-8-sig"
CSV_DELIMITER: Final[str] = ","
CSV_DECIMAL_SEPARATOR: Final[str] = "."
CSV_NUMERIC_UNDERSCORE: Final[str] = "_"
CSV_LINE_TERMINATOR: Final[str] = "\n"
CSV_TIME_DECIMAL_PLACES: Final[int] = 2
CSV_NEWLINE: Final[str] = ""

REQUESTS_CSV_HEADERS: Final[tuple[str, ...]] = (
    "request_id",
    "time_s",
    "src",
    "dst",
)
OUTPUT_CSV_HEADERS: Final[tuple[str, ...]] = (
    "request_id",
    "time_s",
    "src",
    "dst",
    "elevator_id",
    "event",
    "floor",
)

# ==============================================================================
# Physics, Kinematics & Numerical Precision
# ==============================================================================
FLOAT_TOLERANCE: Final[float] = 1e-9
INITIAL_SIMULATION_TIME_S: Final[float] = 0.0
MIN_VALID_TIME_S: Final[float] = 0.0
ZERO_DISTANCE_FLOORS: Final[float] = 0.0
ZERO_VELOCITY_FLOORS_PER_S: Final[float] = 0.0
KINEMATICS_TRIANGULAR_FACTOR: Final[float] = 2.0
BRAKING_DISTANCE_FACTOR: Final[float] = 2.0
HALF_FACTOR: Final[float] = 0.5
SQUARE_EXPONENT: Final[int] = 2
SINGLE_PERSON_STEP: Final[int] = 1
P50_PERCENTILE_FRACTION: Final[float] = 0.50
P95_PERCENTILE_FRACTION: Final[float] = 0.95
ALGO_SIMPLE_ROUND_ROBIN: Final[str] = "round_robin"

DIRECTION_UP: Final[int] = 1
DIRECTION_DOWN: Final[int] = -1
DIRECTION_IDLE: Final[int] = 0

# ==============================================================================
# Capacity, Passenger Weight & Overflow Re-Request Policy (Section 9)
# ==============================================================================
DEFAULT_PASSENGER_WEIGHT_KG: Final[float] = 75.0
INITIAL_PASSENGER_COUNT: Final[int] = 0
INITIAL_LOAD_KG: Final[float] = 0.0
RETRY_REQUEST_ID_SUFFIX: Final[str] = "_retry"
INITIAL_RETRY_ATTEMPT: Final[int] = 1
MAX_OVERFLOW_RETRIES: Final[int] = 20
RETRY_SAFETY_MULTIPLIER: Final[int] = 2

# ==============================================================================
# Deterministic Request Generator Defaults
# ==============================================================================
REQUEST_ID_PREFIX: Final[str] = "R"
FIRST_REQUEST_INDEX: Final[int] = 1
DEFAULT_SEED: Final[int] = 42
DEFAULT_REQUEST_COUNT: Final[int] = 100
DEFAULT_SIMULATION_DURATION_S: Final[float] = 600.0

PROFILE_MORNING_UP_PEAK: Final[str] = "morning_up_peak"
PROFILE_EVENING_DOWN_PEAK: Final[str] = "evening_down_peak"
PROFILE_MIXED: Final[str] = "mixed"
PROFILE_STRESS_TEST: Final[str] = "stress_test"

VALID_TRAFFIC_PROFILES: Final[frozenset[str]] = frozenset(
    {
        PROFILE_MORNING_UP_PEAK,
        PROFILE_EVENING_DOWN_PEAK,
        PROFILE_MIXED,
        PROFILE_STRESS_TEST,
    }
)

MORNING_PEAK_LOBBY_ORIGIN_PROB: Final[float] = 0.80
EVENING_PEAK_LOBBY_DEST_PROB: Final[float] = 0.80
MIXED_LOBBY_TRIP_PROB: Final[float] = 0.40
MIXED_LOBBY_ORIGIN_SPLIT: Final[float] = 0.50
STRESS_BURST_PROB: Final[float] = 0.65
STRESS_BURST_WINDOW_FRACTION: Final[float] = 0.15
STRESS_BURST_CENTERS: Final[tuple[float, ...]] = (0.15, 0.50, 0.85)
STRESS_LOBBY_TRIP_PROB: Final[float] = 0.70
DEFAULT_GROUND_FLOOR: Final[int] = 0
MIN_REQUEST_COUNT: Final[int] = 1
PEAK_BETA_SHAPE_LOW: Final[float] = 2.0
PEAK_BETA_SHAPE_HIGH: Final[float] = 3.0
CLI_EXIT_OK: Final[int] = 0
CLI_EXIT_ERROR: Final[int] = 1
MIN_TCP_PORT: Final[int] = 1
MAX_TCP_PORT: Final[int] = 65535

# ==============================================================================
# Allocation Algorithms
# ==============================================================================
ALGO_FCFS: Final[str] = "fcfs"
ALGO_SCAN: Final[str] = "scan"
ALGO_SMART_DD: Final[str] = "smart_dd"
# Ablation variant: Smart DD marginal cost only, without the heuristic
# adjustments (grouping bonus, zone weight, lobby bias). Benchmark use only.
ALGO_SMART_DD_PURE: Final[str] = "smart_dd_pure"
ALGO_ESP32: Final[str] = "esp32"

VALID_ALGORITHM_NAMES: Final[frozenset[str]] = frozenset(
    {
        ALGO_FCFS,
        ALGO_SCAN,
        ALGO_SMART_DD,
        ALGO_ESP32,
    }
)

INFINITE_COST: Final[float] = float("inf")
# Penalty (seconds) for pulling an idle car away from the lobby.
IDLE_LOBBY_BIAS_S: Final[float] = 0.5
# Dimensionless factor applied to IDLE_LOBBY_BIAS_S in non-office buildings,
# where less traffic starts at the lobby.
NON_OFFICE_LOBBY_BIAS_FACTOR: Final[float] = 0.25
CAPACITY_OVERFLOW_PENALTY_S: Final[float] = 10000.0
MARGINAL_DELAY_WEIGHT: Final[float] = 1.0
SHARED_DESTINATION_BONUS_S: Final[float] = 1.5
ADJACENT_DESTINATION_BONUS_S: Final[float] = 0.75
ADJACENT_FLOOR_SPAN: Final[int] = 1
ZONE_EXCLUSIVITY_WEIGHT_S: Final[float] = 0.25
MAX_ROLLOUT_ITERATIONS: Final[int] = 200

# ==============================================================================
# ESP32 WiFi HTTP/JSON Protocol
# ==============================================================================
ESP32_DEFAULT_PORT: Final[int] = 80
ESP32_MOCK_DEFAULT_HOST: Final[str] = "127.0.0.1"
ESP32_MOCK_DEFAULT_PORT: Final[int] = 8081
ESP32_HTTP_TIMEOUT_S: Final[float] = 5.0
ESP32_MAX_HTTP_RETRIES: Final[int] = 2
ESP32_RETRY_BACKOFF_S: Final[float] = 0.15
ESP32_MOCK_START_POLL_S: Final[float] = 0.05
ESP32_MOCK_START_MAX_POLLS: Final[int] = 60
ESP32_MOCK_SHUTDOWN_TIMEOUT_S: Final[float] = 3.0
ESP32_ENDPOINT_HEALTH: Final[str] = "/health"
ESP32_ENDPOINT_INIT: Final[str] = "/init"
ESP32_ENDPOINT_ALLOCATE: Final[str] = "/allocate"
ESP32_ENDPOINT_STATE: Final[str] = "/state"
HTTP_STATUS_OK: Final[int] = 200

# ==============================================================================
# Web GUI & Animation Defaults
# ==============================================================================
WEB_STATIC_DIR: Final[Path] = PROJECT_ROOT / "src" / "web" / "static"
WEB_DEFAULT_HOST: Final[str] = "127.0.0.1"
WEB_DEFAULT_PORT: Final[int] = 8000
WEB_TARGET_FPS: Final[int] = 60
WEB_MIN_PLAYBACK_SPEED: Final[float] = 0.5
WEB_MAX_PLAYBACK_SPEED: Final[float] = 20.0
WEB_DEFAULT_PLAYBACK_SPEED: Final[float] = 1.0
LIVE_REQUEST_ID_PREFIX: Final[str] = "LIVE_"
LIVE_EXIT_FADE_DURATION_S: Final[float] = 2.0
LIVE_DEFAULT_SPEED: Final[float] = 1.0
LIVE_MIN_SPEED: Final[float] = 0.5
LIVE_MAX_SPEED: Final[float] = 20.0
LIVE_TICK_INTERVAL_S: Final[float] = 0.04
LIVE_MAX_WALL_DT_S: Final[float] = 0.1
MILLISECONDS_PER_SECOND: Final[float] = 1000.0
LIVE_WS_IDLE_POLL_S: Final[float] = 0.05
WEB_DEFAULT_GUI_REQUEST_COUNT: Final[int] = 45
WEB_DEFAULT_GUI_DURATION_S: Final[float] = 180.0
WEB_MAX_GUI_REQUEST_COUNT: Final[int] = 2000
WEB_MAX_REQUESTS_PER_CALL: Final[int] = 5000
WEB_MAX_OUTPUT_ROWS_EXPORT: Final[int] = 20000
WEB_MAX_DURATION_S: Final[float] = 86400.0
BYTES_PER_MEGABYTE: Final[int] = 1024 * 1024
WEB_MAX_UPLOAD_FILE_BYTES: Final[int] = 5 * BYTES_PER_MEGABYTE
WEB_UPLOAD_OVERFLOW_BYTE: Final[int] = 1
HTTP_STATUS_UNPROCESSABLE: Final[int] = 422
HTTP_STATUS_BAD_REQUEST: Final[int] = 400
HTTP_STATUS_BAD_GATEWAY: Final[int] = 502
RACE_DEFAULT_ALGORITHMS: Final[tuple[str, ...]] = (
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
)

# ==============================================================================
# Reproducible Benchmark Suite Defaults (Issue #11)
# ==============================================================================
BENCHMARK_DEFAULT_SEEDS: Final[tuple[int, ...]] = tuple(range(1, 21))
BENCHMARK_MIN_SEEDS_FOR_STD: Final[int] = 2
BENCHMARK_DEFAULT_REQUEST_COUNT: Final[int] = 80
# 80 requests in 720 s (about 6.7 per minute) keeps every preset below
# saturation. 240 s is the documented peak-load run (see docs/RESULTS.md).
BENCHMARK_DEFAULT_DURATION_S: Final[float] = 720.0
BENCHMARK_PEAK_DURATION_S: Final[float] = 240.0
BENCHMARK_ALGORITHMS: Final[tuple[str, ...]] = (
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
    ALGO_SMART_DD_PURE,
)
PERCENTAGE_SCALE: Final[float] = 100.0
