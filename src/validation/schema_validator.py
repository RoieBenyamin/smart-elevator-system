"""Draft 2020-12 JSON Schema validator bound to elevator-contract.schema.json."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Final

from jsonschema import Draft202012Validator

from src.constants import (
    CSV_ENCODING,
    REQUIRED_SCHEMA_DEFS,
    SCHEMA_DEFS_KEY,
    SCHEMA_PATH,
)
from src.validation.exceptions import ContractValidationError

ROOT_PATH_LABEL: Final[str] = "$"
PATH_SEPARATOR: Final[str] = "."
FIRST_ERROR_INDEX: Final[int] = 0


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
    contracts/elevator-contract.schema.json with additionalProperties: false.

    Input:
        schema_path (Path): Path to elevator-contract.schema.json.
    Output:
        SchemaValidator: Initialized validator with precompiled $def validators.
    """

    def __init__(self, schema_path: Path = SCHEMA_PATH) -> None:
        """
        Load and compile Draft 2020-12 validators for every contract $def.

        Input:
            schema_path (Path): Path to the JSON Schema file.
        Output:
            None: Raises ContractValidationError if the schema file is missing or invalid.
        """
        if not schema_path.is_file():
            raise ContractValidationError(
                f"Contract schema file not found: {schema_path}"
            )
        with schema_path.open("r", encoding=CSV_ENCODING) as schema_file:
            self._schema: dict[str, Any] = json.load(schema_file)

        Draft202012Validator.check_schema(self._schema)
        self._validators: dict[str, Draft202012Validator] = {}

        schema_defs: dict[str, Any] = self._schema.get(SCHEMA_DEFS_KEY, {})
        for def_name in REQUIRED_SCHEMA_DEFS:
            if def_name not in schema_defs:
                raise ContractValidationError(
                    f"Required $def '{def_name}' missing from {schema_path}."
                )
            subschema: dict[str, Any] = {
                "$schema": self._schema["$schema"],
                SCHEMA_DEFS_KEY: schema_defs,
                "$ref": f"#/{SCHEMA_DEFS_KEY}/{def_name}",
            }
            self._validators[def_name] = Draft202012Validator(subschema)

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
            key=lambda err: list(err.absolute_path),
        )
        if errors:
            first_error = errors[FIRST_ERROR_INDEX]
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
