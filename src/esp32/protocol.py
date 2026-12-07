"""Strict CONTRACT.md JSON serialization & validation for the ESP32 HTTP protocol."""

from __future__ import annotations

from typing import Any, Optional

from src.models import (
    ElevatorState,
    Request,
    Response,
    SimulationConfig,
)
from src.validation import ContractValidator


class ESP32Protocol:
    """
    Stateless contract codec guaranteeing every JSON message exchanged between
    the PC simulator and the ESP32 microcontroller strictly obeys CONTRACT.md
    with zero extra keys and full Section-13 validation.

    Input:
        validator (Optional[ContractValidator]): Optional reusable ContractValidator.
    Output:
        ESP32Protocol: Codec instance for /init, /allocate, and /state messages.
    """

    def __init__(self, validator: Optional[ContractValidator] = None) -> None:
        """
        Bind a ContractValidator for strict payload serialization and parsing.

        Input:
            validator (Optional[ContractValidator]): Optional reusable validator.
        Output:
            None.
        """
        self._validator: ContractValidator = validator or ContractValidator()

    def serialize_init(self, config: SimulationConfig) -> dict[str, Any]:
        """
        Serialize and contract-verify a SimulationConfig for POST /init.

        Input:
            config (SimulationConfig): Active simulation configuration.
        Output:
            dict[str, Any]: Exact CONTRACT.md SimulationConfig JSON dictionary.
        """
        payload = config.to_dict()
        self._validator.validate_config_dict(payload)
        return payload

    def serialize_request(
        self,
        request: Request,
        config: SimulationConfig,
    ) -> dict[str, Any]:
        """
        Serialize and contract-verify a Request for POST /allocate.

        Input:
            request (Request): Incoming passenger request.
            config (SimulationConfig): Active configuration for Rule #6 verification.
        Output:
            dict[str, Any]: Exact CONTRACT.md Request JSON dictionary.
        """
        payload = request.to_dict()
        self._validator.validate_request(payload, config)
        return payload

    def serialize_state(
        self,
        state: ElevatorState,
        config: SimulationConfig,
    ) -> dict[str, Any]:
        """
        Serialize and contract-verify an integer-floor ElevatorState for POST /state.

        Input:
            state (ElevatorState): Latest dynamic elevator telemetry snapshot.
            config (SimulationConfig): Active configuration for floor/queue checks.
        Output:
            dict[str, Any]: Exact CONTRACT.md ElevatorState JSON dictionary.
        """
        payload = state.to_dict()
        self._validator.validate_elevator_state(payload, config)
        return payload

    def parse_response(
        self,
        data: dict[str, Any],
        request: Request,
        config: SimulationConfig,
    ) -> Response:
        """
        Validate a raw JSON Response returned by the ESP32 against Schema + Rule #8.

        Input:
            data (dict[str, Any]): Raw JSON object returned by POST /allocate.
            request (Request): Original Request being answered.
            config (SimulationConfig): Active building configuration.
        Output:
            Response: Contract-validated immutable Response domain model.
        """
        return self._validator.validate_response(data, request, config)
