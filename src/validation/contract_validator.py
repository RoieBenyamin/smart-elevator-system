"""Full CONTRACT.md validator enforcing JSON Schema + all 8 Section-13 rules."""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Final, Optional

from src.constants import (
    CSV_DELIMITER,
    CSV_ENCODING,
    CSV_NEWLINE,
    OUTPUT_CSV_HEADERS,
    REQUESTS_CSV_HEADERS,
    RULE_BOARDING_MIN_LE_MEAN,
    RULE_ELEVATOR_FLOORS_SUBSET,
    RULE_FLOOR_RANGE_ORDER,
    RULE_INITIAL_FLOOR_IN_ELEVATOR,
    RULE_LOBBY_FLOOR_IN_BUILDING,
    RULE_REQUEST_VALID_AND_SERVABLE,
    RULE_RESPONSE_ELIGIBLE_ELEVATOR,
    RULE_UNIQUE_ELEVATOR_IDS,
    SCHEMA_DEF_ELEVATOR_STATE,
    SCHEMA_DEF_OUTPUT_CSV_ROW,
    SCHEMA_DEF_REQUEST,
    SCHEMA_DEF_RESPONSE,
    SCHEMA_DEF_SIMULATION_CONFIG,
    SCHEMA_PATH,
)
from src.models import (
    BuildingConfig,
    ElevatorConfig,
    ElevatorState,
    EventType,
    FloorSet,
    OutputRow,
    Request,
    Response,
    SimulationConfig,
)
from src.validation.exceptions import (
    ContractValidationError,
    SemanticRuleError,
)
from src.validation.schema_validator import SchemaValidator

CSV_FIRST_DATA_LINE_NUMBER: Final[int] = 2
DECIMAL_MARKER_DISALLOWED: Final[str] = ","
COL_REQUEST_ID: Final[int] = 0
COL_TIME_S: Final[int] = 1
COL_SRC: Final[int] = 2
COL_DST: Final[int] = 3
COL_ELEVATOR_ID: Final[int] = 4
COL_EVENT: Final[int] = 5
COL_FLOOR: Final[int] = 6


def _parse_strict_csv_int(raw: str, field_name: str, row_label: str) -> int:
    """
    Parse a strict integer token from a CSV cell without accepting floats.

    Input:
        raw (str): Raw CSV cell text.
        field_name (str): Column name for error context.
        row_label (str): Row identifier (e.g., 'line 2') for error context.
    Output:
        int: Parsed integer value.
    """
    stripped = raw.strip()
    if not stripped or "_" in stripped:
        raise ContractValidationError(
            f"Invalid integer '{raw}' for column '{field_name}'.",
            field_path=row_label,
        )
    try:
        return int(stripped)
    except ValueError as exc:
        raise ContractValidationError(
            f"Invalid integer '{raw}' for column '{field_name}'.",
            field_path=row_label,
        ) from exc


def _parse_strict_csv_float(raw: str, field_name: str, row_label: str) -> float:
    """
    Parse a finite decimal float from a CSV cell using dot decimal separator.

    Input:
        raw (str): Raw CSV cell text.
        field_name (str): Column name for error context.
        row_label (str): Row identifier for error context.
    Output:
        float: Parsed finite floating-point number.
    """
    stripped = raw.strip()
    if not stripped or DECIMAL_MARKER_DISALLOWED in stripped:
        raise ContractValidationError(
            f"Invalid decimal number '{raw}' for column '{field_name}'.",
            field_path=row_label,
        )
    try:
        parsed = float(stripped)
    except ValueError as exc:
        raise ContractValidationError(
            f"Invalid float '{raw}' for column '{field_name}'.",
            field_path=row_label,
        ) from exc
    if not math.isfinite(parsed):
        raise ContractValidationError(
            f"Non-finite float '{raw}' for column '{field_name}'.",
            field_path=row_label,
        )
    return parsed


class ContractValidator:
    """
    Single entry point for validating all CONTRACT.md JSON messages and CSV files
    against Draft 2020-12 JSON Schema AND all 8 Section-13 semantic rules.

    Input:
        schema_path (Path): Path to elevator-contract.schema.json.
    Output:
        ContractValidator: Ready-to-use strict contract validator instance.
    """

    def __init__(self, schema_path: Path = SCHEMA_PATH) -> None:
        """
        Initialize ContractValidator with a compiled SchemaValidator.

        Input:
            schema_path (Path): Path to the JSON Schema file.
        Output:
            None.
        """
        self._schema_validator = SchemaValidator(schema_path=schema_path)

    def _validate_floor_range_order(
        self,
        floors_raw: dict[str, Any] | list[int],
        field_path: str,
    ) -> FloorSet:
        """
        Enforce Section 13 Rule #4 (max >= min) and construct a FloorSet.

        Input:
            floors_raw (dict[str, Any] | list[int]): Schema-validated Floors payload.
            field_path (str): JSON path for error reporting.
        Output:
            FloorSet: Validated FloorSet instance.
        """
        if isinstance(floors_raw, dict) and floors_raw["max"] < floors_raw["min"]:
            raise SemanticRuleError(
                message=(
                    f"Floor range max ({floors_raw['max']}) must be >= "
                    f"min ({floors_raw['min']})."
                ),
                rule_number=RULE_FLOOR_RANGE_ORDER,
                field_path=field_path,
            )
        return FloorSet.from_raw(floors_raw)

    def validate_config_dict(self, data: dict[str, Any]) -> SimulationConfig:
        """
        Validate a raw SimulationConfig dictionary against JSON Schema and
        Section 13 Rules #1, #2, #3, #4, #5, and #7.

        Input:
            data (dict[str, Any]): Raw parsed JSON configuration dictionary.
        Output:
            SimulationConfig: Validated immutable SimulationConfig domain model.
        """
        self._schema_validator.validate(data, SCHEMA_DEF_SIMULATION_CONFIG)

        building_raw: dict[str, Any] = data["building"]
        building_floors = self._validate_floor_range_order(
            building_raw["floors"],
            field_path="$.building.floors",
        )

        # Rule #7: lobby_floor must belong to building floors when present
        metadata_raw: Optional[dict[str, Any]] = building_raw.get("metadata")
        if metadata_raw is not None and "lobby_floor" in metadata_raw:
            lobby_floor = metadata_raw["lobby_floor"]
            if not building_floors.contains(lobby_floor):
                raise SemanticRuleError(
                    message=(
                        f"lobby_floor ({lobby_floor}) is not in building floors."
                    ),
                    rule_number=RULE_LOBBY_FLOOR_IN_BUILDING,
                    field_path="$.building.metadata.lobby_floor",
                )

        seen_elevator_ids: set[str] = set()
        for idx, elev_raw in enumerate(building_raw["elevators"]):
            elev_path = f"$.building.elevators[{idx}]"
            elev_id: str = elev_raw["id"]

            # Rule #1: elevator IDs must be unique
            if elev_id in seen_elevator_ids:
                raise SemanticRuleError(
                    message=f"Duplicate elevator id '{elev_id}'.",
                    rule_number=RULE_UNIQUE_ELEVATOR_IDS,
                    field_path=f"{elev_path}.id",
                )
            seen_elevator_ids.add(elev_id)

            # Rule #4: floor range max >= min
            elev_floors = self._validate_floor_range_order(
                elev_raw["floors"],
                field_path=f"{elev_path}.floors",
            )

            # Rule #2: elevator floors must be a subset of building floors
            if not elev_floors.is_subset_of(building_floors):
                invalid_floors = sorted(elev_floors.floors - building_floors.floors)
                raise SemanticRuleError(
                    message=(
                        f"Elevator '{elev_id}' serves floors outside building floors: "
                        f"{invalid_floors}."
                    ),
                    rule_number=RULE_ELEVATOR_FLOORS_SUBSET,
                    field_path=f"{elev_path}.floors",
                )

            # Rule #3: initial_floor must belong to elevator floors
            initial_floor: int = elev_raw["initial_floor"]
            if not elev_floors.contains(initial_floor):
                raise SemanticRuleError(
                    message=(
                        f"Elevator '{elev_id}' initial_floor ({initial_floor}) is not "
                        "in the elevator's served floors."
                    ),
                    rule_number=RULE_INITIAL_FLOOR_IN_ELEVATOR,
                    field_path=f"{elev_path}.initial_floor",
                )

            # Rule #5: boarding_time_s.min <= boarding_time_s.mean
            boarding_raw: dict[str, Any] = elev_raw["boarding_time_s"]
            if boarding_raw["min"] > boarding_raw["mean"]:
                raise SemanticRuleError(
                    message=(
                        f"Elevator '{elev_id}' boarding_time_s.min "
                        f"({boarding_raw['min']}) > mean ({boarding_raw['mean']})."
                    ),
                    rule_number=RULE_BOARDING_MIN_LE_MEAN,
                    field_path=f"{elev_path}.boarding_time_s",
                )

        return SimulationConfig.from_dict(data)

    def validate_config_file(self, path: Path) -> SimulationConfig:
        """
        Load a JSON configuration file from disk and validate it strictly.

        Input:
            path (Path): Filesystem path to config.json.
        Output:
            SimulationConfig: Validated SimulationConfig domain model.
        """
        if not path.is_file():
            raise ContractValidationError(f"Configuration file not found: {path}")
        try:
            with path.open("r", encoding=CSV_ENCODING) as config_file:
                raw_data = json.load(config_file)
        except json.JSONDecodeError as exc:
            raise ContractValidationError(
                f"Malformed JSON in '{path}': {exc.msg}"
            ) from exc
        return self.validate_config_dict(raw_data)

    def validate_request(
        self,
        data: dict[str, Any],
        config: SimulationConfig,
        field_path: Optional[str] = None,
    ) -> Request:
        """
        Validate a raw Request dictionary against JSON Schema and Section 13 Rule #6.

        Input:
            data (dict[str, Any]): Raw Request JSON dictionary.
            config (SimulationConfig): Active building configuration for servability check.
            field_path (Optional[str]): Optional location label for CSV/batch diagnostics.
        Output:
            Request: Validated Request domain model.
        """
        self._schema_validator.validate(data, SCHEMA_DEF_REQUEST)

        src: int = data["src"]
        dst: int = data["dst"]
        if src == dst:
            raise SemanticRuleError(
                message=f"Request '{data['request_id']}' has src == dst ({src}).",
                rule_number=RULE_REQUEST_VALID_AND_SERVABLE,
                field_path=field_path or "$.dst",
            )

        eligible = config.building.eligible_elevators(src, dst)
        if not eligible:
            raise SemanticRuleError(
                message=(
                    f"Request '{data['request_id']}' ({src} -> {dst}) cannot be served "
                    "by any single elevator in the building."
                ),
                rule_number=RULE_REQUEST_VALID_AND_SERVABLE,
                field_path=field_path or "$",
            )

        return Request.from_dict(data)

    def validate_response(
        self,
        data: dict[str, Any],
        request: Request,
        config: SimulationConfig,
    ) -> Response:
        """
        Validate a raw Response dictionary against JSON Schema and Section 13 Rule #8.

        Input:
            data (dict[str, Any]): Raw Response JSON dictionary.
            request (Request): Original Request that this Response answers.
            config (SimulationConfig): Active building configuration.
        Output:
            Response: Validated Response domain model.
        """
        self._schema_validator.validate(data, SCHEMA_DEF_RESPONSE)

        if data["request_id"] != request.request_id:
            raise ContractValidationError(
                f"Response request_id '{data['request_id']}' does not match "
                f"request '{request.request_id}'.",
                field_path="$.request_id",
            )

        elevator_id: str = data["elevator_id"]
        building: BuildingConfig = config.building
        try:
            elevator: ElevatorConfig = building.get_elevator(elevator_id)
        except KeyError as exc:
            raise SemanticRuleError(
                message=f"Response references unknown elevator_id '{elevator_id}'.",
                rule_number=RULE_RESPONSE_ELIGIBLE_ELEVATOR,
                field_path="$.elevator_id",
            ) from exc

        if not elevator.serves_trip(request.src, request.dst):
            raise SemanticRuleError(
                message=(
                    f"Assigned elevator '{elevator_id}' does not serve both "
                    f"src ({request.src}) and dst ({request.dst})."
                ),
                rule_number=RULE_RESPONSE_ELIGIBLE_ELEVATOR,
                field_path="$.elevator_id",
            )

        return Response.from_dict(data)

    def validate_elevator_state(
        self,
        data: dict[str, Any],
        config: SimulationConfig,
    ) -> ElevatorState:
        """
        Validate a raw ElevatorState dictionary against JSON Schema and building
        elevator definitions (enforcing strict int floor and valid stop queue).

        Input:
            data (dict[str, Any]): Raw ElevatorState JSON dictionary.
            config (SimulationConfig): Active building configuration.
        Output:
            ElevatorState: Validated ElevatorState domain model.
        """
        self._schema_validator.validate(data, SCHEMA_DEF_ELEVATOR_STATE)

        elevator_id: str = data["elevator_id"]
        try:
            elevator = config.building.get_elevator(elevator_id)
        except KeyError as exc:
            raise ContractValidationError(
                f"ElevatorState references unknown elevator_id '{elevator_id}'.",
                field_path="$.elevator_id",
            ) from exc

        floor_val: int = data["floor"]
        if not (
            config.building.floors.min_floor
            <= floor_val
            <= config.building.floors.max_floor
        ):
            raise ContractValidationError(
                f"ElevatorState floor ({floor_val}) is outside building floor bounds "
                f"[{config.building.floors.min_floor}, {config.building.floors.max_floor}].",
                field_path="$.floor",
            )

        for idx, stop_floor in enumerate(data["queue"]):
            if not elevator.floors.contains(stop_floor):
                raise ContractValidationError(
                    f"Queued stop ({stop_floor}) is not served by elevator '{elevator_id}'.",
                    field_path=f"$.queue[{idx}]",
                )

        return ElevatorState.from_dict(data)

    def validate_output_row(
        self,
        data: dict[str, Any],
        config: Optional[SimulationConfig] = None,
    ) -> OutputRow:
        """
        Validate a single OutputCsvRow dictionary against JSON Schema, event floor
        consistency, and optionally Section 13 Rule #8 when config is supplied.

        Input:
            data (dict[str, Any]): Raw OutputCsvRow dictionary.
            config (Optional[SimulationConfig]): Optional building config for Rule #8 check.
        Output:
            OutputRow: Validated OutputRow domain model.
        """
        self._schema_validator.validate(data, SCHEMA_DEF_OUTPUT_CSV_ROW)
        if data["src"] == data["dst"]:
            raise SemanticRuleError(
                message=f"OutputRow src ({data['src']}) and dst ({data['dst']}) must differ.",
                rule_number=RULE_REQUEST_VALID_SERVABLE_TRIP,
                field_path="$.dst",
            )
        expected_floor = (
            data["dst"]
            if data["event"] == EventType.DROPOFF.value
            else data["src"]
        )
        if data["floor"] != expected_floor:
            raise ContractValidationError(
                f"OutputRow event '{data['event']}' expects floor {expected_floor}, "
                f"got {data['floor']}.",
                field_path="$.floor",
            )
        row = OutputRow.from_dict(data)

        if config is not None:
            try:
                elevator = config.building.get_elevator(row.elevator_id)
            except KeyError as exc:
                raise SemanticRuleError(
                    message=f"OutputRow references unknown elevator_id '{row.elevator_id}'.",
                    rule_number=RULE_RESPONSE_ELIGIBLE_ELEVATOR,
                    field_path="$.elevator_id",
                ) from exc
            if not elevator.serves_trip(row.src, row.dst):
                raise SemanticRuleError(
                    message=(
                        f"OutputRow elevator '{row.elevator_id}' does not serve "
                        f"trip ({row.src} -> {row.dst})."
                    ),
                    rule_number=RULE_RESPONSE_ELIGIBLE_ELEVATOR,
                    field_path="$.elevator_id",
                )

        return row

    def validate_requests_csv(
        self,
        path: Path,
        config: SimulationConfig,
    ) -> list[Request]:
        """
        Read and strictly validate a requests.csv file against CONTRACT.md Section 11
        (exact UTF-8 headers, ascending (time_s, request_id) order, unique IDs, Rule #6).

        Input:
            path (Path): Filesystem path to requests.csv.
            config (SimulationConfig): Active SimulationConfig for Rule #6 validation.
        Output:
            list[Request]: Ordered list of validated Request objects.
        """
        if not path.is_file():
            raise ContractValidationError(f"Requests CSV file not found: {path}")

        requests: list[Request] = []
        seen_ids: set[str] = set()
        previous_sort_key: Optional[tuple[float, str]] = None

        with path.open("r", encoding=CSV_ENCODING, newline=CSV_NEWLINE) as csv_file:
            reader = csv.reader(csv_file, delimiter=CSV_DELIMITER)
            header = next(reader, None)
            if header is None or tuple(header) != REQUESTS_CSV_HEADERS:
                raise ContractValidationError(
                    f"Invalid requests.csv header. Expected {list(REQUESTS_CSV_HEADERS)}, "
                    f"got {header}.",
                    field_path="line 1",
                )

            expected_col_count = len(REQUESTS_CSV_HEADERS)
            for line_num, raw_row in enumerate(
                reader, start=CSV_FIRST_DATA_LINE_NUMBER
            ):
                row_label = f"line {line_num}"
                if len(raw_row) != expected_col_count:
                    raise ContractValidationError(
                        f"Expected {expected_col_count} columns, got {len(raw_row)}.",
                        field_path=row_label,
                    )
                req_id = raw_row[COL_REQUEST_ID].strip()
                time_s = _parse_strict_csv_float(
                    raw_row[COL_TIME_S], "time_s", row_label
                )
                src = _parse_strict_csv_int(raw_row[COL_SRC], "src", row_label)
                dst = _parse_strict_csv_int(raw_row[COL_DST], "dst", row_label)

                if req_id in seen_ids:
                    raise ContractValidationError(
                        f"Duplicate request_id '{req_id}' in requests.csv.",
                        field_path=row_label,
                    )
                seen_ids.add(req_id)

                sort_key = (time_s, req_id)
                if previous_sort_key is not None and sort_key < previous_sort_key:
                    raise ContractValidationError(
                        "requests.csv must be sorted ascending by (time_s, request_id).",
                        field_path=row_label,
                    )
                previous_sort_key = sort_key

                payload: dict[str, Any] = {
                    "request_id": req_id,
                    "time_s": time_s,
                    "src": src,
                    "dst": dst,
                }
                requests.append(
                    self.validate_request(payload, config, field_path=row_label)
                )

        return requests

    def validate_output_csv(
        self,
        path: Path,
        config: Optional[SimulationConfig] = None,
    ) -> list[OutputRow]:
        """
        Read and strictly validate an output.csv file against CONTRACT.md Section 12.

        Input:
            path (Path): Filesystem path to output.csv.
            config (Optional[SimulationConfig]): Optional SimulationConfig for Rule #8 check.
        Output:
            list[OutputRow]: List of validated OutputRow objects.
        """
        if not path.is_file():
            raise ContractValidationError(f"Output CSV file not found: {path}")

        rows: list[OutputRow] = []
        with path.open("r", encoding=CSV_ENCODING, newline=CSV_NEWLINE) as csv_file:
            reader = csv.reader(csv_file, delimiter=CSV_DELIMITER)
            header = next(reader, None)
            if header is None or tuple(header) != OUTPUT_CSV_HEADERS:
                raise ContractValidationError(
                    f"Invalid output.csv header. Expected {list(OUTPUT_CSV_HEADERS)}, "
                    f"got {header}.",
                    field_path="line 1",
                )

            expected_col_count = len(OUTPUT_CSV_HEADERS)
            for line_num, raw_row in enumerate(
                reader, start=CSV_FIRST_DATA_LINE_NUMBER
            ):
                row_label = f"line {line_num}"
                if len(raw_row) != expected_col_count:
                    raise ContractValidationError(
                        f"Expected {expected_col_count} columns, got {len(raw_row)}.",
                        field_path=row_label,
                    )
                payload: dict[str, Any] = {
                    "request_id": raw_row[COL_REQUEST_ID].strip(),
                    "time_s": _parse_strict_csv_float(
                        raw_row[COL_TIME_S], "time_s", row_label
                    ),
                    "src": _parse_strict_csv_int(raw_row[COL_SRC], "src", row_label),
                    "dst": _parse_strict_csv_int(raw_row[COL_DST], "dst", row_label),
                    "elevator_id": raw_row[COL_ELEVATOR_ID].strip(),
                    "event": raw_row[COL_EVENT].strip(),
                    "floor": _parse_strict_csv_int(
                        raw_row[COL_FLOOR], "floor", row_label
                    ),
                }
                validated_row = self.validate_output_row(payload, config=config)
                rows.append(validated_row)

        # Verify per-request lifecycle chronology (ASSIGN <= PICKUP <= DROPOFF) and no duplicate events
        seen_events: dict[tuple[str, EventType], float] = {}
        for row in rows:
            key = (row.request_id, row.event)
            if key in seen_events:
                raise ContractValidationError(
                    f"Duplicate {row.event.value} event for request_id '{row.request_id}'.",
                    field_path="$.event",
                )
            seen_events[key] = row.time_s

        request_ids = {row.request_id for row in rows}
        for req_id in request_ids:
            t_assign = seen_events.get((req_id, EventType.ASSIGN))
            t_pickup = seen_events.get((req_id, EventType.PICKUP))
            t_dropoff = seen_events.get((req_id, EventType.DROPOFF))
            if t_assign is not None and t_pickup is not None and t_pickup < t_assign:
                raise ContractValidationError(
                    f"Output CSV chronology violated for '{req_id}': PICKUP ({t_pickup}) < ASSIGN ({t_assign}).",
                    field_path="$.time_s",
                )
            if t_pickup is not None and t_dropoff is not None and t_dropoff < t_pickup:
                raise ContractValidationError(
                    f"Output CSV chronology violated for '{req_id}': DROPOFF ({t_dropoff}) < PICKUP ({t_pickup}).",
                    field_path="$.time_s",
                )

        return rows
