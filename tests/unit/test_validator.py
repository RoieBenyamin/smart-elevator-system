"""Strict contract validation tests covering JSON Schema, all 8 Section-13 rules, and CSVs."""

import copy
import json
from pathlib import Path
from typing import Any, Final

import pytest

from src.constants import (
    CSV_ENCODING,
    EXAMPLE_CONFIG_PATH,
    RULE_BOARDING_MIN_LE_MEAN,
    RULE_ELEVATOR_FLOORS_SUBSET,
    RULE_FLOOR_RANGE_ORDER,
    RULE_INITIAL_FLOOR_IN_ELEVATOR,
    RULE_LOBBY_FLOOR_IN_BUILDING,
    RULE_REQUEST_VALID_AND_SERVABLE,
    RULE_RESPONSE_ELIGIBLE_ELEVATOR,
    RULE_UNIQUE_ELEVATOR_IDS,
)
from src.models import Request, SimulationConfig
from src.validation import (
    ContractValidationError,
    ContractValidator,
    SemanticRuleError,
)

FIRST_ELEVATOR_IDX: Final[int] = 0
SECOND_ELEVATOR_IDX: Final[int] = 1
EXPRESS_SKIPPED_FLOOR: Final[int] = 5
EXPRESS_VALID_DEST: Final[int] = 15
LOBBY_FLOOR: Final[int] = 0
OUT_OF_RANGE_FLOOR: Final[int] = 99
INVERTED_MIN_FLOOR: Final[int] = 10
INVERTED_MAX_FLOOR: Final[int] = 2
BOARDING_MIN_GT_MEAN: Final[float] = 5.0
VALID_TIME_S: Final[float] = 3.10
EXPRESS_PASS_FLOOR: Final[int] = 4


@pytest.fixture(scope="module")
def validator() -> ContractValidator:
    """
    Provide a reusable ContractValidator instance for all contract tests.

    Input:
        None.
    Output:
        ContractValidator: Initialized ContractValidator bound to canonical schema.
    """
    return ContractValidator()


@pytest.fixture(scope="module")
def ariel_config(validator: ContractValidator) -> SimulationConfig:
    """
    Validate and return the canonical Ariel Tower SimulationConfig.

    Input:
        validator (ContractValidator): Shared ContractValidator fixture.
    Output:
        SimulationConfig: Validated Ariel Tower configuration.
    """
    return validator.validate_config_file(EXAMPLE_CONFIG_PATH)


@pytest.mark.contract
def test_validate_example_config_file_succeeds(
    ariel_config: SimulationConfig,
) -> None:
    """
    Verify example.config.json passes both JSON Schema and all Section-13 checks.

    Input:
        ariel_config (SimulationConfig): Validated example config fixture.
    Output:
        None: Raises AssertionError if parsed fields mismatch expected values.
    """
    assert ariel_config.building.name == "Ariel Tower"
    assert len(ariel_config.building.elevators) == 2


@pytest.mark.contract
def test_rule_1_duplicate_elevator_ids_rejected(
    validator: ContractValidator,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify Section 13 Rule #1 rejects duplicate elevator IDs.

    Input:
        validator (ContractValidator): Contract validator fixture.
        example_config_dict (dict[str, Any]): Valid base config dictionary.
    Output:
        None: Raises AssertionError if Rule #1 is not enforced.
    """
    bad = copy.deepcopy(example_config_dict)
    bad["building"]["elevators"][SECOND_ELEVATOR_IDX]["id"] = bad["building"][
        "elevators"
    ][FIRST_ELEVATOR_IDX]["id"]

    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_config_dict(bad)
    assert exc_info.value.rule_number == RULE_UNIQUE_ELEVATOR_IDS


@pytest.mark.contract
def test_rule_2_elevator_floors_outside_building_rejected(
    validator: ContractValidator,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify Section 13 Rule #2 rejects elevator floors outside building floors.

    Input:
        validator (ContractValidator): Contract validator fixture.
        example_config_dict (dict[str, Any]): Valid base config dictionary.
    Output:
        None: Raises AssertionError if Rule #2 is not enforced.
    """
    bad = copy.deepcopy(example_config_dict)
    bad["building"]["elevators"][SECOND_ELEVATOR_IDX]["floors"] = [
        LOBBY_FLOOR,
        OUT_OF_RANGE_FLOOR,
    ]
    bad["building"]["elevators"][SECOND_ELEVATOR_IDX]["initial_floor"] = LOBBY_FLOOR

    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_config_dict(bad)
    assert exc_info.value.rule_number == RULE_ELEVATOR_FLOORS_SUBSET


@pytest.mark.contract
def test_rule_3_initial_floor_outside_elevator_floors_rejected(
    validator: ContractValidator,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify Section 13 Rule #3 rejects an elevator initial_floor not served by it.

    Input:
        validator (ContractValidator): Contract validator fixture.
        example_config_dict (dict[str, Any]): Valid base config dictionary.
    Output:
        None: Raises AssertionError if Rule #3 is not enforced.
    """
    bad = copy.deepcopy(example_config_dict)
    # E2 only serves [0, 10..20], so floor 5 is inside building but outside E2
    bad["building"]["elevators"][SECOND_ELEVATOR_IDX]["initial_floor"] = (
        EXPRESS_SKIPPED_FLOOR
    )

    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_config_dict(bad)
    assert exc_info.value.rule_number == RULE_INITIAL_FLOOR_IN_ELEVATOR


@pytest.mark.contract
def test_rule_4_inverted_floor_range_rejected(
    validator: ContractValidator,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify Section 13 Rule #4 rejects range Floors with max < min on building and elevator.

    Input:
        validator (ContractValidator): Contract validator fixture.
        example_config_dict (dict[str, Any]): Valid base config dictionary.
    Output:
        None: Raises AssertionError if Rule #4 is not enforced.
    """
    bad_building = copy.deepcopy(example_config_dict)
    bad_building["building"]["floors"] = {
        "min": INVERTED_MIN_FLOOR,
        "max": INVERTED_MAX_FLOOR,
    }
    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_config_dict(bad_building)
    assert exc_info.value.rule_number == RULE_FLOOR_RANGE_ORDER

    bad_elevator = copy.deepcopy(example_config_dict)
    bad_elevator["building"]["elevators"][FIRST_ELEVATOR_IDX]["floors"] = {
        "min": INVERTED_MIN_FLOOR,
        "max": INVERTED_MAX_FLOOR,
    }
    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_config_dict(bad_elevator)
    assert exc_info.value.rule_number == RULE_FLOOR_RANGE_ORDER


@pytest.mark.contract
def test_rule_5_boarding_min_greater_than_mean_rejected(
    validator: ContractValidator,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify Section 13 Rule #5 rejects boarding_time_s with min > mean.

    Input:
        validator (ContractValidator): Contract validator fixture.
        example_config_dict (dict[str, Any]): Valid base config dictionary.
    Output:
        None: Raises AssertionError if Rule #5 is not enforced.
    """
    bad = copy.deepcopy(example_config_dict)
    bad["building"]["elevators"][FIRST_ELEVATOR_IDX]["boarding_time_s"]["min"] = (
        BOARDING_MIN_GT_MEAN
    )

    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_config_dict(bad)
    assert exc_info.value.rule_number == RULE_BOARDING_MIN_LE_MEAN


@pytest.mark.contract
def test_rule_6_request_same_floor_or_unservable_trip_rejected(
    validator: ContractValidator,
    example_config_dict: dict[str, Any],
    ariel_config: SimulationConfig,
) -> None:
    """
    Verify Section 13 Rule #6 rejects src == dst and disjoint-zone unservable trips.

    Input:
        validator (ContractValidator): Contract validator fixture.
        example_config_dict (dict[str, Any]): Valid base config dictionary.
        ariel_config (SimulationConfig): Validated Ariel Tower configuration.
    Output:
        None: Raises AssertionError if Rule #6 is not enforced.
    """
    same_floor_req: dict[str, Any] = {
        "request_id": "R_SAME",
        "time_s": VALID_TIME_S,
        "src": LOBBY_FLOOR,
        "dst": LOBBY_FLOOR,
    }
    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_request(same_floor_req, ariel_config)
    assert exc_info.value.rule_number == RULE_REQUEST_VALID_AND_SERVABLE

    # Build a disjoint-zone building: E1 serves [-2..9], E2 serves [0, 10..20]
    disjoint_raw = copy.deepcopy(example_config_dict)
    disjoint_raw["building"]["elevators"][FIRST_ELEVATOR_IDX]["floors"] = {
        "min": -2,
        "max": 9,
    }
    disjoint_cfg = validator.validate_config_dict(disjoint_raw)

    unservable_req: dict[str, Any] = {
        "request_id": "R_DISJOINT",
        "time_s": VALID_TIME_S,
        "src": EXPRESS_SKIPPED_FLOOR,
        "dst": EXPRESS_VALID_DEST,
    }
    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_request(unservable_req, disjoint_cfg)
    assert exc_info.value.rule_number == RULE_REQUEST_VALID_AND_SERVABLE


@pytest.mark.contract
def test_rule_7_lobby_floor_outside_building_rejected(
    validator: ContractValidator,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify Section 13 Rule #7 rejects metadata.lobby_floor outside building floors.

    Input:
        validator (ContractValidator): Contract validator fixture.
        example_config_dict (dict[str, Any]): Valid base config dictionary.
    Output:
        None: Raises AssertionError if Rule #7 is not enforced.
    """
    bad = copy.deepcopy(example_config_dict)
    bad["building"]["metadata"]["lobby_floor"] = OUT_OF_RANGE_FLOOR

    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_config_dict(bad)
    assert exc_info.value.rule_number == RULE_LOBBY_FLOOR_IN_BUILDING


@pytest.mark.contract
def test_rule_8_response_ineligible_or_unknown_elevator_rejected(
    validator: ContractValidator,
    ariel_config: SimulationConfig,
) -> None:
    """
    Verify Section 13 Rule #8 rejects a Response assigning an elevator that does
    not serve both src and dst, or does not exist.

    Input:
        validator (ContractValidator): Contract validator fixture.
        ariel_config (SimulationConfig): Validated Ariel Tower configuration.
    Output:
        None: Raises AssertionError if Rule #8 is not enforced.
    """
    req = Request(
        request_id="R1",
        time_s=VALID_TIME_S,
        src=EXPRESS_SKIPPED_FLOOR,
        dst=EXPRESS_VALID_DEST,
    )

    # E1 serves 5 -> 15 (valid)
    valid_resp = validator.validate_response(
        {"request_id": "R1", "elevator_id": "E1"},
        request=req,
        config=ariel_config,
    )
    assert valid_resp.elevator_id == "E1"

    # E2 skips floor 5 (violates Rule #8)
    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_response(
            {"request_id": "R1", "elevator_id": "E2"},
            request=req,
            config=ariel_config,
        )
    assert exc_info.value.rule_number == RULE_RESPONSE_ELIGIBLE_ELEVATOR

    # Unknown elevator ID (violates Rule #8)
    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_response(
            {"request_id": "R1", "elevator_id": "E99"},
            request=req,
            config=ariel_config,
        )
    assert exc_info.value.rule_number == RULE_RESPONSE_ELIGIBLE_ELEVATOR


@pytest.mark.contract
def test_schema_rejects_booleans_extra_keys_and_nonfinite_floats(
    validator: ContractValidator,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify strict rejection of booleans as integers, extra properties, and NaN/Inf.

    Input:
        validator (ContractValidator): Contract validator fixture.
        example_config_dict (dict[str, Any]): Valid base config dictionary.
    Output:
        None: Raises AssertionError if malformed payloads pass validation.
    """
    bool_seed = copy.deepcopy(example_config_dict)
    bool_seed["seed"] = True
    with pytest.raises(ContractValidationError):
        validator.validate_config_dict(bool_seed)

    nan_speed = copy.deepcopy(example_config_dict)
    nan_speed["building"]["elevators"][FIRST_ELEVATOR_IDX][
        "max_speed_floors_per_s"
    ] = float("nan")
    with pytest.raises(ContractValidationError):
        validator.validate_config_dict(nan_speed)

    extra_field = copy.deepcopy(example_config_dict)
    extra_field["extra"] = "forbidden"
    with pytest.raises(ContractValidationError):
        validator.validate_config_dict(extra_field)


@pytest.mark.contract
def test_elevator_state_validation_express_passthrough_and_invalid_queue(
    validator: ContractValidator,
    ariel_config: SimulationConfig,
) -> None:
    """
    Verify ElevatorState allows an express car to report a passed integer building
    floor while moving, rejects non-int floors, and rejects unservable queued stops.

    Input:
        validator (ContractValidator): Contract validator fixture.
        ariel_config (SimulationConfig): Validated Ariel Tower configuration.
    Output:
        None: Raises AssertionError on validation mismatch.
    """
    # Express E2 passing floor 4 on its way from 0 to 15 is valid per Section 8
    valid_state = validator.validate_elevator_state(
        {
            "elevator_id": "E2",
            "time_s": VALID_TIME_S,
            "floor": EXPRESS_PASS_FLOOR,
            "queue": [EXPRESS_VALID_DEST],
            "persons": 1,
            "load_kg": 75.0,
        },
        ariel_config,
    )
    assert valid_state.floor == EXPRESS_PASS_FLOOR

    # Non-integer floor rejected
    with pytest.raises(ContractValidationError):
        validator.validate_elevator_state(
            {
                "elevator_id": "E2",
                "time_s": VALID_TIME_S,
                "floor": 4.25,
                "queue": [EXPRESS_VALID_DEST],
            },
            ariel_config,
        )

    # Queue contains floor 5 which E2 does not serve
    with pytest.raises(ContractValidationError):
        validator.validate_elevator_state(
            {
                "elevator_id": "E2",
                "time_s": VALID_TIME_S,
                "floor": LOBBY_FLOOR,
                "queue": [EXPRESS_SKIPPED_FLOOR],
            },
            ariel_config,
        )


@pytest.mark.contract
def test_requests_and_output_csv_validation(
    validator: ContractValidator,
    ariel_config: SimulationConfig,
    tmp_path: Path,
) -> None:
    """
    Verify strict CSV header, ordering, duplicate ID, and event floor validation
    for both requests.csv and output.csv.

    Input:
        validator (ContractValidator): Contract validator fixture.
        ariel_config (SimulationConfig): Validated Ariel Tower configuration.
        tmp_path (Path): Pytest temporary directory fixture.
    Output:
        None: Raises AssertionError if valid/invalid CSVs are mishandled.
    """
    valid_req_csv = tmp_path / "requests.csv"
    valid_req_csv.write_text(
        "request_id,time_s,src,dst\nR1,3.10,0,7\nR2,3.10,0,12\nR3,9.85,10,0\n",
        encoding=CSV_ENCODING,
    )
    parsed_reqs = validator.validate_requests_csv(valid_req_csv, ariel_config)
    assert [r.request_id for r in parsed_reqs] == ["R1", "R2", "R3"]

    unsorted_csv = tmp_path / "unsorted.csv"
    unsorted_csv.write_text(
        "request_id,time_s,src,dst\nR2,9.85,0,12\nR1,3.10,0,7\n",
        encoding=CSV_ENCODING,
    )
    with pytest.raises(ContractValidationError):
        validator.validate_requests_csv(unsorted_csv, ariel_config)

    bad_header_csv = tmp_path / "bad_header.csv"
    bad_header_csv.write_text(
        "id,time,src,dst\nR1,3.10,0,7\n",
        encoding=CSV_ENCODING,
    )
    with pytest.raises(ContractValidationError):
        validator.validate_requests_csv(bad_header_csv, ariel_config)

    valid_out_csv = tmp_path / "output.csv"
    valid_out_csv.write_text(
        "request_id,time_s,src,dst,elevator_id,event,floor\n"
        "R1,3.10,0,7,E1,ASSIGN,0\n"
        "R1,5.10,0,7,E1,PICKUP,0\n"
        "R1,22.22,0,7,E1,DROPOFF,7\n",
        encoding=CSV_ENCODING,
    )
    parsed_out = validator.validate_output_csv(valid_out_csv, ariel_config)
    assert len(parsed_out) == 3

    wrong_floor_out = tmp_path / "wrong_floor_output.csv"
    wrong_floor_out.write_text(
        "request_id,time_s,src,dst,elevator_id,event,floor\n"
        "R1,22.22,0,7,E1,DROPOFF,0\n",
        encoding=CSV_ENCODING,
    )
    with pytest.raises(ContractValidationError):
        validator.validate_output_csv(wrong_floor_out, ariel_config)

    # Duplicate request_id in requests.csv rejected
    dup_req_csv = tmp_path / "dup_requests.csv"
    dup_req_csv.write_text(
        "request_id,time_s,src,dst\nR1,1.00,0,7\nR1,2.00,0,8\n",
        encoding=CSV_ENCODING,
    )
    with pytest.raises(ContractValidationError):
        validator.validate_requests_csv(dup_req_csv, ariel_config)

    # Underscore integer in CSV rejected
    underscore_csv = tmp_path / "underscore_requests.csv"
    underscore_csv.write_text(
        "request_id,time_s,src,dst\nR1,1.00,0,1_0\n",
        encoding=CSV_ENCODING,
    )
    with pytest.raises(ContractValidationError):
        validator.validate_requests_csv(underscore_csv, ariel_config)

    # Mismatched Response.request_id rejected
    req_obj = Request(request_id="R1", time_s=1.0, src=0, dst=7)
    with pytest.raises(ContractValidationError):
        validator.validate_response(
            {"request_id": "R999", "elevator_id": "E1"},
            request=req_obj,
            config=ariel_config,
        )

    # Chronology violation in output.csv (PICKUP before ASSIGN) rejected
    bad_chrono_out = tmp_path / "bad_chrono_output.csv"
    bad_chrono_out.write_text(
        "request_id,time_s,src,dst,elevator_id,event,floor\n"
        "R1,5.00,0,7,E1,ASSIGN,0\n"
        "R1,3.00,0,7,E1,PICKUP,0\n"
        "R1,22.00,0,7,E1,DROPOFF,7\n",
        encoding=CSV_ENCODING,
    )
    with pytest.raises(ContractValidationError):
        validator.validate_output_csv(bad_chrono_out, ariel_config)

    # Missing config file rejected
    with pytest.raises(ContractValidationError):
        validator.validate_config_file(tmp_path / "does_not_exist.json")

    # OutputRow with src == dst rejected with Section-13 Rule #6 SemanticRuleError
    with pytest.raises(SemanticRuleError) as exc_info:
        validator.validate_output_row(
            {
                "request_id": "R1",
                "time_s": 1.0,
                "src": LOBBY_FLOOR,
                "dst": LOBBY_FLOOR,
                "elevator_id": "E1",
                "event": "ASSIGN",
                "floor": LOBBY_FLOOR,
            },
            config=ariel_config,
        )
    assert exc_info.value.rule_number == RULE_REQUEST_VALID_AND_SERVABLE


@pytest.mark.contract
def test_strict_int_whole_floats_bom_and_corrupted_output_lifecycles(
    validator: ContractValidator,
    ariel_config: SimulationConfig,
    example_config_dict: dict[str, Any],
    tmp_path: Path,
) -> None:
    """
    Verify whole-number floats fail as ContractValidationError (never bare ValueError
    or wrong SemanticRuleError), UTF-8 BOM files load cleanly, same-time out-of-order
    request_ids and underscore floats are rejected, and incomplete output.csv lifecycles fail.

    Input:
        validator (ContractValidator): Contract validator fixture.
        ariel_config (SimulationConfig): Validated Ariel Tower configuration.
        example_config_dict (dict[str, Any]): Raw Ariel Tower dictionary.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if any strict contract check fails.
    """
    # Whole-number float seed and lobby_floor rejected as ContractValidationError
    float_seed_cfg = copy.deepcopy(example_config_dict)
    float_seed_cfg["seed"] = 42.0
    with pytest.raises(ContractValidationError):
        validator.validate_config_dict(float_seed_cfg)

    float_lobby_cfg = copy.deepcopy(example_config_dict)
    float_lobby_cfg["building"]["metadata"]["lobby_floor"] = 0.0
    with pytest.raises(ContractValidationError) as lobby_exc:
        validator.validate_config_dict(float_lobby_cfg)
    assert not isinstance(lobby_exc.value, SemanticRuleError)

    # Empty request_id with config=None raises ContractValidationError (not ValueError)
    with pytest.raises(ContractValidationError):
        validator.validate_output_row(
            {
                "request_id": "",
                "time_s": VALID_TIME_S,
                "src": LOBBY_FLOOR,
                "dst": EXPRESS_VALID_DEST,
                "elevator_id": "E1",
                "event": "ASSIGN",
                "floor": LOBBY_FLOOR,
            },
            config=None,
        )

    # UTF-8 BOM JSON & CSV load cleanly
    bom_cfg = tmp_path / "bom.config.json"
    bom_cfg.write_text(json.dumps(example_config_dict), encoding="utf-8-sig")
    assert validator.validate_config_file(bom_cfg).building.name == "Ariel Tower"

    bom_req = tmp_path / "bom.requests.csv"
    bom_req.write_text(
        "request_id,time_s,src,dst\nR1,1.00,0,7\n", encoding="utf-8-sig"
    )
    assert len(validator.validate_requests_csv(bom_req, ariel_config)) == 1

    # Underscore float & same-time out-of-order request_id rejected
    bad_float_csv = tmp_path / "bad_float.csv"
    bad_float_csv.write_text(
        "request_id,time_s,src,dst\nR1,1_0.5,0,7\n", encoding=CSV_ENCODING
    )
    with pytest.raises(ContractValidationError):
        validator.validate_requests_csv(bad_float_csv, ariel_config)

    bad_tie_csv = tmp_path / "bad_tie.csv"
    bad_tie_csv.write_text(
        "request_id,time_s,src,dst\nR2,3.10,0,12\nR1,3.10,0,7\n",
        encoding=CSV_ENCODING,
    )
    with pytest.raises(ContractValidationError):
        validator.validate_requests_csv(bad_tie_csv, ariel_config)

    # Incomplete or mismatched output.csv lifecycles rejected
    bad_lifecycles = (
        "request_id,time_s,src,dst,elevator_id,event,floor\nR1,5.00,0,7,E1,PICKUP,0\n",
        "request_id,time_s,src,dst,elevator_id,event,floor\n"
        "R1,1.00,0,7,E1,ASSIGN,0\nR1,5.00,0,7,E1,PICKUP,0\n",
        "request_id,time_s,src,dst,elevator_id,event,floor\n"
        "R1,10.00,0,7,E1,ASSIGN,0\nR1,5.00,0,7,E1,DROPOFF,7\n",
        "request_id,time_s,src,dst,elevator_id,event,floor\n"
        "R1,1.00,0,7,E1,ASSIGN,0\nR1,3.00,0,7,E1,PICKUP,0\nR1,9.00,0,8,E1,DROPOFF,8\n",
    )
    for idx, content in enumerate(bad_lifecycles):
        bad_out = tmp_path / f"bad_life_{idx}.csv"
        bad_out.write_text(content, encoding=CSV_ENCODING)
        with pytest.raises(ContractValidationError):
            validator.validate_output_csv(bad_out, ariel_config)
