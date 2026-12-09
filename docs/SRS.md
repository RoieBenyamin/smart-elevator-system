# Software Requirements Specification (SRS)

## 1. Purpose, Scope & References

### 1.1 Document Purpose
This Software Requirements Specification (SRS) defines the functional requirements, non-functional requirements, external interfaces, system actors, and behavioral use cases for the **Smart Elevator Allocation System** (Assignment 3, *Introduction to Software Engineering — OOP/OOD*, Ariel University).

### 1.2 Product Scope
The Smart Elevator Allocation System is an end-to-end engineering suite for designing, simulating, visualizing, benchmarking, and deploying real-time (**online**) **Destination Dispatch** elevator allocation algorithms across both a **PC Discrete-Event Simulator** and a physical **ESP32 microcontroller** connected over WiFi HTTP/JSON.

Core capabilities include:
- Strict validation of shared class JSON configurations (`SimulationConfig`), runtime messages (`Request`, `Response`, `ElevatorState`), and CSV data files (`requests.csv`, `output.csv`).
- Deterministic seeded traffic generation across four realistic traffic profiles (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`).
- Exact linear-kinematics discrete-event simulation supporting trapezoidal and triangular velocity profiles, sliding door cycles, stochastic boarding/alighting draws, person and weight capacity limits, and full-car overflow retries.
- Pluggable real-time online allocation strategies (`FCFS`, `SCAN`, `SmartDestinationDispatch`, `SmartDestinationDispatch (no heuristics)`, and `ESP32RemoteAlgorithm`) behind a single Strategy Pattern interface.
- A standalone C++ implementation of `SmartDestinationDispatchAllocator` running natively on **ESP32-S3** (and classic ESP32 fallback) microcontrollers over WiFi HTTP/JSON, plus a local PC loopback mock server (`esp32-mock`).
- An interactive browser-based **Live Real-Time Animated Web GUI** powered by bidirectional **WebSockets** (`/ws/simulate`, `/ws/race`), 60 FPS Canvas interpolation, live mid-run **Call Injection**, live KPIs, custom file upload/export, live ESP32-S3 wireless execution, and a lockstep 3-way **Live Algorithm Race**.
- A reproducible multi-seed benchmark runner and four-layer automated `pytest` test suite.

### 1.3 Reference Documents
- Official Assignment Specification: `I2SE_Exe3.docx`
- Class JSON & CSV Contract: [contracts/CONTRACT.md](../contracts/CONTRACT.md) and [contracts/elevator-contract.schema.json](../contracts/elevator-contract.schema.json)
- Formal Optimization Problem: [docs/OPTIMIZATION_PROBLEM.md](OPTIMIZATION_PROBLEM.md)
- High-Level & Low-Level Design: [docs/HLD.md](HLD.md), [docs/LLD.md](LLD.md)
- Testing Strategy & Results: [docs/TESTING.md](TESTING.md), [docs/RESULTS.md](RESULTS.md)
- ESP32 Hardware & Firmware Guide: [firmware/README.md](../firmware/README.md)

---

## 2. System Actors

| Actor | Role & Interaction with the System |
|---|---|
| **Passenger / Request Generator** | Originates chronologically ordered single-passenger Destination Dispatch calls `(request_id, time_s, src, dst)` either via the deterministic `RequestGenerator` or an externally supplied `requests.csv`. |
| **System Operator / Student** | Interacts via the unified CLI (`main.py`) to validate configs, generate traffic, run simulations, compare algorithms via multi-seed benchmarks, start the Web GUI or `esp32-mock` server, and execute `pytest`. |
| **Simulation Engine** | Drives the discrete-event clock, advances elevator cars under exact trapezoidal/triangular kinematics, enforces capacity and Section-9 retries, streams `Request` and integer-floor `ElevatorState` messages to the active allocator, and produces `output.csv` and KPI summaries. |
| **Web GUI User** | Uses a modern web browser connected over live **WebSockets** (`/ws/simulate`, `/ws/race`) to configure or upload buildings and traffic, run real-time live simulations or lockstep 3-way Algorithm Races, adjust speed (`1x–20x`), pause/resume/stop, inject live calls mid-run (`From -> To`), connect to an ESP32-S3 IP, and download `requests.csv` / `output.csv`. |
| **ESP32-S3 Controller** | Embedded microcontroller (**ESP32-S3**, 240 MHz dual-core Xtensa LX7, 4 MB Embedded Flash `dio`, Native USB-Serial/JTAG, with classic ESP32 fallback) hosting the standalone C++ `SmartDestinationDispatchAllocator` over WiFi HTTP/JSON (`/health`, `/init`, `/allocate`, `/state`), making real-time online elevator assignments on-chip as requests arrive on the live clock. |

---

## 3. Use-Case Diagram

```mermaid
flowchart LR
    GEN["Passenger / Request Generator"]
    OP["System Operator / Student"]
    SIM["Simulation Engine"]
    WEB["Web GUI User"]
    ESP["ESP32-S3 Controller"]

    subgraph SYS["Smart Elevator Allocation System"]
        UC1(("UC-1: Validate Contract Config and CSVs"))
        UC2(("UC-2: Generate Deterministic Traffic"))
        UC3(("UC-3: Run Discrete-Event Simulation"))
        UC4(("UC-4: Allocate Request Online"))
        UC5(("UC-5: Sync Elevator State and Retry Full Car"))
        UC6(("UC-6: Stream Live Animation, Call Injection and Race"))
        UC7(("UC-7: Dispatch Live via ESP32-S3 WiFi or Mock"))
        UC8(("UC-8: Run Multi-Seed Benchmarks"))
    end

    OP --> UC1
    OP --> UC2
    OP --> UC3
    OP --> UC8
    GEN --> UC2
    GEN --> UC3
    SIM --> UC1
    SIM --> UC3
    SIM --> UC4
    SIM --> UC5
    WEB --> UC1
    WEB --> UC2
    WEB --> UC6
    WEB --> UC7
    UC4 -.->|"include"| UC7
    UC3 -.->|"include"| UC4
    UC3 -.->|"include"| UC5
    UC7 --> ESP
    UC8 -.->|"include"| UC3
```

---

## 4. Functional Requirements

| ID | Category | Requirement Specification | Verification |
|---|---|---|---|
| **FR-1** | Contract Validation | The system shall validate every `SimulationConfig`, `Request`, `Response`, `ElevatorState`, `requests.csv`, and `output.csv` against Draft 2020-12 JSON Schema (`additionalProperties: false`, strict non-boolean integer checks, finite numbers) and all **8 Section-13 semantic rules**, rejecting malformed or unknown-key payloads with actionable error messages. | `tests/unit/test_setup_and_schema.py`, `tests/unit/test_validator.py` |
| **FR-2** | Floor & Optional Field Support | The system shall support `Floors` in both contiguous range (`{"min": a, "max": b}`) and explicit unique array (`[0, 10, ...]`) representations, including negative basement floors and floor `0`, and gracefully handle optional contract fields (`address`, `metadata`, `persons`, `load_kg`). | `tests/unit/test_models.py`, `tests/unit/test_validator.py` |
| **FR-3** | Deterministic Request Generation | Given a valid `SimulationConfig`, request count, duration, traffic profile (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`), and integer seed, the system shall generate byte-for-byte repeatable `requests.csv` streams strictly sorted by `(time_s, request_id)`, guaranteeing `src != dst` and at least one co-serving elevator (Rule #6). | `tests/unit/test_generator.py` |
| **FR-4** | Linear Kinematics Physics | The simulator shall compute elevator motion exclusively in `floors/s` and `floors/s^2` using exact trapezoidal ($d \ge v_{\max}^2 / a$) and triangular ($0 < d < v_{\max}^2 / a$) profiles, exact mid-flight braking distance ($d_{\text{brake}} = v^2 / 2a$), and continuous position/velocity sampling. | `tests/unit/test_kinematics.py` |
| **FR-5** | Discrete-Event & Incremental Live Stepping | At $t=0$, all elevators shall start stationary at `initial_floor` with doors closed. `SimulationEngine` shall support both batch execution (`run()`) and incremental live stepping (`initialize_live()`, `step_until()`, `inject_request()`, `get_live_snapshot()`, `finalize_live()`) producing byte-identical `output.csv` and never calling `allocate()` ahead of `sim_clock_s`. Every stop shall accumulate `door_open_s`, per-passenger clamped Gaussian boarding/alighting draws (`max(min, Normal(mean, std))`), and `door_close_s`. | `tests/integration/test_simulator.py`, `tests/integration/test_live_engine.py`, `tests/integration/test_edge_cases_and_stress.py` |
| **FR-6** | Capacity Enforcement & Section-9 Retries | The simulator shall enforce both `persons <= max_persons` and `load_kg <= max_weight_kg` (using named constant `DEFAULT_PASSENGER_WEIGHT_KG = 75.0`). Alighting passengers shall exit before waiting passengers board. If an assigned elevator arrives full, waiting passengers shall never exceed capacity; instead, deterministic retry requests (`<base_id>_retry<k>`) shall be emitted and re-allocated. | `tests/integration/test_simulator.py` |
| **FR-7** | Online Allocation & Irrevocability | Allocation algorithms shall operate strictly online—receiving one `Request` at its arrival timestamp `time_s` with zero lookahead into future requests—and return an irrevocable, Rule #8-compliant `Response(request_id, elevator_id)`. | `tests/unit/test_baselines.py`, `tests/unit/test_smart_dd.py` |
| **FR-8** | Destination Dispatch Optimization & Baselines | The system shall provide a Strategy Pattern `AllocationAlgorithm` ABC implemented by `FCFSAlgorithm`, `SCANAlgorithm`, `SmartDestinationDispatchAlgorithm` (Minimum Marginal Cost Insertion with exact LOOK kinematic rollout, capacity awareness, and `BuildingMetadata` hints), `smart_dd_pure` ablation, and `ESP32RemoteAlgorithm`. | `tests/integration/test_baselines_sim.py`, `tests/integration/test_smart_dd_vs_baselines.py` |
| **FR-9** | Contract CSV Export & Passenger Metrics | The simulator shall export UTF-8 `output.csv` with exact header `request_id,time_s,src,dst,elevator_id,event,floor` (3 rows per completed trip, no list cells) and compute passenger-level Waiting (`PICKUP - ASSIGN`), Ride (`DROPOFF - PICKUP`), and Total Journey (`DROPOFF - ASSIGN`) mean, median (P50), P95, and max KPIs anchored to each passenger's original `ASSIGN` timestamp. | `tests/integration/test_simulator.py`, `tests/unit/test_validator.py` |
| **FR-10** | ESP32-S3 Firmware & Wireless Protocol | The system shall provide standalone C++ firmware (`firmware/`) running `SmartDestinationDispatchAllocator` on **ESP32-S3** (`esp32-s3-devkitc-1`, 4 MB `dio` Flash, Native USB CDC, resilient Wi-Fi auto-connect with `8.5 dBm` TX power and background 10 s reconnect, plus interactive `IP`/`WIFI`/`TEST` Serial commands; `esp32dev` fallback) over WiFi HTTP/JSON (`GET /health`, `POST /init`, `POST /allocate`, `POST /state`) using exact `CONTRACT.md` payloads, firing live in real time via `ESP32RemoteAlgorithm` and testable without hardware via `python main.py esp32-mock`. | `tests/unit/test_esp32_protocol.py`, `tests/e2e/test_esp32_loopback.py`, PlatformIO `esp32s3` build |
| **FR-11** | Live Real-Time Web GUI, Call Injection & Race | The system shall serve a FastAPI + WebSocket (`/ws/simulate`, `/ws/race`) + HTML5 Canvas Web GUI executing simulations live in real time (`1x` default, selectable `1x–20x`) with `LIVE` indicator, `Pause/Resume/Stop`, mid-run **Live Call Injection** (`From -> To`), live ESP32-S3 RTT pill, smooth 60 FPS car/door interpolation, passenger badges, dual person+weight load gauges, live KPIs, live event log, CSV upload/download, and a lockstep 3-way **Live Algorithm Race**. | `tests/e2e/test_web_api.py`, `node --check` |
| **FR-12** | Unified CLI & Reproducible Benchmarks | `main.py` shall expose `generate`, `simulate`, `benchmark`, `web`, and `esp32-mock` subcommands returning exit code `0` on success and non-zero with descriptive `stderr` errors on invalid inputs or runtime failures, plus reproducible multi-seed Markdown benchmark exports. | `tests/e2e/test_benchmark_cli.py`, `tests/unit/test_benchmark_stats.py` |

---

## 5. Non-Functional Requirements

| ID | Attribute | Target & Engineering Standard |
|---|---|---|
| **NFR-1** | Determinism & Reproducibility | Identical `(config.json, requests.csv, algorithm)` inputs shall produce byte-for-byte identical `output.csv` across repeated runs; `RequestGenerator` and `SimulationEngine` use isolated `random.Random(seed)` instances without mutating global RNG state. |
| **NFR-2** | Real-Time Online Latency | Per-request allocation latency shall remain well below real-time human arrival intervals (< 10 ms on PC; < 5 ms on ESP32-S3). Observed: Python median `0.19–0.24 ms`, WebSocket live stream at 25 Hz interpolated to 60 FPS, and ESP32-S3 dual-core 240 MHz C++ `SmartDestinationDispatchAllocator` timed via `micros()` with live RTT surfaced in the Web GUI. |
| **NFR-3** | Embedded Memory & Watchdog Safety | ESP32-S3 firmware shall avoid `.dram0.bss` static overflow and `loopTask` stack overflow by allocating `SmartDestinationDispatchAllocator` once in `setup()` (`~68 KB` heap, zero per-request heap fragmentation), raising `loopTask` stack to `16 KB`, capping HTTP bodies (`16 KB`), and avoiding blocking `delay()` inside request handlers. |
| **NFR-4** | Maintainability & Clean OOP/SOLID | Strict separation of concerns across `models`, `validation`, `physics`, `generator`, `simulator`, `algorithms`, `esp32`, and `web`; zero circular imports, zero magic numbers (`src/constants.py`), functions `<= 60` lines, full Python type hints, and mandatory `Input:`/`Output:` docstrings enforced automatically via AST tests. |
| **NFR-5** | Security & Input Hygiene | Personal WiFi credentials shall NEVER be committed to Git (stored strictly in gitignored `firmware/include/secrets.h`, templated by `secrets.h.example`). All Web GUI uploads enforce size limits (`5 MB`), UTF-8 BOM-safe decoding, basename filename sanitization, schema validation, and request/row count caps without unhandled HTTP 500 crashes. |
| **NFR-6** | Fault Tolerance & Network Resilience | `ESP32RemoteAlgorithm` enforces bounded timeouts, retries safe idempotent endpoints (`GET /health`, `POST /init`, `POST /state`) while never blindly retrying non-idempotent `POST /allocate`, validates returned `Response` against Rule #8, and surfaces clear HTTP 502 / CLI diagnostics on network failures. |
| **NFR-7** | Usability & Live Visualization Fidelity | Web GUI shall interpolate live 25 Hz WebSocket telemetry smoothly to 60 FPS on Canvas, prevent stale-state or socket leaks across mode switches or new runs by cleanly closing active WebSockets and resetting state, preserve container-local Event Log scrolling (zero `scrollIntoView()`), and display clear inline validation errors. |
| **NFR-8** | Automated Testability & CI | Four-layer `pytest` suite (`unit`, `contract`, `integration`, `e2e`) covering live stepping equivalence, mid-run injection, WebSockets, and ESP32-S3 firmware structure, achieving >= 90% line coverage of `src/` with 100% pass rate and zero warnings. |

---

## 6. Structured Use-Case Specifications

### UC-1: Validate Contract Config and CSVs
- **Primary Actors:** System Operator / Student, Web GUI User, Simulation Engine
- **Trigger:** Loading a `config.json`, `requests.csv`, or `output.csv` via CLI, simulator, or Web GUI upload endpoint.
- **Preconditions:** Canonical JSON Schema (`contracts/elevator-contract.schema.json`) is present.
- **Main Flow:**
  1. System decodes UTF-8 (BOM-safe) input and parses JSON or CSV.
  2. `SchemaValidator` checks Draft 2020-12 compliance (`additionalProperties: false`, strict non-boolean integer types, finite bounds).
  3. `ContractValidator` enforces all 8 Section-13 semantic rules and CSV header/sort/lifecycle invariants.
  4. System returns typed immutable domain objects (`SimulationConfig`, `list[Request]`, or `list[OutputRow]`).
- **Alternative / Error Flows:**
  - *E1 (Unknown field / wrong type / NaN):* Raises `ContractValidationError` (CLI exits non-zero; Web API returns HTTP `422`).
  - *E2 (Section-13 violation):* Raises `SemanticRuleError` citing exact rule number `1..8`.
  - *E3 (Oversized Web upload > 5 MB):* Web API rejects with HTTP `400` before parsing.
- **Postconditions:** Only contract-valid data enters simulation or allocation modules.

### UC-2: Generate Deterministic Traffic
- **Primary Actors:** Passenger / Request Generator, System Operator / Student, Web GUI User
- **Trigger:** Running `python main.py generate ...` or submitting the Web GUI Traffic Generator form (`POST /api/generate-requests`).
- **Preconditions:** Validated `SimulationConfig` containing at least one elevator serving >= 2 distinct floors.
- **Main Flow:**
  1. `RequestGenerator` computes the sorted set of all co-servable `(src, dst)` floor pairs (`src != dst`).
  2. Using an isolated `random.Random(seed)`, it samples arrival timestamps and trip pairs shaped by the selected `TrafficProfile` and `BuildingMetadata` (`lobby_floor`, `building_type`).
  3. Events are sorted chronologically, labeled `R1..Rn`, and re-sorted by `(time_s, request_id)`.
  4. Output is written to `requests.csv` (CLI) or returned as JSON + CSV text (Web API).
- **Alternative / Error Flows:**
  - *E1 (Invalid count/duration/seed or 1-floor building):* Raises `ValueError` (CLI exits non-zero; Web API returns HTTP `422`).
- **Postconditions:** Byte-identical `requests.csv` satisfying `CONTRACT.md` Section 11 and Rule #6.

### UC-3: Run Discrete-Event Simulation
- **Primary Actors:** Simulation Engine, System Operator / Student
- **Trigger:** Running `python main.py simulate ...` or calling `POST /api/simulate`.
- **Preconditions:** Validated `SimulationConfig`, validated `requests.csv`, and an initialized `AllocationAlgorithm`.
- **Main Flow:**
  1. `SimulationEngine` initializes cars at `initial_floor` (`t=0`, `IDLE`, doors closed) and calls `allocator.initialize(config)`.
  2. All requests are pushed onto the deterministic `EventQueue`.
  3. Engine pops events in `(time_s, priority, seq_id)` order, invoking UC-4 on each `REQUEST_ARRIVAL` and UC-5 on arrivals/stops.
  4. Engine computes passenger-level KPIs, exports `output.csv`, and returns `SimulationResult`.
- **Alternative / Error Flows:**
  - *E1 (Impossible passenger weight > car `max_weight_kg`):* Safety retry guard terminates with `RuntimeError` (CLI exits non-zero; Web API returns HTTP `422`) instead of infinite looping.
- **Postconditions:** Validated Section-12 `output.csv`, `SimulationSummary`, kinematic `trace_segments`, and `ElevatorState` history.

### UC-4: Allocate Request Online
- **Primary Actors:** Simulation Engine, Allocation Algorithm (Local or ESP32 Controller)
- **Trigger:** `REQUEST_ARRIVAL` event at timestamp `t = request.time_s`.
- **Preconditions:** Fresh `ElevatorState` snapshots for moving cars have been pushed to the allocator.
- **Main Flow:**
  1. Engine calls `allocator.allocate(request)` with ONLY the current `Request` (zero future lookahead).
  2. Allocator filters eligible cars serving both `src` and `dst`, scores each candidate (`FCFS`, `SCAN`, or `SmartDestinationDispatch` LOOK rollout), and returns `Response(request_id, elevator_id)`.
  3. Engine validates Rule #8 and logs `ASSIGN` at `request.time_s`.
- **Alternative / Error Flows:**
  - *E1 (Ineligible or malformed `Response`):* `ContractValidator` raises `SemanticRuleError` / `ContractValidationError` (wrapped as `ESP32TransportError` for remote hardware).
- **Postconditions:** Assignment is final and irrevocably bound to the selected elevator car.

### UC-5: Sync Elevator State and Retry Full Car
- **Primary Actors:** Simulation Engine, Allocation Algorithm
- **Trigger:** Elevator reaches a scheduled stop (`DOOR_OPENED`), completes a transition, or is moving when a new request arrives.
- **Preconditions:** Elevator car is executing a scheduled leg or door cycle.
- **Main Flow:**
  1. At `DOOR_OPENED` (`t_open`), onboard passengers with `dst == floor` alight first (`DROPOFF` logged at `t_open`), freeing capacity.
  2. Waiting passengers at `floor` board in `(time_s, request_id)` order while `persons <= max_persons` and `load_kg <= max_weight_kg` (`PICKUP` logged at `t_open`).
  3. For any waiting passenger who still cannot fit, engine generates a deterministic retry request (`<base_id>_retry<k>`) at `t_open` and schedules it on the `EventQueue`.
  4. Engine emits an integer-floor `ElevatorState` snapshot to `allocator.update_state(state)`.
- **Alternative / Error Flows:**
  - *E1 (No waiting passengers overflow):* Step 3 is skipped cleanly.
- **Postconditions:** Zero capacity violations, zero lost passengers, and synchronized allocator shadow state.

### UC-6: Stream Live Animation, Call Injection and Race
- **Primary Actors:** Web GUI User
- **Trigger:** Opening `http://127.0.0.1:8000` and clicking **Start Live Simulation** or **Start Live 3-Way Race**.
- **Preconditions:** FastAPI server is running (`python main.py web`).
- **Main Flow:**
  1. User selects a preset or uploads custom `config.json` / `requests.csv`, or generates traffic inline.
  2. Browser opens a live WebSocket to `/ws/simulate` (Single Mode) or `/ws/race` (3-Way Lockstep Race: FCFS vs. SCAN vs. Smart DD) and sends `start` (default `1x` real-time speed).
  3. Server steps `SimulationEngine` incrementally on the live clock (`step_until`), never calling `allocate()` before `request.time_s`, and streams 25 Hz live frames interpolated to 60 FPS by `LiveStreamInterpolator`.
  4. User controls live playback (`Pause/Resume`, `Stop`, speed `1x/2x/5x/10x/20x`) and may inject new calls mid-run (`From -> To` -> `Call Now`), triggering immediate online allocation (including on physical ESP32-S3 hardware) and live Event Log updates.
  5. Upon natural completion or `Stop`, server sends finalized `output_rows`, unlocking `Download output.csv` in Single Mode.
- **Alternative / Error Flows:**
  - *E1 (User switches preset/mode or starts new run):* Active WebSocket is closed cleanly and canvas/KPIs reset without stale frames.
  - *E2 (Invalid live call `src == dst` or unservable floor pair):* Server sends non-fatal `error` message displayed inline while keeping the live session running.
- **Postconditions:** Live motion and Serial Monitor logs match `output.csv` events 1-to-1.

### UC-7: Dispatch Live via ESP32-S3 WiFi or Mock
- **Primary Actors:** Simulation Engine, Web GUI User, ESP32-S3 Controller
- **Trigger:** Selecting `--algorithm esp32 --esp32-url http://<IP>` in CLI or **ESP32-S3 Remote (WiFi HTTP)** in the Web GUI.
- **Preconditions:** Physical **ESP32-S3** flashed with `firmware/` on the same 2.4 GHz WiFi LAN (or local `python main.py esp32-mock` running).
- **Main Flow:**
  1. `ESP32RemoteAlgorithm` initializes the board via `POST /init` (`SimulationConfig`).
  2. As the live clock reaches each scheduled or injected request `time_s`, `SimulationEngine` sends `POST /allocate` and `POST /state` live over WiFi in a worker thread (`asyncio.to_thread`) and surfaces live round-trip latency (`esp32_rtt_ms`) in the Web GUI.
  3. ESP32-S3 executes `SmartDestinationDispatchAllocator` natively in C++ and logs live `[ESP32-S3] INIT`, `[ESP32-S3] ALLOC ... (X us)`, and `[ESP32-S3] STATE` telemetry on Serial Monitor in sync with on-screen motion.
- **Alternative / Error Flows:**
  - *E1 (Unreachable host, HTTP 4xx/5xx, malformed JSON, or timeout):* Raises `ESP32TransportError` (WebSocket sends fatal `error`; REST maps to HTTP `502 Bad Gateway`; CLI exits non-zero). `POST /allocate` is never retried blindly.
- **Postconditions:** Hardware-in-the-loop simulation completes in real time using identical contract schemas as local execution.

### UC-8: Run Multi-Seed Benchmarks
- **Primary Actors:** System Operator / Student
- **Trigger:** Running `python main.py benchmark [--duration 240] [--markdown-out path]`.
- **Preconditions:** Built-in validated building presets are loadable.
- **Main Flow:**
  1. `BenchmarkRunner` evaluates all 3 preset buildings × 4 traffic profiles × 20 paired seeds across 4 algorithms (`fcfs`, `scan`, `smart_dd`, `smart_dd_pure`), varying both request and boarding seeds per run.
  2. Aggregates Mean ± std, Median (P50), P95, Max (Wait, Ride, Total), percentage deltas, paired seed wins, and retry counts.
  3. Prints and optionally writes formatted Markdown tables.
- **Alternative / Error Flows:**
  - *E1 (Invalid `--seeds`, `--count`, or `--duration`):* CLI prints validation error to `stderr` and exits non-zero.
- **Postconditions:** Reproducible empirical benchmark tables matching [docs/RESULTS.md](RESULTS.md).
