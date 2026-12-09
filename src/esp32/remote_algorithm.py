"""ESP32RemoteAlgorithm implementing AllocationAlgorithm over WiFi HTTP/JSON."""

from __future__ import annotations

import math
import time
from typing import Any, Optional

import httpx

from src.algorithms.base import AllocationAlgorithm
from src.constants import (
    ALGO_ESP32,
    ESP32_ENDPOINT_ALLOCATE,
    ESP32_ENDPOINT_HEALTH,
    ESP32_ENDPOINT_INIT,
    ESP32_ENDPOINT_STATE,
    ESP32_HTTP_TIMEOUT_S,
    ESP32_MAX_HTTP_RETRIES,
    ESP32_RETRY_BACKOFF_S,
    HTTP_STATUS_OK,
    INITIAL_RETRY_ATTEMPT,
    MILLISECONDS_PER_SECOND,
    ZERO_FLOAT,
    ZERO_INT,
)
from src.esp32.protocol import ESP32Protocol
from src.models import (
    ElevatorState,
    Request,
    Response,
    SimulationConfig,
)
from src.validation import ContractValidationError, ContractValidator


class ESP32TransportError(RuntimeError):
    """
    Raised when HTTP/WiFi communication with the ESP32 controller fails or
    returns a malformed or contract-invalid response.

    Input:
        message (str): Diagnostic description of the transport or protocol failure.
    Output:
        ESP32TransportError: RuntimeError subclass identifying remote ESP32 failures.
    """


class ESP32RemoteAlgorithm(AllocationAlgorithm):
    """
    Strategy Pattern adapter delegating real-time elevator allocation over WiFi
    (HTTP/JSON REST) to an ESP32 microcontroller running SmartDestinationDispatch.

    Communicates exclusively via exact CONTRACT.md JSON endpoints:
        GET  /health   -> microcontroller readiness & algorithm info
        POST /init     -> SimulationConfig
        POST /allocate -> Request -> Response
        POST /state    -> ElevatorState

    Input:
        base_url (str): Base HTTP URL of the ESP32 (e.g., 'http://192.168.1.50').
        timeout_s (float): Per-request HTTP timeout in seconds.
        max_retries (int): Retry attempts on transient transport errors.
        validator (Optional[ContractValidator]): Optional reusable ContractValidator.
    Output:
        ESP32RemoteAlgorithm: Ready-to-use AllocationAlgorithm adapter.
    """

    def __init__(
        self,
        base_url: str,
        timeout_s: float = ESP32_HTTP_TIMEOUT_S,
        max_retries: int = ESP32_MAX_HTTP_RETRIES,
        validator: Optional[ContractValidator] = None,
    ) -> None:
        """
        Validate base_url and configure the reusable httpx.Client transport.

        Input:
            base_url (str): Target ESP32 HTTP base URL (must start with http:// or https://).
            timeout_s (float): HTTP socket timeout in seconds (> 0).
            max_retries (int): Maximum retries on transient network failure (>= 0).
            validator (Optional[ContractValidator]): Optional ContractValidator.
        Output:
            None: Raises ValueError if base_url or timeout_s is invalid.
        """
        super().__init__()
        cleaned = base_url.strip().rstrip("/")
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError(
                f"ESP32 base_url must start with 'http://' or 'https://', got '{base_url}'."
            )
        if (
            isinstance(timeout_s, bool)
            or not isinstance(timeout_s, (int, float))
            or not math.isfinite(timeout_s)
            or timeout_s <= ZERO_FLOAT
        ):
            raise ValueError(
                f"timeout_s must be a finite positive number, got {timeout_s}."
            )

        self._base_url: str = cleaned
        self._timeout_s: float = timeout_s
        self._max_retries: int = max(ZERO_INT, max_retries)
        self._protocol: ESP32Protocol = ESP32Protocol(validator=validator)
        self._last_allocate_rtt_ms: Optional[float] = None
        self._client: httpx.Client = httpx.Client(
            base_url=self._base_url,
            timeout=self._timeout_s,
        )

    @property
    def name(self) -> str:
        """
        Return the canonical algorithm identifier for ESP32 remote mode.

        Input:
            None.
        Output:
            str: Constant ALGO_ESP32 ('esp32').
        """
        return ALGO_ESP32

    @property
    def base_url(self) -> str:
        """
        Return the normalized ESP32 base URL.

        Input:
            None.
        Output:
            str: Normalized HTTP URL without trailing slash.
        """
        return self._base_url

    @property
    def last_allocate_rtt_ms(self) -> Optional[float]:
        """
        Return the most recent POST /allocate round-trip latency in milliseconds.

        Input:
            None.
        Output:
            Optional[float]: Round-trip latency in ms, or None before first allocation.
        """
        return self._last_allocate_rtt_ms

    def close(self) -> None:
        """
        Cleanly close the underlying HTTP connection pool.

        Input:
            None.
        Output:
            None.
        """
        self._client.close()

    def __enter__(self) -> ESP32RemoteAlgorithm:
        """
        Enter context manager scope returning this remote allocator instance.

        Input:
            None.
        Output:
            ESP32RemoteAlgorithm: Active allocator instance.
        """
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """
        Exit context manager scope and close the HTTP connection pool.

        Input:
            exc_type (Any): Exception class if raised in block.
            exc_val (Any): Exception value if raised in block.
            exc_tb (Any): Exception traceback if raised in block.
        Output:
            None.
        """
        _ = (exc_type, exc_val, exc_tb)
        self.close()

    def _request_json(
        self,
        method: str,
        endpoint: str,
        payload: Optional[dict[str, Any]] = None,
        retryable: bool = True,
    ) -> dict[str, Any]:
        """
        Send an HTTP JSON request to the ESP32 with bounded retry & clean error reporting.

        Input:
            method (str): HTTP method ('GET' or 'POST').
            endpoint (str): Target endpoint path (e.g., '/allocate').
            payload (Optional[dict[str, Any]]): Optional JSON request body.
            retryable (bool): Whether transport timeouts may be retried safely
                (False for non-idempotent POST /allocate).
        Output:
            dict[str, Any]: Parsed JSON response object from the ESP32.
        """
        last_error: Optional[Exception] = None
        total_attempts = (
            self._max_retries + INITIAL_RETRY_ATTEMPT
            if retryable
            else INITIAL_RETRY_ATTEMPT
        )

        for attempt in range(total_attempts):
            try:
                if method == "GET":
                    resp = self._client.get(endpoint)
                else:
                    resp = self._client.post(endpoint, json=payload)

                if resp.status_code != HTTP_STATUS_OK:
                    raise ESP32TransportError(
                        f"ESP32 {method} {endpoint} returned HTTP {resp.status_code}: "
                        f"{resp.text}"
                    )
                parsed = resp.json()
                if not isinstance(parsed, dict):
                    raise ESP32TransportError(
                        f"ESP32 {method} {endpoint} returned non-object JSON: {type(parsed).__name__}"
                    )
                return parsed
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt + INITIAL_RETRY_ATTEMPT < total_attempts:
                    time.sleep(ESP32_RETRY_BACKOFF_S)
                    continue
            except ValueError as exc:
                raise ESP32TransportError(
                    f"ESP32 {method} {endpoint} returned invalid JSON: {exc}"
                ) from exc

        raise ESP32TransportError(
            f"Unable to reach ESP32 at {self._base_url}{endpoint} after "
            f"{total_attempts} attempt(s): {last_error}"
        ) from last_error

    def health_check(self) -> dict[str, Any]:
        """
        Query GET /health on the ESP32 controller to verify WiFi reachability.

        Input:
            None.
        Output:
            dict[str, Any]: Health response JSON payload from the ESP32.
        """
        return self._request_json("GET", ESP32_ENDPOINT_HEALTH)

    def initialize(self, config: SimulationConfig) -> None:
        """
        Transmit the validated SimulationConfig to the ESP32 via POST /init.

        Input:
            config (SimulationConfig): Validated SimulationConfig for the run.
        Output:
            None: Raises RuntimeError if ESP32 initialization fails.
        """
        super().initialize(config)
        payload = self._protocol.serialize_init(config)
        self._request_json("POST", ESP32_ENDPOINT_INIT, payload=payload)

    def allocate(self, request: Request) -> Response:
        """
        Send an online Request to the ESP32 via POST /allocate and validate the
        returned Response against CONTRACT.md Schema + Section-13 Rule #8.

        Input:
            request (Request): Incoming passenger Destination Dispatch request.
        Output:
            Response: Contract-validated elevator assignment from the ESP32.
        """
        if self._config is None:
            raise RuntimeError(
                "ESP32RemoteAlgorithm must be initialized before allocate()."
            )
        payload = self._protocol.serialize_request(request, self._config)
        t_start = time.perf_counter()
        raw_response = self._request_json(
            "POST",
            ESP32_ENDPOINT_ALLOCATE,
            payload=payload,
            retryable=False,
        )
        self._last_allocate_rtt_ms = (
            time.perf_counter() - t_start
        ) * MILLISECONDS_PER_SECOND
        try:
            return self._protocol.parse_response(
                raw_response,
                request=request,
                config=self._config,
            )
        except ContractValidationError as exc:
            raise ESP32TransportError(
                f"ESP32 returned contract-invalid Response for '{request.request_id}': {exc}"
            ) from exc

    def update_state(self, state: ElevatorState) -> None:
        """
        Forward an integer-floor ElevatorState snapshot to the ESP32 via POST /state.

        Input:
            state (ElevatorState): Latest dynamic elevator telemetry snapshot.
        Output:
            None.
        """
        super().update_state(state)
        if self._config is None:
            return
        payload = self._protocol.serialize_state(state, self._config)
        self._request_json("POST", ESP32_ENDPOINT_STATE, payload=payload)
