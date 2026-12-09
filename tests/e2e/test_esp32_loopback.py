"""End-to-end PC-to-ESP32 HTTP/JSON loopback tests and C++ firmware integrity checks."""

from pathlib import Path
from typing import Final

import pytest
from fastapi.testclient import TestClient

from src.algorithms import AlgorithmFactory, SmartDestinationDispatchAlgorithm
from src.constants import (
    ALGO_ESP32,
    ALGO_SMART_DD,
    CSV_ENCODING,
    EXAMPLE_CONFIG_PATH,
    FIRMWARE_DIR,
    HTTP_STATUS_OK,
)
from src.esp32 import ESP32RemoteAlgorithm, RunningESP32MockServer
from src.generator import RequestGenerator, TrafficProfile
from src.simulator import SimulationEngine
from src.validation import ContractValidator
from src.web import create_app

MOCK_TEST_PORT: Final[int] = 18081
LOOPBACK_REQUEST_COUNT: Final[int] = 30
LOOPBACK_DURATION_S: Final[float] = 180.0
WEB_REQUEST_COUNT: Final[int] = 15
WEB_DURATION_S: Final[float] = 90.0

EXPECTED_FIRMWARE_FILES: Final[tuple[str, ...]] = (
    "platformio.ini",
    "README.md",
    "include/config.h",
    "include/models.h",
    "include/kinematics.h",
    "include/smart_dd.h",
    "src/smart_dd.cpp",
    "src/main.cpp",
)


@pytest.mark.e2e
def test_esp32_loopback_simulation_matches_in_process_smart_dd_bit_for_bit() -> None:
    """
    Start a live local ESP32MockServer over TCP HTTP, run a complete Ariel Tower
    simulation through ESP32RemoteAlgorithm, and verify bit-identical output.csv
    and SimulationSummary compared to in-process SmartDestinationDispatchAlgorithm.

    Input:
        None.
    Output:
        None: Raises AssertionError if remote HTTP simulation diverges from local Smart DD.
    """
    validator = ContractValidator()
    config = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    requests = RequestGenerator(config).generate(
        count=LOOPBACK_REQUEST_COUNT,
        duration_s=LOOPBACK_DURATION_S,
        profile=TrafficProfile.MORNING_UP_PEAK,
    )

    local_result = SimulationEngine(
        config,
        SmartDestinationDispatchAlgorithm(),
        validator,
    ).run(requests)

    with RunningESP32MockServer(port=MOCK_TEST_PORT) as mock_esp:
        remote_algo = AlgorithmFactory.create(
            ALGO_ESP32,
            esp32_url=mock_esp.base_url,
        )
        assert isinstance(remote_algo, ESP32RemoteAlgorithm)
        try:
            health = remote_algo.health_check()
            assert health["status"] == "ok"
            assert health["algorithm"] == ALGO_SMART_DD

            remote_result = SimulationEngine(
                config,
                remote_algo,
                validator,
            ).run(requests)
        finally:
            remote_algo.close()

    assert remote_result.output_csv_text == local_result.output_csv_text
    assert remote_result.summary.completed_requests == LOOPBACK_REQUEST_COUNT
    assert remote_result.summary.avg_total_time_s == pytest.approx(
        local_result.summary.avg_total_time_s
    )
    assert remote_result.summary.avg_waiting_time_s == pytest.approx(
        local_result.summary.avg_waiting_time_s
    )
    assert remote_result.summary.avg_ride_time_s == pytest.approx(
        local_result.summary.avg_ride_time_s
    )


@pytest.mark.e2e
def test_web_gui_simulate_endpoint_delegates_to_esp32_loopback() -> None:
    """
    Verify Web GUI POST /api/simulate with algorithm='esp32' successfully runs
    an end-to-end simulation against a live ESP32 HTTP endpoint.

    Input:
        None.
    Output:
        None: Raises AssertionError if Web-to-ESP32 delegation fails.
    """
    validator = ContractValidator()
    config = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    requests = RequestGenerator(config).generate(
        count=WEB_REQUEST_COUNT,
        duration_s=WEB_DURATION_S,
        profile=TrafficProfile.MIXED,
    )
    web_client = TestClient(create_app())

    with RunningESP32MockServer(port=MOCK_TEST_PORT + 1) as mock_esp:
        resp = web_client.post(
            "/api/simulate",
            json={
                "config": config.to_dict(),
                "requests": [req.to_dict() for req in requests],
                "algorithm": ALGO_ESP32,
                "esp32_url": mock_esp.base_url,
            },
        )
        assert resp.status_code == HTTP_STATUS_OK, resp.text
        data = resp.json()
        assert data["algorithm"] == ALGO_ESP32
        assert data["summary"]["completed_requests"] == WEB_REQUEST_COUNT


@pytest.mark.unit
def test_esp32_cpp_firmware_files_and_endpoints_present() -> None:
    """
    Verify all C++ PlatformIO ESP32 firmware source files, Smart DD allocator,
    REST endpoints, and flashing guide exist with required contract tokens.

    Input:
        None.
    Output:
        None: Raises AssertionError if any firmware file or endpoint is missing.
    """
    for rel_path in EXPECTED_FIRMWARE_FILES:
        full_path: Path = FIRMWARE_DIR / rel_path
        assert full_path.is_file(), f"Missing firmware file: {full_path}"

    main_cpp = (FIRMWARE_DIR / "src" / "main.cpp").read_text(
        encoding=CSV_ENCODING
    )
    for route in ('"/health"', '"/init"', '"/allocate"', '"/state"'):
        assert route in main_cpp, f"Missing route {route} in firmware/src/main.cpp"
    for cmd in ('"TEST"', '"WIFI"', '"IP"'):
        assert cmd in main_cpp, f"Missing Serial command {cmd} in firmware/src/main.cpp"
    assert "ESP32-S3" in main_cpp

    pio_ini = (FIRMWARE_DIR / "platformio.ini").read_text(encoding=CSV_ENCODING)
    assert "default_envs = esp32s3" in pio_ini
    assert "esp32-s3-devkitc-1" in pio_ini
    assert "board_upload.flash_size = 4MB" in pio_ini
    assert "board_build.flash_mode = dio" in pio_ini
    assert "monitor_rts = 0" in pio_ini
    assert "monitor_dtr = 0" in pio_ini
    assert "monitor_echo = yes" in pio_ini
    assert "monitor_filters = send_on_enter" in pio_ini
    assert "esp32c6" not in pio_ini.lower()

    smart_dd_cpp = (FIRMWARE_DIR / "src" / "smart_dd.cpp").read_text(
        encoding=CSV_ENCODING
    )
    assert "SmartDestinationDispatchAllocator" in smart_dd_cpp
    assert "simulateRollout" in smart_dd_cpp
    assert "travelTime" in smart_dd_cpp
