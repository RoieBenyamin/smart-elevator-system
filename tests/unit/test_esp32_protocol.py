"""Unit tests for ESP32Protocol strict serialization and ESP32RemoteAlgorithm error handling."""

import json
from typing import Final

import httpx
import pytest

from src.algorithms import AlgorithmFactory
from src.constants import ALGO_ESP32, EXAMPLE_CONFIG_PATH
from src.esp32 import ESP32Protocol, ESP32RemoteAlgorithm, ESP32TransportError
from src.models import ElevatorState, Request, SimulationConfig
from src.validation import ContractValidationError, ContractValidator

FLOOR_ZERO: Final[int] = 0
FLOOR_FIVE: Final[int] = 5
FLOOR_TWELVE: Final[int] = 12
TIME_ONE: Final[float] = 1.0
FAST_TIMEOUT_S: Final[float] = 0.25
ZERO_RETRIES: Final[int] = 0
UNREACHABLE_LOCAL_URL: Final[str] = "http://127.0.0.1:19999"


@pytest.fixture(scope="module")
def ariel_config() -> SimulationConfig:
    """
    Load and validate the Ariel Tower SimulationConfig for ESP32 protocol tests.

    Input:
        None.
    Output:
        SimulationConfig: Validated Ariel Tower configuration.
    """
    return ContractValidator().validate_config_file(EXAMPLE_CONFIG_PATH)


@pytest.mark.unit
def test_esp32_protocol_exact_contract_serialization_and_response_validation(
    ariel_config: SimulationConfig,
) -> None:
    """
    Verify ESP32Protocol emits exact CONTRACT.md JSON dictionaries with zero
    extra keys and rejects invalid or Rule-#8-violating ESP32 responses.

    Input:
        ariel_config (SimulationConfig): Validated Ariel Tower config fixture.
    Output:
        None: Raises AssertionError on serialization or validation failure.
    """
    protocol = ESP32Protocol()

    init_payload = protocol.serialize_init(ariel_config)
    assert set(init_payload.keys()) == {"seed", "building"}

    req = Request(
        request_id="R1",
        time_s=TIME_ONE,
        src=FLOOR_FIVE,
        dst=FLOOR_TWELVE,
    )
    req_payload = protocol.serialize_request(req, ariel_config)
    assert set(req_payload.keys()) == {"request_id", "time_s", "src", "dst"}

    state = ElevatorState(
        elevator_id="E1",
        time_s=TIME_ONE,
        floor=FLOOR_ZERO,
        queue=(FLOOR_FIVE, FLOOR_TWELVE),
        persons=1,
        load_kg=75.0,
    )
    state_payload = protocol.serialize_state(state, ariel_config)
    assert set(state_payload.keys()) == {
        "elevator_id",
        "time_s",
        "floor",
        "queue",
        "persons",
        "load_kg",
    }

    # Valid Response parses cleanly
    parsed = protocol.parse_response(
        {"request_id": "R1", "elevator_id": "E1"},
        req,
        ariel_config,
    )
    assert parsed.elevator_id == "E1"

    # Extra key rejected
    with pytest.raises(ContractValidationError):
        protocol.parse_response(
            {"request_id": "R1", "elevator_id": "E1", "extra": "forbidden"},
            req,
            ariel_config,
        )

    # Rule #8 violation (E2 skips floor 5) rejected
    with pytest.raises(ContractValidationError):
        protocol.parse_response(
            {"request_id": "R1", "elevator_id": "E2"},
            req,
            ariel_config,
        )


@pytest.mark.unit
def test_esp32_remote_algorithm_validation_and_unreachable_host_errors() -> None:
    """
    Verify Factory requires esp32_url, invalid URL schemes are rejected, and
    unreachable ESP32 hosts surface clean RuntimeError diagnostics.

    Input:
        None.
    Output:
        None: Raises AssertionError if error handling fails.
    """
    with pytest.raises(ValueError, match="esp32-url"):
        AlgorithmFactory.create(ALGO_ESP32)

    with pytest.raises(ValueError, match="http://"):
        ESP32RemoteAlgorithm(base_url="192.168.1.50")

    remote = ESP32RemoteAlgorithm(
        base_url=UNREACHABLE_LOCAL_URL,
        timeout_s=FAST_TIMEOUT_S,
        max_retries=ZERO_RETRIES,
    )
    try:
        with pytest.raises(RuntimeError, match="Unable to reach ESP32"):
            remote.health_check()
    finally:
        remote.close()


@pytest.mark.unit
def test_esp32_remote_error_branches_retries_and_context_manager(
    ariel_config: SimulationConfig,
) -> None:
    """
    Verify ESP32RemoteAlgorithm rejects NaN timeout, raises before initialize(),
    raises ESP32TransportError on HTTP 500, malformed JSON, non-object JSON, and
    contract-invalid responses, retries GET /health but never retries POST /allocate,
    and closes cleanly as a context manager.

    Input:
        ariel_config (SimulationConfig): Validated Ariel Tower config fixture.
    Output:
        None: Raises AssertionError if any error branch behaves improperly.
    """
    with pytest.raises(ValueError):
        ESP32RemoteAlgorithm(base_url="http://127.0.0.1:8081", timeout_s=float("nan"))

    req = Request(request_id="R1", time_s=TIME_ONE, src=FLOOR_FIVE, dst=FLOOR_TWELVE)
    with ESP32RemoteAlgorithm(base_url="http://127.0.0.1:8081") as uninit:
        with pytest.raises(RuntimeError, match="initialized"):
            uninit.allocate(req)

    # HTTP 500, invalid JSON, non-object JSON, and contract-invalid Response
    def _make_remote(handler: httpx.MockTransport) -> ESP32RemoteAlgorithm:
        """
        Build an ESP32RemoteAlgorithm wired to an in-memory httpx MockTransport.

        Input:
            handler (httpx.MockTransport): Custom HTTP mock transport handler.
        Output:
            ESP32RemoteAlgorithm: Configured remote adapter using the mock transport.
        """
        remote = ESP32RemoteAlgorithm(
            base_url="http://mock-esp32",
            timeout_s=FAST_TIMEOUT_S,
            max_retries=1,
        )
        remote._client.close()
        remote._client = httpx.Client(base_url="http://mock-esp32", transport=handler)
        return remote

    for mock_resp in (
        httpx.Response(500, text="internal error"),
        httpx.Response(200, text="{not valid json"),
        httpx.Response(200, text=json.dumps([1, 2, 3])),
    ):
        with _make_remote(httpx.MockTransport(lambda _r, r=mock_resp: r)) as rem:
            with pytest.raises(ESP32TransportError):
                rem.health_check()

    # Contract-invalid Response (Rule #8: E2 skips floor 5)
    def _bad_alloc_handler(request: httpx.Request) -> httpx.Response:
        """
        Return HTTP 200 on /init and an ineligible E2 assignment on /allocate.

        Input:
            request (httpx.Request): Outgoing mock HTTP request.
        Output:
            httpx.Response: Synthetic response violating Section 13 Rule #8.
        """
        if request.url.path == "/init":
            return httpx.Response(200, json={"status": "initialized", "elevators": 2})
        return httpx.Response(200, json={"request_id": "R1", "elevator_id": "E2"})

    with _make_remote(httpx.MockTransport(_bad_alloc_handler)) as rem:
        rem.initialize(ariel_config)
        with pytest.raises(ESP32TransportError, match="contract-invalid"):
            rem.allocate(req)

    # Retry policy: GET /health retries (max_retries + 1 = 2), POST /allocate does not (1)
    call_counts: dict[str, int] = {"health": 0, "allocate": 0}

    def _timeout_handler(request: httpx.Request) -> httpx.Response:
        """
        Accept /init and raise httpx.ReadTimeout on /health and /allocate while
        counting attempts to verify retry policy.

        Input:
            request (httpx.Request): Outgoing mock HTTP request.
        Output:
            httpx.Response: Success on /init; raises httpx.ReadTimeout otherwise.
        """
        if request.url.path == "/init":
            return httpx.Response(200, json={"status": "initialized", "elevators": 2})
        if request.url.path == "/health":
            call_counts["health"] += 1
        elif request.url.path == "/allocate":
            call_counts["allocate"] += 1
        raise httpx.ReadTimeout("simulated timeout")

    with _make_remote(httpx.MockTransport(_timeout_handler)) as rem:
        rem.initialize(ariel_config)
        with pytest.raises(ESP32TransportError):
            rem.health_check()
        with pytest.raises(ESP32TransportError):
            rem.allocate(req)
    assert call_counts["health"] == 2
    assert call_counts["allocate"] == 1
