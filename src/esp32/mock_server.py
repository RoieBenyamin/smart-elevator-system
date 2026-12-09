"""Local Python Mock/Loopback ESP32 HTTP server for hardware-free E2E testing."""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

import uvicorn
from fastapi import FastAPI, HTTPException

from src.algorithms.smart_dd import SmartDestinationDispatchAlgorithm
from src.constants import (
    ALGO_SMART_DD,
    ESP32_ENDPOINT_ALLOCATE,
    ESP32_ENDPOINT_HEALTH,
    ESP32_ENDPOINT_INIT,
    ESP32_ENDPOINT_STATE,
    ESP32_MOCK_DEFAULT_HOST,
    ESP32_MOCK_DEFAULT_PORT,
    ESP32_MOCK_SHUTDOWN_TIMEOUT_S,
    ESP32_MOCK_START_MAX_POLLS,
    ESP32_MOCK_START_POLL_S,
    HTTP_STATUS_BAD_REQUEST,
    HTTP_STATUS_UNPROCESSABLE,
    ZERO_INT,
)
from src.models import SimulationConfig
from src.validation import ContractValidationError, ContractValidator


class _MockESP32StateHolder:
    """
    Encapsulates mutable allocator state inside the local ESP32 loopback server.

    Input:
        None.
    Output:
        _MockESP32StateHolder: Stateful holder for active config and Smart DD allocator.
    """

    def __init__(self) -> None:
        """
        Initialize an unconfigured mock ESP32 holder.

        Input:
            None.
        Output:
            None.
        """
        self.lock: threading.Lock = threading.Lock()
        self.validator: ContractValidator = ContractValidator()
        self.config: Optional[SimulationConfig] = None
        self.allocator: SmartDestinationDispatchAlgorithm = (
            SmartDestinationDispatchAlgorithm()
        )

    def health_payload(self) -> dict[str, Any]:
        """
        Return microcontroller readiness and active algorithm metadata.

        Input:
            None.
        Output:
            dict[str, Any]: Health status dictionary.
        """
        with self.lock:
            return {
                "status": "ok",
                "mode": "esp32_mock_loopback",
                "algorithm": ALGO_SMART_DD,
                "initialized": self.config is not None,
                "elevators": (
                    len(self.config.building.elevators)
                    if self.config is not None
                    else ZERO_INT
                ),
            }

    def init_allocator(self, payload: dict[str, Any]) -> dict[str, Any]:
        """
        Validate SimulationConfig and initialize the Smart DD allocator.

        Input:
            payload (dict[str, Any]): Raw CONTRACT.md SimulationConfig JSON object.
        Output:
            dict[str, Any]: Initialization acknowledgement dictionary.
        """
        try:
            config = self.validator.validate_config_dict(payload)
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc

        with self.lock:
            self.config = config
            self.allocator = SmartDestinationDispatchAlgorithm()
            self.allocator.initialize(config)
            return {
                "status": "initialized",
                "building": config.building.name,
                "elevators": len(config.building.elevators),
            }

    def allocate_request(self, payload: dict[str, Any]) -> dict[str, str]:
        """
        Validate an incoming Request and return an exact CONTRACT.md Response JSON.

        Input:
            payload (dict[str, Any]): Raw CONTRACT.md Request JSON object.
        Output:
            dict[str, str]: Exact {'request_id', 'elevator_id'} Response dictionary.
        """
        with self.lock:
            if self.config is None:
                raise HTTPException(
                    status_code=HTTP_STATUS_BAD_REQUEST,
                    detail="ESP32 not initialized. Call POST /init first.",
                )
            try:
                request = self.validator.validate_request(payload, self.config)
            except ContractValidationError as exc:
                raise HTTPException(
                    status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
                ) from exc
            return self.allocator.allocate(request).to_dict()

    def apply_state(self, payload: dict[str, Any]) -> dict[str, str]:
        """
        Validate an incoming ElevatorState snapshot and update shadow state.

        Input:
            payload (dict[str, Any]): Raw CONTRACT.md ElevatorState JSON object.
        Output:
            dict[str, str]: Acknowledgement dictionary.
        """
        with self.lock:
            if self.config is None:
                raise HTTPException(
                    status_code=HTTP_STATUS_BAD_REQUEST,
                    detail="ESP32 not initialized. Call POST /init first.",
                )
            try:
                state = self.validator.validate_elevator_state(payload, self.config)
            except ContractValidationError as exc:
                raise HTTPException(
                    status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
                ) from exc
            self.allocator.update_state(state)
            return {"status": "updated"}


def create_esp32_mock_app() -> FastAPI:
    """
    Create a FastAPI app mimicking the physical ESP32 WiFi HTTP/JSON endpoints
    (/health, /init, /allocate, /state) backed by SmartDestinationDispatchAlgorithm.

    Input:
        None.
    Output:
        FastAPI: ASGI application strictly enforcing CONTRACT.md payloads.
    """
    app = FastAPI(
        title="ESP32 Mock / Loopback Elevator Allocator",
        version="1.0.0",
    )
    holder = _MockESP32StateHolder()
    app.add_api_route(ESP32_ENDPOINT_HEALTH, holder.health_payload, methods=["GET"])
    app.add_api_route(ESP32_ENDPOINT_INIT, holder.init_allocator, methods=["POST"])
    app.add_api_route(
        ESP32_ENDPOINT_ALLOCATE, holder.allocate_request, methods=["POST"]
    )
    app.add_api_route(ESP32_ENDPOINT_STATE, holder.apply_state, methods=["POST"])
    return app


class RunningESP32MockServer:
    """
    Context manager running the local ESP32 loopback HTTP server in a background
    thread for deterministic automated E2E testing and PC-only demos.

    Input:
        host (str): Local bind IP address (default 127.0.0.1).
        port (int): Local TCP port (default 8081).
    Output:
        RunningESP32MockServer: Context manager yielding its base_url.
    """

    def __init__(
        self,
        host: str = ESP32_MOCK_DEFAULT_HOST,
        port: int = ESP32_MOCK_DEFAULT_PORT,
    ) -> None:
        """
        Configure the threaded Uvicorn server instance.

        Input:
            host (str): Bind host address.
            port (int): Bind TCP port.
        Output:
            None.
        """
        self._host: str = host
        self._port: int = port
        self._server: Optional[uvicorn.Server] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def base_url(self) -> str:
        """
        Return the full HTTP base URL of the running mock ESP32 server.

        Input:
            None.
        Output:
            str: Base URL string (e.g., 'http://127.0.0.1:8081').
        """
        return f"http://{self._host}:{self._port}"

    def start(self) -> None:
        """
        Start the mock ESP32 Uvicorn server thread and wait until ready.

        Input:
            None.
        Output:
            None: Raises RuntimeError if the server fails to start in time.
        """
        config = uvicorn.Config(
            create_esp32_mock_app(),
            host=self._host,
            port=self._port,
            log_level="error",
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()

        for _ in range(ESP32_MOCK_START_MAX_POLLS):
            if self._server.started:
                return
            if not self._thread.is_alive():
                break
            time.sleep(ESP32_MOCK_START_POLL_S)
        raise RuntimeError(
            f"Mock ESP32 server failed to start on {self.base_url}."
        )

    def stop(self) -> None:
        """
        Signal graceful shutdown and join the mock server thread.

        Input:
            None.
        Output:
            None.
        """
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=ESP32_MOCK_SHUTDOWN_TIMEOUT_S)

    def __enter__(self) -> RunningESP32MockServer:
        """
        Enter context manager by starting the mock ESP32 server.

        Input:
            None.
        Output:
            RunningESP32MockServer: Started server instance.
        """
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """
        Exit context manager and cleanly shut down the mock server.

        Input:
            exc_type (Any): Exception type, if raised.
            exc_val (Any): Exception instance, if raised.
            exc_tb (Any): Traceback, if raised.
        Output:
            None.
        """
        _ = (exc_type, exc_val, exc_tb)
        self.stop()
