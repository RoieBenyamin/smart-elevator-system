"""FastAPI backend serving the animated Web GUI, Simulation API, and Race mode."""

from __future__ import annotations

import csv
import io
import json
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from src.algorithms import AlgorithmFactory
from src.constants import (
    BYTES_PER_MEGABYTE,
    CSV_DELIMITER,
    CSV_ENCODING,
    CSV_ENCODING_BOM_SAFE,
    CSV_LINE_TERMINATOR,
    HTTP_STATUS_BAD_GATEWAY,
    HTTP_STATUS_BAD_REQUEST,
    HTTP_STATUS_UNPROCESSABLE,
    OUTPUT_CSV_HEADERS,
    REQUESTS_CSV_HEADERS,
    WEB_MAX_UPLOAD_FILE_BYTES,
    WEB_STATIC_DIR,
    WEB_UPLOAD_OVERFLOW_BYTE,
    ZERO_FLOAT,
)
from src.esp32 import ESP32TransportError
from src.generator import RequestGenerator, TrafficProfile
from src.models import OutputRow, Request, SimulationConfig
from src.simulator import SimulationEngine, SimulationResult
from src.validation import ContractValidationError, ContractValidator
from src.web.presets import load_building_presets
from src.web.schemas import (
    ExportCsvPayload,
    GenerateRequestsPayload,
    RacePayload,
    SimulatePayload,
    ValidateConfigPayload,
)


def _requests_to_csv_text(requests: list[Request]) -> str:
    """
    Serialize a list of validated Requests into exact CONTRACT.md requests.csv text.

    Input:
        requests (list[Request]): Validated Request objects.
    Output:
        str: UTF-8 CSV string with exact Section-11 headers and ordering.
    """
    ordered = sorted(requests, key=lambda req: (req.time_s, req.request_id))
    buffer = io.StringIO()
    writer = csv.writer(
        buffer, delimiter=CSV_DELIMITER, lineterminator=CSV_LINE_TERMINATOR
    )
    writer.writerow(REQUESTS_CSV_HEADERS)
    for req in ordered:
        writer.writerow(req.to_csv_row())
    return buffer.getvalue()


def _serialize_simulation_result(
    result: SimulationResult,
    config: SimulationConfig,
) -> dict[str, Any]:
    """
    Convert a SimulationResult into a JSON payload for the 60 FPS Web GUI.

    Input:
        result (SimulationResult): Completed simulation result bundle.
        config (SimulationConfig): Active building configuration.
    Output:
        dict[str, Any]: Structured payload with summary, output_rows, trace_segments, and CSV.
    """
    return {
        "algorithm": result.summary.algorithm_name,
        "summary": result.summary.to_dict(),
        "output_rows": [row.to_dict() for row in result.output_rows],
        "trace_segments": [seg.to_dict() for seg in result.trace_segments],
        "output_csv": result.output_csv_text,
        "building": {
            "name": config.building.name,
            "floors": list(config.building.floors.sorted_floors()),
            "min_floor": config.building.floors.min_floor,
            "max_floor": config.building.floors.max_floor,
            "lobby_floor": (
                config.building.metadata.lobby_floor
                if config.building.metadata is not None
                else None
            ),
            "elevators": [
                {
                    "id": e.id,
                    "floors": list(e.floors.sorted_floors()),
                    "initial_floor": e.initial_floor,
                    "max_persons": e.max_persons,
                    "max_weight_kg": e.max_weight_kg,
                    "max_speed_floors_per_s": e.max_speed_floors_per_s,
                    "acceleration_floors_per_s2": e.acceleration_floors_per_s2,
                    "door_open_s": e.door_open_s,
                    "door_close_s": e.door_close_s,
                }
                for e in config.building.elevators
            ],
        },
    }


async def _read_bounded_upload(file: UploadFile, label: str) -> str:
    """
    Read an uploaded UTF-8 (BOM-safe) file enforcing WEB_MAX_UPLOAD_FILE_BYTES.

    Input:
        file (UploadFile): Uploaded file stream from FastAPI.
        label (str): Human-readable filename label for error messages.
    Output:
        str: Decoded UTF-8 text content.
    """
    raw_bytes = await file.read(
        WEB_MAX_UPLOAD_FILE_BYTES + WEB_UPLOAD_OVERFLOW_BYTE
    )
    if len(raw_bytes) > WEB_MAX_UPLOAD_FILE_BYTES:
        limit_mb = WEB_MAX_UPLOAD_FILE_BYTES // BYTES_PER_MEGABYTE
        raise HTTPException(
            status_code=HTTP_STATUS_BAD_REQUEST,
            detail=f"Uploaded {label} exceeds {limit_mb} MB size limit.",
        )
    try:
        return raw_bytes.decode(CSV_ENCODING_BOM_SAFE)
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=HTTP_STATUS_BAD_REQUEST,
            detail=f"Invalid UTF-8 file '{label}': {exc}",
        ) from exc


class _WebAPIController:
    """
    Stateless FastAPI route controller holding only a reusable ContractValidator.
    Every simulation creates isolated engine and allocator instances per request.

    Input:
        validator (ContractValidator): Shared read-only contract validator.
    Output:
        _WebAPIController: Controller exposing typed FastAPI endpoint handlers.
    """

    def __init__(self, validator: ContractValidator) -> None:
        """
        Store the shared immutable ContractValidator reference.

        Input:
            validator (ContractValidator): Compiled JSON Schema + Section-13 validator.
        Output:
            None.
        """
        self._validator = validator

    def serve_index(self) -> FileResponse:
        """
        Serve the main single-page Web GUI HTML document.

        Input:
            None.
        Output:
            FileResponse: src/web/static/index.html.
        """
        return FileResponse(
            path=str(WEB_STATIC_DIR / "index.html"), media_type="text/html"
        )

    def api_health(self) -> dict[str, Any]:
        """
        Report backend health status and currently registered algorithms.

        Input:
            None.
        Output:
            dict[str, Any]: Health check payload with available algorithms and profiles.
        """
        return {
            "status": "ok",
            "algorithms": list(AlgorithmFactory.list_available()),
            "profiles": [profile.value for profile in TrafficProfile],
        }

    def api_presets(self) -> dict[str, Any]:
        """
        Return all built-in contract-validated building presets.

        Input:
            None.
        Output:
            dict[str, Any]: Dictionary containing 'presets' list.
        """
        return {"presets": load_building_presets()}

    def api_validate_config(
        self, payload: ValidateConfigPayload
    ) -> dict[str, Any]:
        """
        Validate a raw SimulationConfig JSON payload against Schema + Section-13 rules.

        Input:
            payload (ValidateConfigPayload): Raw config dictionary wrapper.
        Output:
            dict[str, Any]: Validation confirmation and parsed building metadata summary.
        """
        try:
            config = self._validator.validate_config_dict(payload.config)
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc
        return {
            "valid": True,
            "building_name": config.building.name,
            "floor_count": len(config.building.floors),
            "elevator_count": len(config.building.elevators),
            "seed": config.seed,
        }

    async def api_upload_config(
        self, file: UploadFile = File(...)
    ) -> dict[str, Any]:
        """
        Accept an uploaded config.json file and strictly validate it against CONTRACT.md.

        Input:
            file (UploadFile): Uploaded JSON configuration file.
        Output:
            dict[str, Any]: Validated config dictionary and summary metadata.
        """
        text = await _read_bounded_upload(file, "config.json")
        try:
            parsed = json.loads(text)
            if not isinstance(parsed, dict):
                raise ContractValidationError("config.json root must be a JSON object.")
            config = self._validator.validate_config_dict(parsed)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_BAD_REQUEST,
                detail=f"Invalid JSON file: {exc}",
            ) from exc
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc
        return {
            "valid": True,
            "filename": file.filename,
            "config": config.to_dict(),
            "building_name": config.building.name,
            "elevator_count": len(config.building.elevators),
        }

    async def api_upload_requests(
        self,
        file: UploadFile = File(...),
        config_json: str = Form(...),
    ) -> dict[str, Any]:
        """
        Accept an uploaded requests.csv file and validate every row against
        CONTRACT.md Section 11 & Section 13 Rule #6 using the active config.

        Input:
            file (UploadFile): Uploaded UTF-8 requests.csv file.
            config_json (str): Active SimulationConfig serialized as JSON form string.
        Output:
            dict[str, Any]: Validated request list and CSV text.
        """
        csv_text = await _read_bounded_upload(file, "requests.csv")
        try:
            config = self._validator.validate_config_dict(json.loads(config_json))
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_BAD_REQUEST,
                detail=f"Invalid config_json payload: {exc}",
            ) from exc
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".csv", encoding=CSV_ENCODING, delete=False
        ) as tmp:
            tmp.write(csv_text)
            tmp_path = Path(tmp.name)
        try:
            requests = self._validator.validate_requests_csv(tmp_path, config)
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc
        finally:
            tmp_path.unlink(missing_ok=True)
        return {
            "valid": True,
            "filename": file.filename,
            "count": len(requests),
            "requests": [req.to_dict() for req in requests],
            "requests_csv": _requests_to_csv_text(requests),
        }

    def api_generate_requests(
        self, payload: GenerateRequestsPayload
    ) -> dict[str, Any]:
        """
        Deterministically generate traffic requests from the supplied config and profile.

        Input:
            payload (GenerateRequestsPayload): Config, profile, count, duration_s, and seed.
        Output:
            dict[str, Any]: Generated Request list and exact requests.csv string.
        """
        try:
            config = self._validator.validate_config_dict(payload.config)
            profile = TrafficProfile(payload.profile)
            generator = RequestGenerator(config=config, seed=payload.seed)
            requests = generator.generate(
                count=payload.count, duration_s=payload.duration_s, profile=profile
            )
        except (ContractValidationError, ValueError) as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc
        return {
            "count": len(requests),
            "seed": generator.seed,
            "profile": profile.value,
            "requests": [req.to_dict() for req in requests],
            "requests_csv": _requests_to_csv_text(requests),
        }

    def _run_validated_sim(
        self,
        config: SimulationConfig,
        requests: list[Request],
        algorithm_name: str,
        esp32_url: str | None = None,
    ) -> SimulationResult:
        """
        Execute one isolated simulation run and translate domain/transport errors
        into exact HTTP status codes (422 for domain/simulation errors, 502 for ESP32).

        Input:
            config (SimulationConfig): Validated building configuration.
            requests (list[Request]): Validated passenger request list.
            algorithm_name (str): Algorithm identifier.
            esp32_url (str | None): Optional ESP32 URL for remote execution.
        Output:
            SimulationResult: Completed simulation bundle.
        """
        try:
            allocator = AlgorithmFactory.create(algorithm_name, esp32_url=esp32_url)
        except ValueError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc
        try:
            return SimulationEngine(
                config=config, allocator=allocator, validator=self._validator
            ).run(requests)
        except ESP32TransportError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_BAD_GATEWAY, detail=str(exc)
            ) from exc
        except (ContractValidationError, ValueError, RuntimeError) as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc
        finally:
            allocator.close()

    def api_simulate(self, payload: SimulatePayload) -> dict[str, Any]:
        """
        Run a complete discrete-event simulation for one algorithm (local or ESP32)
        and return KPIs, output_rows, 60 FPS trace_segments, and output.csv text.

        Input:
            payload (SimulatePayload): Config, requests, algorithm, and optional esp32_url.
        Output:
            dict[str, Any]: Serialized SimulationResult bundle.
        """
        try:
            config = self._validator.validate_config_dict(payload.config)
            requests = [
                self._validator.validate_request(item, config)
                for item in payload.requests
            ]
        except (ContractValidationError, ValueError) as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc
        result = self._run_validated_sim(
            config, requests, payload.algorithm, esp32_url=payload.esp32_url
        )
        return _serialize_simulation_result(result, config)

    def api_race(self, payload: RacePayload) -> dict[str, Any]:
        """
        Execute synchronized Algorithm Race mode comparing multiple algorithms
        on identical inputs with full per-run state isolation.

        Input:
            payload (RacePayload): Config, requests, and list of algorithm names.
        Output:
            dict[str, Any]: Synchronized multi-algorithm results, max_end_time_s, and ranking.
        """
        try:
            config = self._validator.validate_config_dict(payload.config)
            requests = [
                self._validator.validate_request(item, config)
                for item in payload.requests
            ]
            unique_algos = list(dict.fromkeys(payload.algorithms))
            if not unique_algos:
                raise ValueError("Race mode requires at least one algorithm.")
        except (ContractValidationError, ValueError) as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc

        runs: dict[str, dict[str, Any]] = {}
        leaderboard: list[dict[str, Any]] = []
        max_end_time_s: float = ZERO_FLOAT
        for algo_name in unique_algos:
            result = self._run_validated_sim(config, requests, algo_name)
            s = result.summary
            runs[s.algorithm_name] = _serialize_simulation_result(result, config)
            max_end_time_s = max(max_end_time_s, s.simulation_end_time_s)
            leaderboard.append(
                {
                    "algorithm": s.algorithm_name,
                    "avg_total_time_s": s.avg_total_time_s,
                    "avg_waiting_time_s": s.avg_waiting_time_s,
                    "avg_ride_time_s": s.avg_ride_time_s,
                    "median_total_time_s": s.median_total_time_s,
                    "p95_total_time_s": s.p95_total_time_s,
                    "max_total_time_s": s.max_total_time_s,
                    "completed_requests": s.completed_requests,
                    "overflow_requeues": s.overflow_requeues,
                    "simulation_end_time_s": s.simulation_end_time_s,
                }
            )
        leaderboard.sort(key=lambda item: item["avg_total_time_s"])
        return {
            "algorithms": list(runs.keys()),
            "max_end_time_s": max_end_time_s,
            "leaderboard": leaderboard,
            "runs": runs,
        }

    def api_export_csv(self, payload: ExportCsvPayload) -> PlainTextResponse:
        """
        Validate and stream a CONTRACT.md Section-12 output.csv download attachment.

        Input:
            payload (ExportCsvPayload): List of OutputCsvRow dicts to export.
        Output:
            PlainTextResponse: UTF-8 text/csv attachment with exact Section-12 headers.
        """
        try:
            validated_rows: list[OutputRow] = [
                self._validator.validate_output_row(row_dict)
                for row_dict in payload.output_rows
            ]
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE, detail=str(exc)
            ) from exc

        buffer = io.StringIO()
        writer = csv.writer(
            buffer, delimiter=CSV_DELIMITER, lineterminator=CSV_LINE_TERMINATOR
        )
        writer.writerow(OUTPUT_CSV_HEADERS)
        for row in validated_rows:
            writer.writerow(row.to_csv_row())
        return PlainTextResponse(
            content=buffer.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="output.csv"'},
        )


def create_app() -> FastAPI:
    """
    Construct and configure the FastAPI application for the Smart Elevator Web GUI.

    Input:
        None.
    Output:
        FastAPI: Configured ASGI application with static assets and REST API routes.
    """
    app = FastAPI(
        title="Smart Elevator Allocation System",
        description="Interactive 60 FPS Elevator Simulator, Destination Dispatch Optimizer & Algorithm Race UI",
        version="1.0.0",
    )
    if WEB_STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(WEB_STATIC_DIR)), name="static")

    ctrl = _WebAPIController(ContractValidator())
    app.add_api_route("/", ctrl.serve_index, methods=["GET"])
    app.add_api_route("/api/health", ctrl.api_health, methods=["GET"])
    app.add_api_route("/api/presets", ctrl.api_presets, methods=["GET"])
    app.add_api_route("/api/validate-config", ctrl.api_validate_config, methods=["POST"])
    app.add_api_route("/api/upload-config", ctrl.api_upload_config, methods=["POST"])
    app.add_api_route("/api/upload-requests", ctrl.api_upload_requests, methods=["POST"])
    app.add_api_route(
        "/api/generate-requests", ctrl.api_generate_requests, methods=["POST"]
    )
    app.add_api_route("/api/simulate", ctrl.api_simulate, methods=["POST"])
    app.add_api_route("/api/race", ctrl.api_race, methods=["POST"])
    app.add_api_route("/api/export-csv", ctrl.api_export_csv, methods=["POST"])
    return app
