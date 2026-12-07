"""Initial setup, constants, and JSON Schema contract sanity tests."""

import copy
from pathlib import Path
from typing import Any, Final

import pytest
from jsonschema import Draft202012Validator, ValidationError

from src import constants

EXPECTED_SUBDIRECTORIES: Final[tuple[str, ...]] = (
    "contracts",
    "contracts/examples",
    "docs",
    "firmware/include",
    "firmware/src",
    "src/models",
    "src/validation",
    "src/physics",
    "src/generator",
    "src/simulator",
    "src/algorithms",
    "src/esp32",
    "src/web",
    "src/web/static/js",
    "tests/unit",
    "tests/integration",
    "tests/e2e",
)

EXPECTED_REQUESTS_HEADERS: Final[tuple[str, ...]] = (
    "request_id",
    "time_s",
    "src",
    "dst",
)
EXPECTED_OUTPUT_HEADERS: Final[tuple[str, ...]] = (
    "request_id",
    "time_s",
    "src",
    "dst",
    "elevator_id",
    "event",
    "floor",
)

SAMPLE_REQUEST_ID: Final[str] = "R1"
SAMPLE_ELEVATOR_ID: Final[str] = "E1"
SAMPLE_TIME_S: Final[float] = 3.10
SAMPLE_PICKUP_TIME_S: Final[float] = 5.10
SAMPLE_SRC_FLOOR: Final[int] = 0
SAMPLE_DST_FLOOR: Final[int] = 7
SAMPLE_QUEUE: Final[list[int]] = [0, 7]
SAMPLE_PERSONS: Final[int] = 2
SAMPLE_LOAD_KG: Final[float] = 150.0
NEGATIVE_TIME_S: Final[float] = -0.1
DUPLICATE_FLOORS_LIST: Final[list[int]] = [0, 5, 5]
EMPTY_FLOORS_LIST: Final[list[int]] = []
INVALID_EVENT_NAME: Final[str] = "ARRIVED"
EXTRA_KEY_NAME: Final[str] = "unexpected_extra_field"
EXTRA_KEY_VALUE: Final[str] = "forbidden"
ZERO_VALUE: Final[int] = 0


def _build_def_validator(
    schema: dict[str, Any],
    def_name: str,
) -> Draft202012Validator:
    """
    Create a Draft 2020-12 validator targeting a specific $defs entry.

    Input:
        schema (dict[str, Any]): Full contract JSON Schema dictionary.
        def_name (str): Name of the definition inside $defs to validate against.
    Output:
        Draft202012Validator: Configured validator bound to the requested $def.
    """
    subschema: dict[str, Any] = {
        "$schema": schema["$schema"],
        "$defs": schema[constants.SCHEMA_DEFS_KEY],
        "$ref": f"#/{constants.SCHEMA_DEFS_KEY}/{def_name}",
    }
    return Draft202012Validator(subschema)


@pytest.mark.unit
def test_project_directory_structure_exists() -> None:
    """
    Verify that all required project directories and contract files exist.

    Input:
        None.
    Output:
        None: Raises AssertionError if any expected path is missing.
    """
    for rel_dir in EXPECTED_SUBDIRECTORIES:
        target: Path = constants.PROJECT_ROOT / rel_dir
        assert target.is_dir(), f"Missing expected directory: {target}"

    assert constants.CONTRACT_DOC_PATH.is_file()
    assert constants.SCHEMA_PATH.is_file()
    assert constants.EXAMPLE_CONFIG_PATH.is_file()


@pytest.mark.unit
def test_constants_invariants() -> None:
    """
    Verify core constants obey CONTRACT.md headers and positive physics/capacity bounds.

    Input:
        None.
    Output:
        None: Raises AssertionError if any constant invariant fails.
    """
    assert constants.REQUESTS_CSV_HEADERS == EXPECTED_REQUESTS_HEADERS
    assert constants.OUTPUT_CSV_HEADERS == EXPECTED_OUTPUT_HEADERS
    assert constants.DEFAULT_PASSENGER_WEIGHT_KG > ZERO_VALUE
    assert constants.MAX_OVERFLOW_RETRIES > ZERO_VALUE
    assert constants.FLOAT_TOLERANCE > ZERO_VALUE
    assert constants.ESP32_HTTP_TIMEOUT_S > ZERO_VALUE
    assert constants.WEB_MIN_PLAYBACK_SPEED < constants.WEB_MAX_PLAYBACK_SPEED


@pytest.mark.contract
def test_json_schema_is_valid_draft_2020_12(
    contract_schema: dict[str, Any],
) -> None:
    """
    Verify elevator-contract.schema.json is a valid Draft 2020-12 JSON Schema
    containing every required $defs definition from CONTRACT.md.

    Input:
        contract_schema (dict[str, Any]): Loaded contract JSON Schema fixture.
    Output:
        None: Raises SchemaError or AssertionError if schema is malformed.
    """
    Draft202012Validator.check_schema(contract_schema)
    defined_names: set[str] = set(
        contract_schema[constants.SCHEMA_DEFS_KEY].keys()
    )
    assert constants.REQUIRED_SCHEMA_DEFS.issubset(defined_names)


@pytest.mark.contract
def test_example_config_validates_against_schema(
    contract_schema: dict[str, Any],
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify the canonical Ariel Tower example.config.json passes schema validation.

    Input:
        contract_schema (dict[str, Any]): Loaded contract JSON Schema fixture.
        example_config_dict (dict[str, Any]): Loaded example configuration fixture.
    Output:
        None: Raises ValidationError if the example config violates the schema.
    """
    validator = Draft202012Validator(contract_schema)
    validator.validate(example_config_dict)


@pytest.mark.contract
def test_schema_rejects_extra_keys_at_all_config_levels(
    contract_schema: dict[str, Any],
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify additionalProperties: false rejects unknown keys at root, building,
    metadata, elevator, and boarding_time_s levels.

    Input:
        contract_schema (dict[str, Any]): Loaded contract JSON Schema fixture.
        example_config_dict (dict[str, Any]): Loaded example configuration fixture.
    Output:
        None: Raises AssertionError if any extra key is erroneously accepted.
    """
    validator = Draft202012Validator(contract_schema)

    mutated_root = copy.deepcopy(example_config_dict)
    mutated_root[EXTRA_KEY_NAME] = EXTRA_KEY_VALUE
    with pytest.raises(ValidationError):
        validator.validate(mutated_root)

    mutated_building = copy.deepcopy(example_config_dict)
    mutated_building["building"][EXTRA_KEY_NAME] = EXTRA_KEY_VALUE
    with pytest.raises(ValidationError):
        validator.validate(mutated_building)

    mutated_metadata = copy.deepcopy(example_config_dict)
    mutated_metadata["building"]["metadata"][EXTRA_KEY_NAME] = EXTRA_KEY_VALUE
    with pytest.raises(ValidationError):
        validator.validate(mutated_metadata)

    mutated_elevator = copy.deepcopy(example_config_dict)
    mutated_elevator["building"]["elevators"][ZERO_VALUE][EXTRA_KEY_NAME] = (
        EXTRA_KEY_VALUE
    )
    with pytest.raises(ValidationError):
        validator.validate(mutated_elevator)

    mutated_boarding = copy.deepcopy(example_config_dict)
    mutated_boarding["building"]["elevators"][ZERO_VALUE]["boarding_time_s"][
        EXTRA_KEY_NAME
    ] = EXTRA_KEY_VALUE
    with pytest.raises(ValidationError):
        validator.validate(mutated_boarding)


@pytest.mark.contract
def test_schema_rejects_invalid_floors_arrays(
    contract_schema: dict[str, Any],
) -> None:
    """
    Verify Floors rejects empty floor lists and duplicate floor entries.

    Input:
        contract_schema (dict[str, Any]): Loaded contract JSON Schema fixture.
    Output:
        None: Raises AssertionError if invalid floor arrays pass validation.
    """
    floors_validator = _build_def_validator(
        contract_schema, constants.SCHEMA_DEF_FLOORS
    )

    with pytest.raises(ValidationError):
        floors_validator.validate(EMPTY_FLOORS_LIST)

    with pytest.raises(ValidationError):
        floors_validator.validate(DUPLICATE_FLOORS_LIST)


@pytest.mark.contract
def test_schema_validates_runtime_messages(
    contract_schema: dict[str, Any],
) -> None:
    """
    Verify Request, Response, ElevatorState, and OutputCsvRow definitions accept
    valid payloads and reject negative time, invalid events, or extra keys.

    Input:
        contract_schema (dict[str, Any]): Loaded contract JSON Schema fixture.
    Output:
        None: Raises AssertionError or ValidationError on mismatch.
    """
    request_validator = _build_def_validator(
        contract_schema, constants.SCHEMA_DEF_REQUEST
    )
    response_validator = _build_def_validator(
        contract_schema, constants.SCHEMA_DEF_RESPONSE
    )
    state_validator = _build_def_validator(
        contract_schema, constants.SCHEMA_DEF_ELEVATOR_STATE
    )
    output_validator = _build_def_validator(
        contract_schema, constants.SCHEMA_DEF_OUTPUT_CSV_ROW
    )

    valid_request: dict[str, Any] = {
        "request_id": SAMPLE_REQUEST_ID,
        "time_s": SAMPLE_TIME_S,
        "src": SAMPLE_SRC_FLOOR,
        "dst": SAMPLE_DST_FLOOR,
    }
    request_validator.validate(valid_request)

    invalid_request = dict(valid_request)
    invalid_request["time_s"] = NEGATIVE_TIME_S
    with pytest.raises(ValidationError):
        request_validator.validate(invalid_request)

    extra_request = dict(valid_request)
    extra_request[EXTRA_KEY_NAME] = EXTRA_KEY_VALUE
    with pytest.raises(ValidationError):
        request_validator.validate(extra_request)

    extra_floors_validator = _build_def_validator(
        contract_schema, constants.SCHEMA_DEF_FLOORS
    )
    with pytest.raises(ValidationError):
        extra_floors_validator.validate({"min": 0, "max": 10, EXTRA_KEY_NAME: EXTRA_KEY_VALUE})

    requests_csv_validator = _build_def_validator(
        contract_schema, constants.SCHEMA_DEF_REQUESTS_CSV_ROW
    )
    with pytest.raises(ValidationError):
        requests_csv_validator.validate(extra_request)

    valid_response: dict[str, Any] = {
        "request_id": SAMPLE_REQUEST_ID,
        "elevator_id": SAMPLE_ELEVATOR_ID,
    }
    response_validator.validate(valid_response)

    extra_response = dict(valid_response)
    extra_response[EXTRA_KEY_NAME] = EXTRA_KEY_VALUE
    with pytest.raises(ValidationError):
        response_validator.validate(extra_response)

    valid_state: dict[str, Any] = {
        "elevator_id": SAMPLE_ELEVATOR_ID,
        "time_s": SAMPLE_PICKUP_TIME_S,
        "floor": SAMPLE_SRC_FLOOR,
        "queue": SAMPLE_QUEUE,
        "persons": SAMPLE_PERSONS,
        "load_kg": SAMPLE_LOAD_KG,
    }
    state_validator.validate(valid_state)

    non_int_floor_state = dict(valid_state)
    non_int_floor_state["floor"] = SAMPLE_TIME_S
    with pytest.raises(ValidationError):
        state_validator.validate(non_int_floor_state)

    extra_state = dict(valid_state)
    extra_state[EXTRA_KEY_NAME] = EXTRA_KEY_VALUE
    with pytest.raises(ValidationError):
        state_validator.validate(extra_state)

    valid_output: dict[str, Any] = {
        "request_id": SAMPLE_REQUEST_ID,
        "time_s": SAMPLE_PICKUP_TIME_S,
        "src": SAMPLE_SRC_FLOOR,
        "dst": SAMPLE_DST_FLOOR,
        "elevator_id": SAMPLE_ELEVATOR_ID,
        "event": constants.EVENT_PICKUP,
        "floor": SAMPLE_SRC_FLOOR,
    }
    output_validator.validate(valid_output)

    invalid_output = dict(valid_output)
    invalid_output["event"] = INVALID_EVENT_NAME
    with pytest.raises(ValidationError):
        output_validator.validate(invalid_output)

    extra_output = dict(valid_output)
    extra_output[EXTRA_KEY_NAME] = EXTRA_KEY_VALUE
    with pytest.raises(ValidationError):
        output_validator.validate(extra_output)
