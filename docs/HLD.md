# High-Level Design (HLD)

## 1. Architectural Goals

The design follows four principles:

1. **Contract-First Interoperability**: Every component communicates exclusively using the data structures defined in [contracts/CONTRACT.md](../contracts/CONTRACT.md) (`SimulationConfig`, `Request`, `Response`, `ElevatorState`, `requests.csv`, `output.csv`). Any class-compatible algorithm or simulator can be swapped in without code changes.
2. **Pluggable Allocation Strategy (PC & Hardware Parity)**: Allocation logic sits behind a single abstract interface (`AllocationAlgorithm`). Both in-process Python algorithms (`FCFS`, `SCAN`, `SmartDestinationDispatch`) and the remote microcontroller adapter (`ESP32RemoteAlgorithm`) implement this exact interface.
3. **Deterministic Reproducibility**: the request generator and the simulator each create their own `random.Random(seed)`, so a given `(config.json, requests.csv, algorithm)` always produces the same `output.csv`. Both are seeded with the same `seed`, so the two streams are separate objects but not statistically independent. Boarding times are drawn from the simulator's stream in event order, so two algorithms run on the same requests do not see the same boarding time for the same passenger (see [RESULTS.md](RESULTS.md), section 6).
4. **True Live Real-Time Execution & Clean Presentation Separation**: `SimulationEngine` supports incremental live stepping (`step_until`, `inject_request`) driven over bidirectional WebSockets (`/ws/simulate`, `/ws/race`) so requests are allocated strictly when the live simulation clock reaches `request.time_s` (matching physical ESP32-S3 Serial logs in real time), while `LiveStreamInterpolator` interpolates 25 Hz telemetry smoothly to 60 FPS on the HTML5 Canvas.

---

## 2. System Component Architecture

```mermaid
flowchart LR
    subgraph Inputs["Inputs & Contract Layer"]
        CFG["config.json (SimulationConfig)"]
        SCHEMA["elevator-contract.schema.json + Section 13 Rules"]
        VAL["ContractValidator"]
        GEN["RequestGenerator (Seeded Profiles)"]
        REQCSV["requests.csv"]
    end

    subgraph Core["Simulation & Physics Core"]
        ENG["SimulationEngine (Discrete-Event Loop)"]
        KIN["KinematicsEngine (Trapezoidal / Triangular)"]
        MET["MetricsCollector"]
        BENCH["BenchmarkRunner (Multi-Seed Paired Suite)"]
        OUTCSV["output.csv"]
    end

    subgraph Allocators["Allocation Layer (Strategy Pattern)"]
        ABC["AllocationAlgorithm Interface"]
        FCFS["FCFSAlgorithm"]
        SCAN["SCANAlgorithm"]
        SMART["SmartDestinationDispatchAlgorithm"]
        ESPADAPT["ESP32RemoteAlgorithm (HTTP/JSON Adapter)"]
    end

    subgraph Hardware["Edge Microcontroller (ESP32-S3)"]
        ESPHTTP["ESP32-S3 WiFi REST Server (/init, /allocate, /state, /health)"]
        ESPCORE["C++ SmartDestinationDispatchAllocator"]
        MOCK["RunningESP32MockServer (PC Loopback Mode)"]
    end

    subgraph Presentation["CLI & Live WebSocket Web GUI"]
        CLI["main.py CLI (generate, simulate, benchmark, web, esp32-mock)"]
        API["FastAPI Backend + WebSockets (/ws/simulate, /ws/race)"]
        UI["Live 60 FPS Canvas SPA + Call Injection + 3-Way Race"]
    end

    CFG --> VAL
    SCHEMA --> VAL
    VAL --> GEN
    GEN --> REQCSV
    VAL --> ENG
    REQCSV --> ENG
    KIN <--> ENG
    ENG -->|"init / Request / ElevatorState"| ABC
    ABC -->|"Response (elevator_id)"| ENG
    ABC -.-> FCFS
    ABC -.-> SCAN
    ABC -.-> SMART
    ABC -.-> ESPADAPT
    ESPADAPT <-->|"WiFi HTTP/JSON"| ESPHTTP
    ESPHTTP <--> ESPCORE
    ESPADAPT -.->|"Local Test Mode"| MOCK
    ENG --> MET
    MET --> OUTCSV
    CLI --> GEN
    CLI --> ENG
    CLI --> BENCH
    CLI --> API
    CLI --> MOCK
    BENCH --> ENG
    API <--> ENG
    API <-->|"WebSocket Live Frames & Controls"| UI
```

---

## 3. Major Subsystems & Responsibilities

| Subsystem | Package / Path | Responsibility |
|---|---|---|
| **Contract & Validation** | `contracts/`, `src/models/`, `src/validation/` | Defines immutable domain models matching `$defs`, validates Draft 2020-12 JSON Schema (`additionalProperties: false`), enforces all 8 Section-13 semantic rules, and validates `requests.csv` / `output.csv`. |
| **Deterministic Request Generator** | `src/generator/` | Generates repeatable traffic streams (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`) using `SimulationConfig` + `seed`, filtering strictly to co-servable `(src, dst)` pairs and sorting by `(time_s, request_id)`. |
| **Physics Kinematics** | `src/physics/` | Computes exact travel durations (trapezoidal vs. triangular), minimum braking distances for mid-flight stops, and continuous position/velocity interpolation at any timestamp `t`. |
| **Discrete-Event & Live Simulator** | `src/simulator/` | Advances simulation clock via an event priority queue (`REQUEST_ARRIVAL`, `ELEVATOR_ARRIVAL`, `DOOR_OPENED`, `DWELL_COMPLETE`, `DOOR_CLOSED`) either in batch (`run()`) or incrementally in live real time (`initialize_live`, `step_until`, `inject_request`, `get_live_snapshot`), enforces capacity/weight with Section-9 retries, emits `ElevatorState` updates, records `output.csv`, and computes KPIs. |
| **Allocation Algorithms** | `src/algorithms/` | Implements `AllocationAlgorithm` ABC with `FCFSAlgorithm`, `SCANAlgorithm`, and `SmartDestinationDispatchAlgorithm` (Minimum Marginal Cost Insertion + `BuildingMetadata` idle awareness). |
| **ESP32-S3 Bridge & Firmware** | `src/esp32/`, `firmware/` | Bridges the PC simulator to an **ESP32-S3** (`esp32-s3-devkitc-1`, 4 MB `dio` Flash, Native USB CDC, resilient Wi-Fi auto-reconnect + `8.5 dBm` TX power, interactive `IP`/`WIFI`/`TEST` Serial commands, with `esp32dev` fallback) over WiFi HTTP/JSON using exact `CONTRACT.md` payloads; includes standalone C++ `SmartDestinationDispatchAllocator` on-chip (with RTT tracking) and a local Python loopback mock server for hardware-free E2E testing. |
| **Live WebSocket Web GUI** | `src/web/` | FastAPI server + bidirectional WebSockets (`/ws/simulate`, `/ws/race`) + Carbon Graphite HTML5 Canvas SPA providing true live real-time car motion (`1x–20x`), `Pause/Resume/Stop`, mid-run **Live Call Injection**, sliding doors, passenger badges, live KPIs, ESP32-S3 RTT badge, `output.csv` download, and lockstep 3-way **Live Algorithm Race**. |
| **CLI & Benchmarks** | `main.py`, `docs/RESULTS.md` | Unified command-line entry point for generating traffic, simulating single runs, launching the Web GUI, running the ESP32 mock server, and executing multi-seed benchmark suites. |

---

## 4. Runtime Sequence Diagrams

### 4.1 Live Real-Time WebSocket Streaming & Online Allocation Sequence

```mermaid
sequenceDiagram
    participant UI as Browser Web GUI (60 FPS Canvas)
    participant WS as FastAPI LiveSession (/ws/simulate)
    participant Sim as SimulationEngine (step_until)
    participant Alg as AllocationAlgorithm (Local or ESP32-S3)
    participant Log as MetricsCollector

    UI->>WS: WS start (config, requests, algorithm, speed=1x)
    WS->>Sim: initialize_live(requests)
    Sim->>Alg: initialize(SimulationConfig) [POST /init on ESP32-S3]
    WS-->>UI: started + initial t=0 frame

    loop Live 25 Hz clock tick (t += dt_wall * speed)
        WS->>Sim: step_until(t) [worker thread]
        opt Event at t_req <= t (scheduled or live-injected)
            Sim->>Alg: update_state(moving cars) [POST /state]
            Sim->>Alg: allocate(Request) [POST /allocate]
            Alg-->>Sim: Response(request_id, elevator_id)
            Sim->>Log: record_assign(r, elevator_id)
        end
        opt Car reaches stop floor f (DOOR_OPENED)
            Sim->>Sim: _handle_door_opened (alight then board at f)
            Sim->>Log: record_dropoff / record_pickup (t_open, f)
            Sim->>Alg: update_state(ElevatorState) [POST /state]
            opt Waiting passenger overflow (Section 9)
                Sim->>Sim: Queue retry Request (base_id_retryK) at t_open
            end
        end
        WS-->>UI: frame (cars, doors, waiting/riding/exiting, new_events, kpis, esp32_rtt_ms)
    end

    opt User clicks Call Now mid-run
        UI->>WS: inject_request (src, dst)
        WS->>Sim: inject_request(src, dst) -> immediate allocate()
        WS-->>UI: injected + updated live frame
    end

    WS->>Sim: finalize_live() on completion or Stop
    WS-->>UI: completed (full output_rows & summary for output.csv export)
```

### 4.2 PC Simulator to ESP32-S3 WiFi Protocol Topology

```mermaid
flowchart LR
    subgraph PC["Host PC (Python Live Simulator / Web GUI)"]
        SIM["SimulationEngine (Live Stepping)"]
        ADAPTER["ESP32RemoteAlgorithm (httpx + RTT)"]
    end

    subgraph LAN["Local 2.4 GHz WiFi Network (HTTP/1.1 JSON)"]
        EP1["GET /health"]
        EP2["POST /init (SimulationConfig)"]
        EP3["POST /allocate (Request -> Response)"]
        EP4["POST /state (ElevatorState)"]
    end

    subgraph MCU["ESP32-S3 Microcontroller (4MB DIO Flash, Native USB, C++)"]
        SRV["WebServer (Port 80 + Live Serial Logs)"]
        DD["SmartDestinationDispatchAllocator"]
        STATE["Heap-Allocated Shadow Elevators (RAM)"]
    end

    SIM --> ADAPTER
    ADAPTER --> EP1 --> SRV
    ADAPTER --> EP2 --> SRV
    ADAPTER --> EP3 --> SRV
    ADAPTER --> EP4 --> SRV
    SRV <--> DD
    DD <--> STATE
```

---

## 5. Cross-Cutting Engineering Policies

- **Strict Payload Validation**: Every JSON boundary (file load, Web API upload, ESP32 request/response) passes `ContractValidator` to enforce `additionalProperties: false` and all 8 Section-13 rules.
- **Named constants**: physical constants, capacity defaults (`DEFAULT_PASSENGER_WEIGHT_KG = 75.0`), retry guards (`MAX_OVERFLOW_RETRIES = 20` strict cap for empty cars, dynamically scaled by `RETRY_SAFETY_MULTIPLIER` for legitimate heavy bursts on non-empty cars), timeouts, and CSV headers are centralized in [src/constants.py](../src/constants.py).
- **Error Handling & Resilience**:
  - Invalid contract files fail fast with descriptive `ContractValidationError` / `SemanticRuleError` messages citing the violated rule.
  - `ESP32RemoteAlgorithm` enforces HTTP timeouts (`ESP32_HTTP_TIMEOUT_S`), bounded retries (`ESP32_MAX_HTTP_RETRIES`) on idempotent endpoints (`GET /health`, `POST /init`, `POST /state`) while disabling retries (`retryable=False`) on non-idempotent `POST /allocate` to prevent duplicate assignments, enforces strict Rule #8 validation on returned `Response` payloads, and raises `ESP32TransportError` (mapped to HTTP `502` in the Web GUI).
  - See [firmware/README.md](../firmware/README.md) for `secrets.h` WiFi configuration, dual-board PlatformIO/Arduino flashing instructions, Serial Monitor IP setup, PC loopback mode (`python main.py esp32-mock`), and optional BLE GATT transport extension.
- **Traceability to Assignment Deliverables**:
  - Simulator + Optimization + Hardware + GUI are loosely coupled yet integrated under one CLI (`main.py`) and tested uniformly through `pytest` (documented in [docs/TESTING.md](TESTING.md)).
