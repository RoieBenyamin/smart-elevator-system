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
    CSV_DELIMITER,
    CSV_ENCODING,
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
    writer = csv.writer(buffer, delimiter=CSV_DELIMITER, lineterminator="\n")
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
    validator = ContractValidator()

    if WEB_STATIC_DIR.is_dir():
        app.mount(
            "/static",
            StaticFiles(directory=str(WEB_STATIC_DIR)),
            name="static",
        )

    @app.get("/")
    def serve_index() -> FileResponse:
        """
        Serve the main single-page Web GUI HTML document.

        Input:
            None.
        Output:
            FileResponse: src/web/static/index.html.
        """
        index_path = WEB_STATIC_DIR / "index.html"
        return FileResponse(path=str(index_path), media_type="text/html")

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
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

    @app.get("/api/presets")
    def api_presets() -> dict[str, Any]:
        """
        Return all built-in contract-validated building presets.

        Input:
            None.
        Output:
            dict[str, Any]: Dictionary containing 'presets' list.
        """
        return {"presets": load_building_presets()}

    @app.post("/api/validate-config")
    def api_validate_config(payload: ValidateConfigPayload) -> dict[str, Any]:
        """
        Validate a raw SimulationConfig JSON payload against Schema + Section-13 rules.

        Input:
            payload (ValidateConfigPayload): Raw config dictionary wrapper.
        Output:
            dict[str, Any]: Validation confirmation and parsed building metadata summary.
        """
        try:
            config = validator.validate_config_dict(payload.config)
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE,
                detail=str(exc),
            ) from exc

        return {
            "valid": True,
            "building_name": config.building.name,
            "floor_count": len(config.building.floors),
            "elevator_count": len(config.building.elevators),
            "seed": config.seed,
        }

    @app.post("/api/upload-config")
    async def api_upload_config(
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        """
        Accept an uploaded config.json file and strictly validate it against CONTRACT.md.

        Input:
            file (UploadFile): Uploaded JSON configuration file.
        Output:
            dict[str, Any]: Validated config dictionary and summary metadata.
        """
        raw_bytes = await file.read(
            WEB_MAX_UPLOAD_FILE_BYTES + WEB_UPLOAD_OVERFLOW_BYTE
        )
        if len(raw_bytes) > WEB_MAX_UPLOAD_FILE_BYTES:
            raise HTTPException(
                status_code=HTTP_STATUS_BAD_REQUEST,
                detail="Uploaded config.json exceeds 5 MB size limit.",
            )
        try:
            parsed = json.loads(raw_bytes.decode(CSV_ENCODING))
            config = validator.validate_config_dict(parsed)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_BAD_REQUEST,
                detail=f"Invalid JSON file: {exc}",
            ) from exc
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE,
                detail=str(exc),
            ) from exc

        return {
            "valid": True,
            "filename": file.filename,
            "config": config.to_dict(),
            "building_name": config.building.name,
            "elevator_count": len(config.building.elevators),
        }

    @app.post("/api/upload-requests")
    async def api_upload_requests(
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
        raw_bytes = await file.read(
            WEB_MAX_UPLOAD_FILE_BYTES + WEB_UPLOAD_OVERFLOW_BYTE
        )
        if len(raw_bytes) > WEB_MAX_UPLOAD_FILE_BYTES:
            raise HTTPException(
                status_code=HTTP_STATUS_BAD_REQUEST,
                detail="Uploaded requests.csv exceeds 5 MB size limit.",
            )
        try:
            config = validator.validate_config_dict(json.loads(config_json))
            csv_text = raw_bytes.decode(CSV_ENCODING)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_BAD_REQUEST,
                detail=f"Invalid upload payload: {exc}",
            ) from exc
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE,
                detail=str(exc),
            ) from exc

        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".csv",
            encoding=CSV_ENCODING,
            delete=False,
        ) as tmp:
            tmp.write(csv_text)
            tmp_path = Path(tmp.name)

        try:
            requests = validator.validate_requests_csv(tmp_path, config)
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE,
                detail=str(exc),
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

    @app.post("/api/generate-requests")
    def api_generate_requests(
        payload: GenerateRequestsPayload,
    ) -> dict[str, Any]:
        """
        Deterministically generate traffic requests from the supplied config and profile.

        Input:
            payload (GenerateRequestsPayload): Config, profile, count, duration_s, and seed.
        Output:
            dict[str, Any]: Generated Request list and exact requests.csv string.
        """
        try:
            config = validator.validate_config_dict(payload.config)
            profile = TrafficProfile(payload.profile)
            generator = RequestGenerator(config=config, seed=payload.seed)
            requests = generator.generate(
                count=payload.count,
                duration_s=payload.duration_s,
                profile=profile,
            )
        except (ContractValidationError, ValueError) as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE,
                detail=str(exc),
            ) from exc

        return {
            "count": len(requests),
            "seed": generator.seed,
            "profile": profile.value,
            "requests": [req.to_dict() for req in requests],
            "requests_csv": _requests_to_csv_text(requests),
        }

    @app.post("/api/simulate")
    def api_simulate(payload: SimulatePayload) -> dict[str, Any]:
        """
        Run a complete discrete-event simulation for one algorithm (local or ESP32)
        and return KPIs, output_rows, 60 FPS trace_segments, and output.csv text.

        Input:
            payload (SimulatePayload): Config, requests, algorithm, and optional esp32_url.
        Output:
            dict[str, Any]: Serialized SimulationResult bundle.
        """
        try:
            config = validator.validate_config_dict(payload.config)
            requests = [
                validator.validate_request(item, config)
                for item in payload.requests
            ]
            allocator = AlgorithmFactory.create(
                payload.algorithm,
                esp32_url=payload.esp32_url,
            )
        except (ContractValidationError, ValueError) as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE,
                detail=str(exc),
            ) from exc

        try:
            engine = SimulationEngine(
                config=config,
                allocator=allocator,
                validator=validator,
            )
            result = engine.run(requests)
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE,
                detail=str(exc),
            ) from exc
        except RuntimeError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_BAD_GATEWAY,
                detail=str(exc),
            ) from exc
        finally:
            close_fn = getattr(allocator, "close", None)
            if callable(close_fn):
                close_fn()

        return _serialize_simulation_result(result, config)

    @app.post("/api/race")
    def api_race(payload: RacePayload) -> dict[str, Any]:
        """
        Execute synchronized Algorithm Race mode comparing multiple algorithms
        (e.g., FCFS vs SCAN vs Smart Destination Dispatch) on identical inputs.

        Input:
            payload (RacePayload): Config, requests, and list of algorithm names.
        Output:
            dict[str, Any]: Synchronized multi-algorithm results, max_end_time_s, and ranking.
        """
        try:
            config = validator.validate_config_dict(payload.config)
            requests = [
                validator.validate_request(item, config)
                for item in payload.requests
            ]
            unique_algos = list(dict.fromkeys(payload.algorithms))
            if not unique_algos:
                raise ValueError("Race mode requires at least one algorithm.")
            allocators = [
                AlgorithmFactory.create(name) for name in unique_algos
            ]
        except (ContractValidationError, ValueError) as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE,
                detail=str(exc),
            ) from exc

        runs: dict[str, dict[str, Any]] = {}
        max_end_time_s: float = ZERO_FLOAT
        leaderboard: list[dict[str, Any]] = []

        for allocator in allocators:
            try:
                engine = SimulationEngine(
                    config=config,
                    allocator=allocator,
                    validator=validator,
                )
                result = engine.run(requests)
            except ContractValidationError as exc:
                raise HTTPException(
                    status_code=HTTP_STATUS_UNPROCESSABLE,
                    detail=str(exc),
                ) from exc
            except RuntimeError as exc:
                raise HTTPException(
                    status_code=HTTP_STATUS_BAD_GATEWAY,
                    detail=str(exc),
                ) from exc
            finally:
                close_fn = getattr(allocator, "close", None)
                if callable(close_fn):
                    close_fn()
            serialized = _serialize_simulation_result(result, config)
            runs[allocator.name] = serialized
            max_end_time_s = max(
                max_end_time_s, result.summary.simulation_end_time_s
            )
            leaderboard.append(
                {
                    "algorithm": allocator.name,
                    "avg_total_time_s": result.summary.avg_total_time_s,
                    "avg_waiting_time_s": result.summary.avg_waiting_time_s,
                    "avg_ride_time_s": result.summary.avg_ride_time_s,
                    "p95_total_time_s": result.summary.p95_total_time_s,
                    "completed_requests": result.summary.completed_requests,
                    "overflow_requeues": result.summary.overflow_requeues,
                    "simulation_end_time_s": result.summary.simulation_end_time_s,
                }
            )

        leaderboard.sort(key=lambda item: item["avg_total_time_s"])
        return {
            "algorithms": [alloc.name for alloc in allocators],
            "max_end_time_s": max_end_time_s,
            "leaderboard": leaderboard,
            "runs": runs,
        }

    @app.post("/api/export-csv")
    def api_export_csv(payload: ExportCsvPayload) -> PlainTextResponse:
        """
        Validate and stream a CONTRACT.md Section-12 output.csv download attachment.

        Input:
            payload (ExportCsvPayload): List of OutputCsvRow dicts to export.
        Output:
            PlainTextResponse: UTF-8 text/csv attachment with exact Section-12 headers.
        """
        try:
            validated_rows: list[OutputRow] = [
                validator.validate_output_row(row_dict)
                for row_dict in payload.output_rows
            ]
        except ContractValidationError as exc:
            raise HTTPException(
                status_code=HTTP_STATUS_UNPROCESSABLE,
                detail=str(exc),
            ) from exc

        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=CSV_DELIMITER, lineterminator="\n")
        writer.writerow(OUTPUT_CSV_HEADERS)
        for row in validated_rows:
            writer.writerow(row.to_csv_row())

        return PlainTextResponse(
            content=buffer.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="output.csv"'
            },
        )

    return app
