"""End-to-end FastAPI Web GUI API, file upload, Algorithm Race, and CSV export tests."""

import copy
import json
from pathlib import Path
from typing import Any, Final

import pytest
from fastapi.testclient import TestClient

from src.constants import (
    ALGO_ESP32,
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
    CSV_ENCODING,
    HTTP_STATUS_BAD_GATEWAY,
    HTTP_STATUS_BAD_REQUEST,
    HTTP_STATUS_OK,
    HTTP_STATUS_UNPROCESSABLE,
    PROFILE_MORNING_UP_PEAK,
    WEB_MAX_UPLOAD_FILE_BYTES,
    WEB_UPLOAD_OVERFLOW_BYTE,
)
from src.esp32 import RunningESP32MockServer
from src.validation import ContractValidator
from src.web import create_app

GEN_COUNT: Final[int] = 25
GEN_DURATION_S: Final[float] = 150.0
GEN_SEED: Final[int] = 42
PRESET_MIN_COUNT: Final[int] = 3
RACE_ALGO_COUNT: Final[int] = 3
EVENTS_PER_REQUEST: Final[int] = 3
FIRST_INDEX: Final[int] = 0


@pytest.fixture(scope="module")
def client() -> TestClient:
    """
    Create a reusable FastAPI TestClient bound to create_app().

    Input:
        None.
    Output:
        TestClient: Configured synchronous HTTP test client.
    """
    return TestClient(create_app())


@pytest.mark.e2e
def test_index_and_static_assets_served_cleanly(client: TestClient) -> None:
    """
    Verify GET /, /api/health, CSS, and all modular JS files return HTTP 200.

    Input:
        client (TestClient): FastAPI test client fixture.
    Output:
        None: Raises AssertionError if any asset fails to serve.
    """
    index_resp = client.get("/")
    assert index_resp.status_code == HTTP_STATUS_OK
    assert "Smart Elevator Allocation System" in index_resp.text
    assert "Algorithm Race" in index_resp.text

    for asset in (
        "/static/styles.css",
        "/static/js/playback.js",
        "/static/js/renderer.js",
        "/static/js/app.js",
    ):
        asset_resp = client.get(asset)
        assert asset_resp.status_code == HTTP_STATUS_OK
        assert len(asset_resp.text) > FIRST_INDEX

    health_resp = client.get("/api/health")
    assert health_resp.status_code == HTTP_STATUS_OK
    health = health_resp.json()
    assert health["status"] == "ok"
    assert ALGO_SMART_DD in health["algorithms"]


@pytest.mark.e2e
def test_presets_and_config_validation_endpoints(client: TestClient) -> None:
    """
    Verify GET /api/presets returns strictly valid CONTRACT.md presets and
    POST /api/validate-config rejects extra keys or Section-13 violations with 422.

    Input:
        client (TestClient): FastAPI test client fixture.
    Output:
        None: Raises AssertionError on validation mismatch.
    """
    validator = ContractValidator()
    presets_resp = client.get("/api/presets")
    assert presets_resp.status_code == HTTP_STATUS_OK
    presets = presets_resp.json()["presets"]
    assert len(presets) >= PRESET_MIN_COUNT

    for preset in presets:
        validator.validate_config_dict(preset["config"])
        val_resp = client.post(
            "/api/validate-config",
            json={"config": preset["config"]},
        )
        assert val_resp.status_code == HTTP_STATUS_OK
        assert val_resp.json()["valid"] is True

    bad_cfg = copy.deepcopy(presets[FIRST_INDEX]["config"])
    bad_cfg["extra_forbidden_key"] = True
    bad_resp = client.post("/api/validate-config", json={"config": bad_cfg})
    assert bad_resp.status_code == HTTP_STATUS_UNPROCESSABLE


@pytest.mark.e2e
def test_generate_simulate_race_and_export_csv_full_user_workflow(
    client: TestClient,
    tmp_path: Path,
) -> None:
    """
    Verify the complete Web GUI user flow: select preset -> generate traffic ->
    run single simulation -> run 3-way Algorithm Race -> download & contract-validate output.csv.

    Input:
        client (TestClient): FastAPI test client fixture.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if any step fails or produces invalid contract data.
    """
    validator = ContractValidator()
    presets = client.get("/api/presets").json()["presets"]
    office_cfg: dict[str, Any] = presets[FIRST_INDEX]["config"]
    parsed_cfg = validator.validate_config_dict(office_cfg)

    # 1. Generate deterministic requests
    gen_resp = client.post(
        "/api/generate-requests",
        json={
            "config": office_cfg,
            "profile": PROFILE_MORNING_UP_PEAK,
            "count": GEN_COUNT,
            "duration_s": GEN_DURATION_S,
            "seed": GEN_SEED,
        },
    )
    assert gen_resp.status_code == HTTP_STATUS_OK
    gen_data = gen_resp.json()
    assert gen_data["count"] == GEN_COUNT
    requests_list = gen_data["requests"]

    # 2. Run single simulation (smart_dd)
    sim_resp = client.post(
        "/api/simulate",
        json={
            "config": office_cfg,
            "requests": requests_list,
            "algorithm": ALGO_SMART_DD,
        },
    )
    assert sim_resp.status_code == HTTP_STATUS_OK
    sim_data = sim_resp.json()
    assert sim_data["algorithm"] == ALGO_SMART_DD
    assert sim_data["summary"]["completed_requests"] == GEN_COUNT
    assert len(sim_data["trace_segments"]) > FIRST_INDEX
    assert len(sim_data["output_rows"]) >= GEN_COUNT * EVENTS_PER_REQUEST

    # 3. Export output.csv and validate strictly against CONTRACT.md Section 12
    csv_resp = client.post(
        "/api/export-csv",
        json={"output_rows": sim_data["output_rows"]},
    )
    assert csv_resp.status_code == HTTP_STATUS_OK
    assert "text/csv" in csv_resp.headers["content-type"]
    out_csv_path = tmp_path / "downloaded_output.csv"
    out_csv_path.write_text(csv_resp.text, encoding=CSV_ENCODING)
    validated_out = validator.validate_output_csv(out_csv_path, parsed_cfg)
    assert len(validated_out) == len(sim_data["output_rows"])

    # 4. Run 3-way synchronized Algorithm Race (FCFS vs SCAN vs Smart DD)
    race_resp = client.post(
        "/api/race",
        json={
            "config": office_cfg,
            "requests": requests_list,
            "algorithms": [ALGO_FCFS, ALGO_SCAN, ALGO_SMART_DD],
        },
    )
    assert race_resp.status_code == HTTP_STATUS_OK
    race_data = race_resp.json()
    assert len(race_data["algorithms"]) == RACE_ALGO_COUNT
    assert len(race_data["leaderboard"]) == RACE_ALGO_COUNT
    assert race_data["max_end_time_s"] > FIRST_INDEX
    assert (
        race_data["runs"][ALGO_SMART_DD]["summary"]["avg_total_time_s"]
        < race_data["runs"][ALGO_FCFS]["summary"]["avg_total_time_s"]
    )


@pytest.mark.e2e
def test_file_upload_config_and_requests_endpoints(
    client: TestClient,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify multipart file upload endpoints for config.json and requests.csv
    accept valid contract files and reject malformed uploads cleanly.

    Input:
        client (TestClient): FastAPI test client fixture.
        example_config_dict (dict[str, Any]): Canonical Ariel Tower config fixture.
    Output:
        None: Raises AssertionError if upload handling fails.
    """
    cfg_bytes = json.dumps(example_config_dict).encode(CSV_ENCODING)
    up_cfg = client.post(
        "/api/upload-config",
        files={"file": ("example.config.json", cfg_bytes, "application/json")},
    )
    assert up_cfg.status_code == HTTP_STATUS_OK
    assert up_cfg.json()["building_name"] == "Ariel Tower"

    req_csv_bytes = (
        "request_id,time_s,src,dst\nR1,1.00,0,12\nR2,5.50,10,0\n"
    ).encode(CSV_ENCODING)
    up_reqs = client.post(
        "/api/upload-requests",
        files={"file": ("requests.csv", req_csv_bytes, "text/csv")},
        data={"config_json": json.dumps(example_config_dict)},
    )
    assert up_reqs.status_code == HTTP_STATUS_OK
    assert up_reqs.json()["count"] == 2

    # Unsorted CSV must return HTTP 422
    bad_csv_bytes = (
        "request_id,time_s,src,dst\nR2,5.50,10,0\nR1,1.00,0,12\n"
    ).encode(CSV_ENCODING)
    bad_reqs = client.post(
        "/api/upload-requests",
        files={"file": ("bad.csv", bad_csv_bytes, "text/csv")},
        data={"config_json": json.dumps(example_config_dict)},
    )
    assert bad_reqs.status_code == HTTP_STATUS_UNPROCESSABLE


@pytest.mark.e2e
def test_web_api_error_paths_upload_limits_and_state_isolation(
    client: TestClient,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify Web API upload size/JSON sanitization, HTTP 422 vs 502 error distinction
    (local simulation failure vs unreachable ESP32), and zero state leakage across
    back-to-back simulations and races.

    Input:
        client (TestClient): FastAPI test client fixture.
        example_config_dict (dict[str, Any]): Canonical Ariel Tower config fixture.
    Output:
        None: Raises AssertionError if error handling or isolation fails.
    """
    oversized = b"a" * (WEB_MAX_UPLOAD_FILE_BYTES + WEB_UPLOAD_OVERFLOW_BYTE)
    assert (
        client.post(
            "/api/upload-config",
            files={"file": ("huge.json", oversized, "application/json")},
        ).status_code
        == HTTP_STATUS_BAD_REQUEST
    )
    assert (
        client.post(
            "/api/upload-config",
            files={"file": ("../../etc/passwd", b"{broken", "application/json")},
        ).status_code
        == HTTP_STATUS_BAD_REQUEST
    )
    assert (
        client.post(
            "/api/upload-requests",
            files={"file": ("huge.csv", oversized, "text/csv")},
            data={"config_json": json.dumps(example_config_dict)},
        ).status_code
        == HTTP_STATUS_BAD_REQUEST
    )

    sample_req = [{"request_id": "R1", "time_s": 0.0, "src": 0, "dst": 7}]
    assert (
        client.post(
            "/api/simulate",
            json={
                "config": example_config_dict,
                "requests": sample_req,
                "algorithm": "nonexistent",
            },
        ).status_code
        == HTTP_STATUS_UNPROCESSABLE
    )
    assert (
        client.post(
            "/api/race",
            json={
                "config": example_config_dict,
                "requests": sample_req,
                "algorithms": [],
            },
        ).status_code
        == HTTP_STATUS_UNPROCESSABLE
    )

    # Local impossible-weight RuntimeError must return HTTP 422 (NOT 502)
    impossible_cfg = copy.deepcopy(example_config_dict)
    for elev in impossible_cfg["building"]["elevators"]:
        elev["max_weight_kg"] = 50.0
    assert (
        client.post(
            "/api/simulate",
            json={
                "config": impossible_cfg,
                "requests": sample_req,
                "algorithm": ALGO_SMART_DD,
            },
        ).status_code
        == HTTP_STATUS_UNPROCESSABLE
    )

    # Unreachable ESP32 must return HTTP 502 Bad Gateway
    assert (
        client.post(
            "/api/simulate",
            json={
                "config": example_config_dict,
                "requests": sample_req,
                "algorithm": ALGO_ESP32,
                "esp32_url": "http://127.0.0.1:19998",
            },
        ).status_code
        == HTTP_STATUS_BAD_GATEWAY
    )

    # Back-to-back sequential & race runs must be 100% state-isolated
    r1 = client.post(
        "/api/simulate",
        json={
            "config": example_config_dict,
            "requests": sample_req,
            "algorithm": ALGO_SMART_DD,
        },
    ).json()
    r2 = client.post(
        "/api/simulate",
        json={
            "config": example_config_dict,
            "requests": sample_req,
            "algorithm": ALGO_SMART_DD,
        },
    ).json()
    assert r1["output_csv"] == r2["output_csv"]
    assert "median_total_time_s" in r1["summary"]
    assert "max_total_time_s" in r1["summary"]


@pytest.mark.e2e
def test_live_websocket_simulate_pause_inject_and_csv_export(
    client: TestClient,
    example_config_dict: dict[str, Any],
    tmp_path: Path,
) -> None:
    """
    Verify /ws/simulate streams live real-time frames, honors pause/resume/set_speed,
    injects a live passenger call mid-run, finishes cleanly, and exports a strictly
    valid CONTRACT.md Section-12 output.csv containing both scheduled and injected calls.

    Input:
        client (TestClient): FastAPI test client fixture.
        example_config_dict (dict[str, Any]): Valid Ariel Tower configuration dict.
        tmp_path (Path): Pytest temporary directory fixture.
    Output:
        None: Raises AssertionError if live WebSocket control or CSV validation fails.
    """
    validator = ContractValidator()
    parsed_cfg = validator.validate_config_dict(example_config_dict)
    requests = [
        {"request_id": "R1", "time_s": 0.2, "src": 0, "dst": 5},
        {"request_id": "R2", "time_s": 0.5, "src": 0, "dst": 12},
    ]

    with client.websocket_connect("/ws/simulate") as ws:
        ws.send_json(
            {
                "type": "start",
                "config": example_config_dict,
                "requests": requests,
                "algorithm": ALGO_SMART_DD,
                "speed": 20.0,
            }
        )
        started = ws.receive_json()
        assert started["type"] == "started"
        assert started["algorithm"] == ALGO_SMART_DD

        first_frame = ws.receive_json()
        assert first_frame["type"] == "frame"

        # Pause, inject a live call, verify immediate allocation, then resume
        ws.send_json({"type": "pause"})
        paused_msg = ws.receive_json()
        while paused_msg["type"] == "frame" and not paused_msg["paused"]:
            paused_msg = ws.receive_json()
        assert paused_msg["paused"] is True

        ws.send_json({"type": "inject_request", "src": 0, "dst": 15})
        injected_msg = ws.receive_json()
        while injected_msg["type"] == "frame":
            injected_msg = ws.receive_json()
        assert injected_msg["type"] == "injected"
        injected_id = injected_msg["request"]["request_id"]

        ws.send_json({"type": "resume"})
        completed_msg = None
        for _ in range(400):
            msg = ws.receive_json()
            if msg["type"] == "completed":
                completed_msg = msg
                break
        assert completed_msg is not None
        assert completed_msg["stopped"] is False
        result = completed_msg["result"]
        assert result["summary"]["completed_requests"] == 3
        row_ids = {r["request_id"] for r in result["output_rows"]}
        assert injected_id in row_ids

    csv_resp = client.post("/api/export-csv", json={"output_rows": result["output_rows"]})
    assert csv_resp.status_code == HTTP_STATUS_OK
    out_path = tmp_path / "ws_live_output.csv"
    out_path.write_text(csv_resp.text, encoding=CSV_ENCODING)
    validated = validator.validate_output_csv(out_path, parsed_cfg)
    assert len(validated) == len(result["output_rows"])


@pytest.mark.e2e
def test_live_websocket_race_and_esp32_mock_loopback(
    client: TestClient,
    example_config_dict: dict[str, Any],
) -> None:
    """
    Verify /ws/race steps FCFS, SCAN, and Smart DD live in lockstep until completion,
    and verify /ws/simulate delegates live allocations + mid-run injection over HTTP
    to a live RunningESP32MockServer with RTT telemetry.

    Input:
        client (TestClient): FastAPI test client fixture.
        example_config_dict (dict[str, Any]): Valid Ariel Tower configuration dict.
    Output:
        None: Raises AssertionError if live race or live ESP32 WebSocket fails.
    """
    requests = [
        {"request_id": "R1", "time_s": 0.1, "src": 0, "dst": 4},
        {"request_id": "R2", "time_s": 0.4, "src": 0, "dst": 11},
    ]

    # 1. Live 3-Way Algorithm Race over /ws/race
    with client.websocket_connect("/ws/race") as ws:
        ws.send_json(
            {
                "type": "start",
                "config": example_config_dict,
                "requests": requests,
                "algorithms": [ALGO_FCFS, ALGO_SCAN, ALGO_SMART_DD],
                "speed": 20.0,
            }
        )
        assert ws.receive_json()["type"] == "started"
        saw_race_frame = False
        race_done = None
        for _ in range(400):
            msg = ws.receive_json()
            if msg["type"] == "race_frame":
                saw_race_frame = True
            elif msg["type"] == "race_completed":
                race_done = msg
                break
        assert saw_race_frame
        assert race_done is not None
        assert len(race_done["leaderboard"]) == RACE_ALGO_COUNT

    # 2. Live ESP32 Mock Loopback over /ws/simulate with RTT reporting
    with RunningESP32MockServer(port=18083) as mock_esp:
        with client.websocket_connect("/ws/simulate") as ws:
            ws.send_json(
                {
                    "type": "start",
                    "config": example_config_dict,
                    "requests": requests,
                    "algorithm": ALGO_ESP32,
                    "esp32_url": mock_esp.base_url,
                    "speed": 20.0,
                }
            )
            assert ws.receive_json()["type"] == "started"
            saw_rtt = False
            done_msg = None
            for _ in range(400):
                msg = ws.receive_json()
                if msg["type"] == "frame" and isinstance(msg.get("esp32_rtt_ms"), (int, float)):
                    saw_rtt = True
                elif msg["type"] == "completed":
                    done_msg = msg
                    break
            assert saw_rtt
            assert done_msg is not None
            assert done_msg["result"]["summary"]["completed_requests"] == 2
