"""Real-time WebSocket session controllers for live Single and 3-Way Race modes."""

from __future__ import annotations

import asyncio
import math
import time
from typing import Any, Optional

from fastapi import WebSocket, WebSocketDisconnect

from src.algorithms import AlgorithmFactory
from src.constants import (
    ALGO_SMART_DD,
    LIVE_DEFAULT_SPEED,
    LIVE_MAX_SPEED,
    LIVE_MAX_WALL_DT_S,
    LIVE_MIN_SPEED,
    LIVE_TICK_INTERVAL_S,
    LIVE_WS_IDLE_POLL_S,
    RACE_DEFAULT_ALGORITHMS,
    WEB_MAX_REQUESTS_PER_CALL,
    ZERO_FLOAT,
    ZERO_INT,
)
from src.esp32 import ESP32TransportError
from src.models import OutputRow, Request, SimulationConfig, is_strict_int
from src.simulator import ElevatorAllocatorProtocol, SimulationEngine, SimulationResult
from src.validation import ContractValidationError, ContractValidator


def serialize_building_metadata(config: SimulationConfig) -> dict[str, Any]:
    """
    Serialize static building geometry and elevator specifications for Web GUI rendering.

    Input:
        config (SimulationConfig): Validated building configuration.
    Output:
        dict[str, Any]: Building descriptor dictionary for Canvas rendering.
    """
    meta = config.building.metadata
    return {
        "name": config.building.name,
        "floors": list(config.building.floors.sorted_floors()),
        "min_floor": config.building.floors.min_floor,
        "max_floor": config.building.floors.max_floor,
        "lobby_floor": meta.lobby_floor if meta is not None else None,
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
    }


def serialize_simulation_result(
    result: SimulationResult,
    config: SimulationConfig,
) -> dict[str, Any]:
    """
    Convert a finalized SimulationResult into a JSON payload for REST and WebSocket clients.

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
        "building": serialize_building_metadata(config),
    }


def _clamp_speed(raw_speed: Any) -> float:
    """
    Parse and clamp a client-supplied simulation speed multiplier to safe bounds.

    Input:
        raw_speed (Any): Raw JSON speed field from client control message.
    Output:
        float: Finite speed multiplier within [LIVE_MIN_SPEED, LIVE_MAX_SPEED].
    """
    if isinstance(raw_speed, bool) or not isinstance(raw_speed, (int, float)):
        return LIVE_DEFAULT_SPEED
    val = float(raw_speed)
    if not math.isfinite(val):
        return LIVE_DEFAULT_SPEED
    return max(LIVE_MIN_SPEED, min(LIVE_MAX_SPEED, val))


def _validate_start_inputs(
    validator: ContractValidator,
    msg: dict[str, Any],
) -> tuple[SimulationConfig, list[Request]]:
    """
    Validate SimulationConfig and bounded Request list from a WebSocket start message.

    Input:
        validator (ContractValidator): Shared schema and Section-13 contract validator.
        msg (dict[str, Any]): Client 'start' JSON message.
    Output:
        tuple[SimulationConfig, list[Request]]: Validated config and Request list.
    """
    raw_cfg = msg.get("config")
    raw_reqs = msg.get("requests", [])
    if not isinstance(raw_cfg, dict):
        raise ContractValidationError("Missing or invalid 'config' object in start payload.")
    if not isinstance(raw_reqs, list) or len(raw_reqs) > WEB_MAX_REQUESTS_PER_CALL:
        raise ContractValidationError(
            f"'requests' must be a list of at most {WEB_MAX_REQUESTS_PER_CALL} items."
        )
    config = validator.validate_config_dict(raw_cfg)
    requests = [validator.validate_request(item, config) for item in raw_reqs]
    return config, requests


def _build_race_leaderboard_entry(
    algo_name: str,
    kpis: dict[str, Any],
) -> dict[str, Any]:
    """
    Format one algorithm's live or final KPI dictionary into a Race leaderboard row.

    Input:
        algo_name (str): Algorithm identifier.
        kpis (dict[str, Any]): Serialized SimulationSummary dictionary.
    Output:
        dict[str, Any]: Ranked leaderboard row payload.
    """
    return {
        "algorithm": algo_name,
        "avg_total_time_s": kpis["avg_total_time_s"],
        "avg_waiting_time_s": kpis["avg_waiting_time_s"],
        "avg_ride_time_s": kpis["avg_ride_time_s"],
        "median_total_time_s": kpis["median_total_time_s"],
        "p95_total_time_s": kpis["p95_total_time_s"],
        "max_total_time_s": kpis["max_total_time_s"],
        "completed_requests": kpis["completed_requests"],
        "total_requests": kpis["total_requests"],
        "overflow_requeues": kpis["overflow_requeues"],
        "simulation_end_time_s": kpis["simulation_end_time_s"],
    }


async def _ws_reader_loop(
    websocket: WebSocket,
    cmd_queue: asyncio.Queue[Optional[dict[str, Any]]],
) -> None:
    """
    Read incoming JSON control messages from a WebSocket into an asyncio.Queue.

    Input:
        websocket (WebSocket): Accepted FastAPI WebSocket connection.
        cmd_queue (asyncio.Queue[Optional[dict[str, Any]]]): Target command queue
            (receives None sentinel on disconnect).
    Output:
        None.
    """
    try:
        while True:
            raw = await websocket.receive_json()
            if isinstance(raw, dict):
                await cmd_queue.put(raw)
    except (WebSocketDisconnect, RuntimeError):
        await cmd_queue.put(None)
    except ValueError:
        await cmd_queue.put({"type": "_invalid_json"})


class LiveSingleSession:
    """
    Manages one live real-time WebSocket simulation session (/ws/simulate)
    with pause/resume/stop, speed adjustment, and mid-run call injection.

    Input:
        websocket (WebSocket): Accepted WebSocket client connection.
        validator (ContractValidator): Shared contract validator instance.
    Output:
        LiveSingleSession: Stateful per-connection live session controller.
    """

    def __init__(self, websocket: WebSocket, validator: ContractValidator) -> None:
        """
        Initialize an idle LiveSingleSession bound to websocket.

        Input:
            websocket (WebSocket): Active client WebSocket.
            validator (ContractValidator): Shared ContractValidator.
        Output:
            None.
        """
        self._ws = websocket
        self._validator = validator
        self._config: Optional[SimulationConfig] = None
        self._allocator: Optional[ElevatorAllocatorProtocol] = None
        self._engine: Optional[SimulationEngine] = None
        self._speed: float = LIVE_DEFAULT_SPEED
        self._paused: bool = False
        self._running: bool = False
        self._last_wall_s: float = ZERO_FLOAT

    def _close_allocator(self) -> None:
        """
        Safely release the active allocator (e.g., ESP32 httpx connection pool).

        Input:
            None.
        Output:
            None.
        """
        if self._allocator is not None:
            self._allocator.close()
            self._allocator = None
        self._engine = None
        self._running = False

    async def _send_error(self, detail: str, fatal: bool = False) -> None:
        """
        Transmit a structured JSON error message to the WebSocket client.

        Input:
            detail (str): Human-readable diagnostic message.
            fatal (bool): True if the error terminated the active run.
        Output:
            None.
        """
        await self._ws.send_json({"type": "error", "detail": detail, "fatal": fatal})

    async def _send_frame(self, new_rows: list[OutputRow]) -> None:
        """
        Capture and emit one live telemetry frame containing car kinematics,
        passengers, incremental output rows, KPIs, and ESP32 RTT.

        Input:
            new_rows (list[OutputRow]): OutputRows newly emitted since previous frame.
        Output:
            None.
        """
        if self._engine is None:
            return
        snap = self._engine.get_live_snapshot()
        await self._ws.send_json(
            {
                "type": "frame",
                "sim_time_s": snap["sim_time_s"],
                "finished": snap["finished"],
                "cars": snap["cars"],
                "waiting_by_floor": snap["waiting_by_floor"],
                "exiting_by_floor": snap["exiting_by_floor"],
                "new_events": [row.to_dict() for row in new_rows],
                "kpis": snap["kpis"],
                "esp32_rtt_ms": snap["esp32_rtt_ms"],
                "paused": self._paused,
                "speed": self._speed,
            }
        )

    async def _finish_run(self, stopped: bool) -> None:
        """
        Finalize the active live run, send the complete SimulationResult bundle
        for CSV download, and close the allocator cleanly.

        Input:
            stopped (bool): True if stopped early by user; False on natural completion.
        Output:
            None.
        """
        if self._engine is None or self._config is None:
            self._close_allocator()
            return
        result = self._engine.finalize_live()
        payload = serialize_simulation_result(result, self._config)
        self._close_allocator()
        await self._ws.send_json(
            {"type": "completed", "stopped": stopped, "result": payload}
        )

    async def _handle_start(self, msg: dict[str, Any]) -> None:
        """
        Validate inputs, initialize a fresh live engine/allocator, and emit
        the initial 'started' and t=0 'frame' messages.

        Input:
            msg (dict[str, Any]): Client 'start' JSON command.
        Output:
            None.
        """
        self._close_allocator()
        try:
            config, requests = _validate_start_inputs(self._validator, msg)
            algo_name = str(msg.get("algorithm") or ALGO_SMART_DD)
            raw_url = msg.get("esp32_url")
            esp32_url = str(raw_url).strip() if isinstance(raw_url, str) and raw_url.strip() else None
            allocator = AlgorithmFactory.create(algo_name, esp32_url=esp32_url)
        except (ContractValidationError, ValueError) as exc:
            await self._send_error(str(exc), fatal=True)
            return

        engine = SimulationEngine(config=config, allocator=allocator, validator=self._validator)
        try:
            await asyncio.to_thread(engine.initialize_live, requests)
        except (ESP32TransportError, ContractValidationError, ValueError, RuntimeError) as exc:
            allocator.close()
            await self._send_error(str(exc), fatal=True)
            return

        self._config = config
        self._allocator = allocator
        self._engine = engine
        self._speed = _clamp_speed(msg.get("speed", LIVE_DEFAULT_SPEED))
        self._paused = False
        self._running = True
        self._last_wall_s = time.monotonic()

        await self._ws.send_json(
            {
                "type": "started",
                "algorithm": allocator.name,
                "building": serialize_building_metadata(config),
                "speed": self._speed,
            }
        )
        initial_rows = await asyncio.to_thread(engine.step_until, ZERO_FLOAT)
        await self._send_frame(initial_rows)
        if engine.is_finished():
            await self._finish_run(stopped=False)

    async def _handle_inject(self, msg: dict[str, Any]) -> None:
        """
        Validate and inject a live passenger call at current sim_time_s,
        immediately invoking online allocation (including physical ESP32-S3).

        Input:
            msg (dict[str, Any]): Client 'inject_request' command with 'src' and 'dst'.
        Output:
            None.
        """
        if not self._running or self._engine is None:
            await self._send_error("Cannot inject request: no active live simulation.")
            return
        src = msg.get("src")
        dst = msg.get("dst")
        if not is_strict_int(src) or not is_strict_int(dst):
            await self._send_error("Injected call requires integer 'src' and 'dst' floors.")
            return
        try:
            req = await asyncio.to_thread(self._engine.inject_request, src, dst)
            new_rows = self._engine.drain_new_output_rows()
        except ESP32TransportError as exc:
            await self._send_error(str(exc), fatal=True)
            self._close_allocator()
            return
        except (ContractValidationError, ValueError, RuntimeError) as exc:
            await self._send_error(str(exc), fatal=False)
            return

        await self._ws.send_json({"type": "injected", "request": req.to_dict()})
        await self._send_frame(new_rows)

    async def _handle_command(self, msg: dict[str, Any]) -> None:
        """
        Route one incoming JSON control command to its corresponding handler.

        Input:
            msg (dict[str, Any]): Parsed client control dictionary.
        Output:
            None.
        """
        cmd_type = msg.get("type")
        if cmd_type == "start":
            await self._handle_start(msg)
        elif cmd_type == "pause" and self._running:
            self._paused = True
            await self._send_frame([])
        elif cmd_type == "resume" and self._running:
            self._paused = False
            self._last_wall_s = time.monotonic()
            await self._send_frame([])
        elif cmd_type == "set_speed":
            self._speed = _clamp_speed(msg.get("speed"))
            if self._running:
                await self._send_frame([])
        elif cmd_type == "inject_request":
            await self._handle_inject(msg)
        elif cmd_type == "stop" and self._running:
            await self._finish_run(stopped=True)
        elif cmd_type == "_invalid_json":
            await self._send_error("Malformed JSON WebSocket command.")

    async def _tick_simulation(self) -> None:
        """
        Advance the live simulation clock by elapsed wall time * speed and stream
        a frame (completing automatically once the event queue empties).

        Input:
            None.
        Output:
            None.
        """
        if not self._running or self._paused or self._engine is None:
            return
        now = time.monotonic()
        dt_wall = min(LIVE_MAX_WALL_DT_S, max(ZERO_FLOAT, now - self._last_wall_s))
        self._last_wall_s = now
        target_t = self._engine.current_time_s + dt_wall * self._speed
        try:
            new_rows = await asyncio.to_thread(self._engine.step_until, target_t)
        except (ESP32TransportError, ContractValidationError, ValueError, RuntimeError) as exc:
            await self._send_error(str(exc), fatal=True)
            self._close_allocator()
            return
        await self._send_frame(new_rows)
        if self._engine.is_finished():
            await self._finish_run(stopped=False)

    async def run(self) -> None:
        """
        Execute the WebSocket lifecycle loop until client disconnect.

        Input:
            None.
        Output:
            None.
        """
        cmd_queue: asyncio.Queue[Optional[dict[str, Any]]] = asyncio.Queue()
        reader_task = asyncio.create_task(_ws_reader_loop(self._ws, cmd_queue))
        try:
            while True:
                timeout = LIVE_TICK_INTERVAL_S if (self._running and not self._paused) else LIVE_WS_IDLE_POLL_S
                try:
                    msg = await asyncio.wait_for(cmd_queue.get(), timeout=timeout)
                except asyncio.TimeoutError:
                    await self._tick_simulation()
                    continue
                if msg is None:
                    break
                await self._handle_command(msg)
        except WebSocketDisconnect:
            pass
        finally:
            reader_task.cancel()
            self._close_allocator()


class LiveRaceSession:
    """
    Manages one 3-Way live real-time Algorithm Race WebSocket session (/ws/race),
    stepping FCFS, SCAN, and Smart Destination Dispatch in lockstep on a shared clock.

    Input:
        websocket (WebSocket): Accepted WebSocket client connection.
        validator (ContractValidator): Shared contract validator instance.
    Output:
        LiveRaceSession: Stateful per-connection live race controller.
    """

    def __init__(self, websocket: WebSocket, validator: ContractValidator) -> None:
        """
        Initialize an idle LiveRaceSession bound to websocket.

        Input:
            websocket (WebSocket): Active client WebSocket.
            validator (ContractValidator): Shared ContractValidator.
        Output:
            None.
        """
        self._ws = websocket
        self._validator = validator
        self._config: Optional[SimulationConfig] = None
        self._allocators: dict[str, ElevatorAllocatorProtocol] = {}
        self._engines: dict[str, SimulationEngine] = {}
        self._sim_clock_s: float = ZERO_FLOAT
        self._speed: float = LIVE_DEFAULT_SPEED
        self._paused: bool = False
        self._running: bool = False
        self._last_wall_s: float = ZERO_FLOAT

    def _close_all(self) -> None:
        """
        Close all race allocators and reset active race state.

        Input:
            None.
        Output:
            None.
        """
        for alloc in self._allocators.values():
            alloc.close()
        self._allocators.clear()
        self._engines.clear()
        self._running = False

    async def _send_race_frame(self) -> None:
        """
        Capture lockstep snapshots for all racing algorithms and stream one
        combined 'race_frame' with live-ranked leaderboard.

        Input:
            None.
        Output:
            None.
        """
        runs_snap: dict[str, Any] = {}
        leaderboard: list[dict[str, Any]] = []
        for alg, engine in self._engines.items():
            snap = engine.get_live_snapshot()
            runs_snap[alg] = snap
            leaderboard.append(_build_race_leaderboard_entry(alg, snap["kpis"]))
        leaderboard.sort(
            key=lambda row: (
                row["completed_requests"] == ZERO_INT,
                row["avg_total_time_s"],
            )
        )
        await self._ws.send_json(
            {
                "type": "race_frame",
                "sim_time_s": self._sim_clock_s,
                "runs": runs_snap,
                "leaderboard": leaderboard,
                "paused": self._paused,
                "speed": self._speed,
            }
        )

    async def _finish_race(self, stopped: bool) -> None:
        """
        Finalize all racing engines, compute final leaderboard, send 'race_completed',
        and release resources cleanly.

        Input:
            stopped (bool): True if stopped early by user; False on full completion.
        Output:
            None.
        """
        if self._config is None:
            self._close_all()
            return
        runs_out: dict[str, Any] = {}
        leaderboard: list[dict[str, Any]] = []
        max_end_s: float = ZERO_FLOAT
        for alg, engine in self._engines.items():
            result = engine.finalize_live()
            runs_out[alg] = serialize_simulation_result(result, self._config)
            summary_dict = result.summary.to_dict()
            max_end_s = max(max_end_s, result.summary.simulation_end_time_s)
            leaderboard.append(_build_race_leaderboard_entry(alg, summary_dict))
        leaderboard.sort(key=lambda row: row["avg_total_time_s"])
        self._close_all()
        await self._ws.send_json(
            {
                "type": "race_completed",
                "stopped": stopped,
                "algorithms": list(runs_out.keys()),
                "max_end_time_s": max_end_s,
                "leaderboard": leaderboard,
                "runs": runs_out,
            }
        )

    async def _handle_start(self, msg: dict[str, Any]) -> None:
        """
        Validate inputs, initialize all racing engines in lockstep, and emit
        initial 'started' and t=0 'race_frame' messages.

        Input:
            msg (dict[str, Any]): Client 'start' JSON command for race mode.
        Output:
            None.
        """
        self._close_all()
        try:
            config, requests = _validate_start_inputs(self._validator, msg)
            raw_algos = msg.get("algorithms") or list(RACE_DEFAULT_ALGORITHMS)
            unique_algos = list(dict.fromkeys(str(a) for a in raw_algos))
            if not unique_algos:
                raise ValueError("Race mode requires at least one algorithm.")
            for alg in unique_algos:
                alloc = AlgorithmFactory.create(alg)
                engine = SimulationEngine(config=config, allocator=alloc, validator=self._validator)
                await asyncio.to_thread(engine.initialize_live, requests)
                self._allocators[alloc.name] = alloc
                self._engines[alloc.name] = engine
        except (ContractValidationError, ValueError, RuntimeError) as exc:
            self._close_all()
            await self._ws.send_json({"type": "error", "detail": str(exc), "fatal": True})
            return

        self._config = config
        self._sim_clock_s = ZERO_FLOAT
        self._speed = _clamp_speed(msg.get("speed", LIVE_DEFAULT_SPEED))
        self._paused = False
        self._running = True
        self._last_wall_s = time.monotonic()

        await self._ws.send_json(
            {
                "type": "started",
                "algorithms": list(self._engines.keys()),
                "building": serialize_building_metadata(config),
                "speed": self._speed,
            }
        )
        await asyncio.to_thread(self._step_all_engines, ZERO_FLOAT)
        await self._send_race_frame()
        if all(eng.is_finished() for eng in self._engines.values()):
            await self._finish_race(stopped=False)

    def _step_all_engines(self, target_t: float) -> None:
        """
        Step every unfinished racing engine up to target_t synchronously.

        Input:
            target_t (float): Shared target simulation timestamp in seconds.
        Output:
            None.
        """
        for engine in self._engines.values():
            if not engine.is_finished():
                engine.step_until(target_t)

    async def _tick_race(self) -> None:
        """
        Advance the shared race clock and step all engines in lockstep.

        Input:
            None.
        Output:
            None.
        """
        if not self._running or self._paused or not self._engines:
            return
        now = time.monotonic()
        dt_wall = min(LIVE_MAX_WALL_DT_S, max(ZERO_FLOAT, now - self._last_wall_s))
        self._last_wall_s = now
        self._sim_clock_s += dt_wall * self._speed
        try:
            await asyncio.to_thread(self._step_all_engines, self._sim_clock_s)
        except (ContractValidationError, ValueError, RuntimeError) as exc:
            await self._ws.send_json({"type": "error", "detail": str(exc), "fatal": True})
            self._close_all()
            return
        await self._send_race_frame()
        if all(eng.is_finished() for eng in self._engines.values()):
            await self._finish_race(stopped=False)

    async def run(self) -> None:
        """
        Execute the race WebSocket lifecycle loop until client disconnect.

        Input:
            None.
        Output:
            None.
        """
        cmd_queue: asyncio.Queue[Optional[dict[str, Any]]] = asyncio.Queue()
        reader_task = asyncio.create_task(_ws_reader_loop(self._ws, cmd_queue))
        try:
            while True:
                timeout = LIVE_TICK_INTERVAL_S if (self._running and not self._paused) else LIVE_WS_IDLE_POLL_S
                try:
                    msg = await asyncio.wait_for(cmd_queue.get(), timeout=timeout)
                except asyncio.TimeoutError:
                    await self._tick_race()
                    continue
                if msg is None:
                    break
                cmd = msg.get("type")
                if cmd == "start":
                    await self._handle_start(msg)
                elif cmd == "pause" and self._running:
                    self._paused = True
                    await self._send_race_frame()
                elif cmd == "resume" and self._running:
                    self._paused = False
                    self._last_wall_s = time.monotonic()
                    await self._send_race_frame()
                elif cmd == "set_speed":
                    self._speed = _clamp_speed(msg.get("speed"))
                    if self._running:
                        await self._send_race_frame()
                elif cmd == "stop" and self._running:
                    await self._finish_race(stopped=True)
        except WebSocketDisconnect:
            pass
        finally:
            reader_task.cancel()
            self._close_all()
