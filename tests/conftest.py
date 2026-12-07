"""Shared pytest fixtures for loading contract schemas and example configs."""

import json
from typing import Any

import pytest

from src.constants import CSV_ENCODING, EXAMPLE_CONFIG_PATH, SCHEMA_PATH


@pytest.fixture(scope="session")
def contract_schema() -> dict[str, Any]:
    """
    Load the canonical Draft 2020-12 JSON Schema from disk once per test session.

    Input:
        None.
    Output:
        dict[str, Any]: Parsed JSON Schema dictionary.
    """
    with SCHEMA_PATH.open("r", encoding=CSV_ENCODING) as schema_file:
        return json.load(schema_file)


@pytest.fixture(scope="session")
def example_config_dict() -> dict[str, Any]:
    """
    Load the canonical Ariel Tower example configuration dictionary.

    Input:
        None.
    Output:
        dict[str, Any]: Parsed example SimulationConfig JSON dictionary.
    """
    with EXAMPLE_CONFIG_PATH.open("r", encoding=CSV_ENCODING) as config_file:
        return json.load(config_file)
