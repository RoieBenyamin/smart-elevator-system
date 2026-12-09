"""Pydantic request payload schemas for the Smart Elevator Web GUI FastAPI API."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from src.constants import (
    ALGO_SMART_DD,
    MIN_REQUEST_COUNT,
    MIN_VALID_TIME_S,
    PROFILE_MORNING_UP_PEAK,
    RACE_DEFAULT_ALGORITHMS,
    WEB_DEFAULT_GUI_DURATION_S,
    WEB_DEFAULT_GUI_REQUEST_COUNT,
    WEB_MAX_DURATION_S,
    WEB_MAX_GUI_REQUEST_COUNT,
    WEB_MAX_OUTPUT_ROWS_EXPORT,
    WEB_MAX_REQUESTS_PER_CALL,
)


class ValidateConfigPayload(BaseModel):
    """
    Request body wrapping a raw SimulationConfig JSON dictionary for validation.

    Input:
        config (dict[str, Any]): Raw SimulationConfig JSON payload.
    Output:
        ValidateConfigPayload: Validated API input model.
    """

    config: dict[str, Any]


class GenerateRequestsPayload(BaseModel):
    """
    Request body for deterministic traffic generation via the Web GUI.

    Input:
        config (dict[str, Any]): Raw SimulationConfig JSON dictionary.
        profile (str): Traffic profile name.
        count (int): Number of requests to generate.
        duration_s (float): Generation arrival window in seconds.
        seed (Optional[int]): Optional RNG seed override.
    Output:
        GenerateRequestsPayload: Validated API input model.
    """

    config: dict[str, Any]
    profile: str = Field(default=PROFILE_MORNING_UP_PEAK)
    count: int = Field(
        default=WEB_DEFAULT_GUI_REQUEST_COUNT,
        ge=MIN_REQUEST_COUNT,
        le=WEB_MAX_GUI_REQUEST_COUNT,
    )
    duration_s: float = Field(
        default=WEB_DEFAULT_GUI_DURATION_S,
        ge=MIN_VALID_TIME_S,
        le=WEB_MAX_DURATION_S,
        allow_inf_nan=False,
    )
    seed: Optional[int] = Field(default=None)


class SimulatePayload(BaseModel):
    """
    Request body to execute a single simulation run and obtain animation trace & KPIs.

    Input:
        config (dict[str, Any]): Raw SimulationConfig JSON dictionary.
        requests (list[dict[str, Any]]): Bounded list of Request dictionaries.
        algorithm (str): Algorithm identifier ('fcfs', 'scan', 'smart_dd', 'esp32').
        esp32_url (Optional[str]): Optional ESP32 base URL when algorithm == 'esp32'.
    Output:
        SimulatePayload: Validated API input model.
    """

    config: dict[str, Any]
    requests: list[dict[str, Any]] = Field(max_length=WEB_MAX_REQUESTS_PER_CALL)
    algorithm: str = Field(default=ALGO_SMART_DD)
    esp32_url: Optional[str] = Field(default=None)


class RacePayload(BaseModel):
    """
    Request body to run synchronized Algorithm Race mode on identical inputs.

    Input:
        config (dict[str, Any]): Raw SimulationConfig JSON dictionary.
        requests (list[dict[str, Any]]): Bounded list of Request dictionaries.
        algorithms (list[str]): Ordered list of algorithm names to race.
    Output:
        RacePayload: Validated API input model.
    """

    config: dict[str, Any]
    requests: list[dict[str, Any]] = Field(max_length=WEB_MAX_REQUESTS_PER_CALL)
    algorithms: list[str] = Field(
        default_factory=lambda: list(RACE_DEFAULT_ALGORITHMS)
    )


class ExportCsvPayload(BaseModel):
    """
    Request body for downloading validated CONTRACT.md Section-12 output.csv.

    Input:
        output_rows (list[dict[str, Any]]): Bounded list of OutputCsvRow dictionaries.
    Output:
        ExportCsvPayload: Validated API input model.
    """

    output_rows: list[dict[str, Any]] = Field(
        max_length=WEB_MAX_OUTPUT_ROWS_EXPORT
    )
