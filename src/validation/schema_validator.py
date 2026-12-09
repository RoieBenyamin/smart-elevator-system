"""Draft 2020-12 JSON Schema validator bound to elevator-contract.schema.json."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Final

from jsonschema import Draft202012Validator, TypeChecker, validators

from src.constants import (
    CSV_ENCODING_BOM_SAFE,
    FIRST_INDEX,
    REQUIRED_SCHEMA_DEFS,
    SCHEMA_DEFS_KEY,
    SCHEMA_META_KEY,
    SCHEMA_PATH,
    SCHEMA_REF_KEY,
)
from src.validation.exceptions import ContractValidationError

ROOT_PATH_LABEL: Final[str] = "$"
PATH_SEPARATOR: Final[str] = "."


def _is_strict_json_integer(_checker: TypeChecker, instance: Any) -> bool:
    """
    Verify JSON Schema 'integer' type strictly as Python int (rejecting bool and floats
    such as 42.0 or 0.0).

    Input:
        _checker (TypeChecker): Active jsonschema TypeChecker instance.
        instance (Any): Candidate JSON value being type-checked.
    Output:
        bool: True only when instance is an exact Python int and not a bool.
    """
    return isinstance(instance, int) and not isinstance(instance, bool)


STRICT_TYPE_CHECKER: Final[TypeChecker] = Draft202012Validator.TYPE_CHECKER.redefine(
    "integer", _is_strict_json_integer
)
StrictDraft202012Validator = validators.extend(
    Draft202012Validator, type_checker=STRICT_TYPE_CHECKER
)


def _check_no_nonfinite_numbers(value: Any, path: str = ROOT_PATH_LABEL) -> None:
    """
    Recursively verify that no float inside a JSON payload is NaN or infinite.

    Input:
        value (Any): Parsed JSON object, list, or primitive value.
        path (str): Dot-separated JSON path for clear error diagnostics.
    Output:
        None: Raises ContractValidationError if any NaN/Inf float is found.
    """
    if isinstance(value, float) and not math.isfinite(value):
        raise ContractValidationError(
            f"Non-finite floating point value '{value}' is not permitted.",
            field_path=path,
        )
    if isinstance(value, dict):
        for key, item in value.items():
            _check_no_nonfinite_numbers(item, f"{path}{PATH_SEPARATOR}{key}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _check_no_nonfinite_numbers(item, f"{path}[{idx}]")


class SchemaValidator:
    """
    Validates raw JSON payloads against Draft 2020-12 definitions in
    contracts/elevator-contract.schema.json with additionalProperties: false
    and strict integer type checking.

    Input:
        schema_path (Path): Path to elevator-contract.schema.json.
    Output:
        SchemaValidator: Initialized validator with precompiled $def validators.
    """

    def __init__(self, schema_path: Path = SCHEMA_PATH) -> None:
        """
        Load and compile strict Draft 2020-12 validators for every contract $def.

        Input:
            schema_path (Path): Path to the JSON Schema file.
        Output:
            None: Raises ContractValidationError if the schema file is missing or invalid.
        """
        if not schema_path.is_file():
            raise ContractValidationError(
                f"Contract schema file not found: {schema_path}"
            )
        with schema_path.open("r", encoding=CSV_ENCODING_BOM_SAFE) as schema_file:
            self._schema: dict[str, Any] = json.load(schema_file)

        Draft202012Validator.check_schema(self._schema)
        self._validators: dict[str, Any] = {}

        schema_defs: dict[str, Any] = self._schema.get(SCHEMA_DEFS_KEY, {})
        for def_name in REQUIRED_SCHEMA_DEFS:
            if def_name not in schema_defs:
                raise ContractValidationError(
                    f"Required $def '{def_name}' missing from {schema_path}."
                )
            subschema: dict[str, Any] = {
                SCHEMA_META_KEY: self._schema[SCHEMA_META_KEY],
                SCHEMA_DEFS_KEY: schema_defs,
                SCHEMA_REF_KEY: f"#/{SCHEMA_DEFS_KEY}/{def_name}",
            }
            self._validators[def_name] = StrictDraft202012Validator(subschema)

    def validate(self, payload: Any, def_name: str) -> None:
        """
        Validate an arbitrary JSON payload against a specific contract $def.

        Input:
            payload (Any): Raw parsed JSON data to validate.
            def_name (str): Target schema definition name inside $defs.
        Output:
            None: Raises ContractValidationError on the first schema violation.
        """
        if def_name not in self._validators:
            raise ContractValidationError(
                f"Unknown schema definition '{def_name}'."
            )
        _check_no_nonfinite_numbers(payload)

        validator = self._validators[def_name]
        errors = sorted(
            validator.iter_errors(payload),
            key=lambda err: [str(part) for part in err.absolute_path],
        )
        if errors:
            first_error = errors[FIRST_INDEX]
            if first_error.absolute_path:
                field_path = ROOT_PATH_LABEL + PATH_SEPARATOR + PATH_SEPARATOR.join(
                    str(part) for part in first_error.absolute_path
                )
            else:
                field_path = ROOT_PATH_LABEL
            raise ContractValidationError(
                message=first_error.message,
                field_path=field_path,
            )
