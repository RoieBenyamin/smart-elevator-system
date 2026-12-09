# High-Level Design (HLD)

## 1. Architectural Goals

The design follows four principles:

1. **Contract-First Interoperability**: Every component communicates exclusively using the data structures defined in [contracts/CONTRACT.md](../contracts/CONTRACT.md) (`SimulationConfig`, `Request`, `Response`, `ElevatorState`, `requests.csv`, `output.csv`). Any class-compatible algorithm or simulator can be swapped in without code changes.
2. **Pluggable Allocation Strategy (PC & Hardware Parity)**: Allocation logic sits behind a single abstract interface (`AllocationAlgorithm`). Both in-process Python algorithms (`FCFS`, `SCAN`, `SmartDestinationDispatch`) and the remote microcontroller adapter (`ESP32RemoteAlgorithm`) implement this exact interface.
3. **Deterministic Reproducibility**: the request generator and the simulator each create their own `random.Random(seed)`, so a given `(config.json, requests.csv, algorithm)` always produces the same `output.csv`. Both are seeded with the same `seed`, so the two streams are separate objects but not statistically independent. Boarding times are drawn from the simulator's stream in event order, so two algorithms run on the same requests do not see the same boarding time for the same passenger (see [RESULTS.md](RESULTS.md), section 6).
4. **Separation of Physics, Simulation, and Presentation**: The simulation engine emits contract-exact discrete events (`output.csv`) and integer-floor `ElevatorState` snapshots; continuous sub-floor interpolation for the browser animation (`requestAnimationFrame`) lives only in the Web GUI layer.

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

    subgraph Hardware["Edge Microcontroller (ESP32)"]
        ESPHTTP["ESP32 WiFi REST Server (/init, /allocate, /state, /health)"]
        ESPCORE["C++ SmartDestinationDispatchAllocator"]
        MOCK["RunningESP32MockServer (PC Loopback Mode)"]
    end

    subgraph Presentation["CLI & Animated Web GUI"]
        CLI["main.py CLI (generate, simulate, benchmark, web, esp32-mock)"]
        API["FastAPI Backend (src/web/app.py)"]
        UI["Canvas/SVG Web App + Algorithm Race"]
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
    API <--> UI
```

---

## 3. Major Subsystems & Responsibilities

| Subsystem | Package / Path | Responsibility |
|---|---|---|
| **Contract & Validation** | `contracts/`, `src/models/`, `src/validation/` | Defines immutable domain models matching `$defs`, validates Draft 2020-12 JSON Schema (`additionalProperties: false`), enforces all 8 Section-13 semantic rules, and validates `requests.csv` / `output.csv`. |
| **Deterministic Request Generator** | `src/generator/` | Generates repeatable traffic streams (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`) using `SimulationConfig` + `seed`, filtering strictly to co-servable `(src, dst)` pairs and sorting by `(time_s, request_id)`. |
| **Physics Kinematics** | `src/physics/` | Computes exact travel durations (trapezoidal vs. triangular), minimum braking distances for mid-flight stops, and continuous position/velocity interpolation at any timestamp `t`. |
| **Discrete-Event Simulator** | `src/simulator/` | Advances simulation clock via an event priority queue (`REQUEST_ARRIVAL`, `ELEVATOR_ARRIVAL`, `DOOR_OPENED`, `DWELL_COMPLETE`, `DOOR_CLOSED`), enforces capacity/weight with Section-9 retries, emits `ElevatorState` updates, records `output.csv`, and computes KPIs. |
| **Allocation Algorithms** | `src/algorithms/` | Implements `AllocationAlgorithm` ABC with `FCFSAlgorithm`, `SCANAlgorithm`, and `SmartDestinationDispatchAlgorithm` (Minimum Marginal Cost Insertion + `BuildingMetadata` idle awareness). |
| **ESP32 Bridge & Firmware** | `src/esp32/`, `firmware/` | Bridges the PC simulator to an ESP32 over WiFi HTTP/JSON using exact `CONTRACT.md` payloads; includes a lightweight C++ `SmartDestinationDispatchAllocator` on ESP32 and a local Python loopback mock server for hardware-free E2E testing. |
| **Web Visualization GUI** | `src/web/` | FastAPI server + modern dark-themed HTML5 Canvas/SVG SPA providing animated car movement, sliding doors, passenger badges, playback controls, live KPIs, file upload/generation, ESP32 IP mode, `output.csv` download, and synchronized **Algorithm Race** mode. |
| **CLI & Benchmarks** | `main.py`, `docs/RESULTS.md` | Unified command-line entry point for generating traffic, simulating single runs, launching the Web GUI, running the ESP32 mock server, and executing multi-seed benchmark suites. |

---

## 4. Runtime Sequence Diagrams

### 4.1 Online Request Allocation & Closed-Loop State Sync

```mermaid
sequenceDiagram
    participant Sim as SimulationEngine
    participant Alg as AllocationAlgorithm (Local or ESP32)
    participant Car as ElevatorCar
    participant Log as MetricsCollector

    Sim->>Alg: initialize(SimulationConfig)
    Note over Sim,Alg: All elevators start stationary at initial_floor (t=0)

    loop For each chronological Request r at t = r.time_s
        Sim->>Alg: update_state(moving cars with int last_passed_floor)
        Sim->>Alg: allocate(Request)
        Alg->>Alg: Filter eligible cars (src, dst in floors) & evaluate cost
        Alg-->>Sim: Response(request_id, elevator_id)
        Sim->>Sim: Validate Rule #8 (elevator serves src & dst)
        Sim->>Log: record_assign(r, elevator_id)
        Sim->>Car: add_waiting_passenger(r)
        Car-->>Sim: Schedule movement / arrival events
        Sim->>Alg: update_state(assigned car ElevatorState)
    end

    Note over Car,Sim: Elevator reaches scheduled stop floor f
    Car-->>Sim: DOOR_OPENED at t_open = t_arr + door_open_s
    Sim->>Sim: _handle_door_opened (alight then board on Car at f)
    Sim->>Log: record_dropoff / record_pickup (t=t_open, floor=f)
    Sim->>Alg: update_state(ElevatorState with int floor, queue, persons, load_kg)
    alt Waiting passenger cannot fit (capacity/weight full)
        Sim->>Sim: Emit retry Request (base_id_retryK) queued at t_open
        Sim->>Alg: allocate(RetryRequest)
    end
```

### 4.2 PC Simulator to ESP32 WiFi Protocol Topology

```mermaid
flowchart LR
    subgraph PC["Host PC (Python Simulator / Web GUI)"]
        SIM["SimulationEngine"]
        ADAPTER["ESP32RemoteAlgorithm (httpx)"]
    end

    subgraph LAN["Local WiFi Network (HTTP/1.1 JSON)"]
        EP1["GET /health"]
        EP2["POST /init (SimulationConfig)"]
        EP3["POST /allocate (Request -> Response)"]
        EP4["POST /state (ElevatorState)"]
    end

    subgraph MCU["ESP32 Microcontroller (Arduino / PlatformIO C++)"]
        SRV["WebServer (Port 80)"]
        DD["SmartDestinationDispatchAllocator"]
        STATE["Shadow Elevator Array (RAM)"]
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
