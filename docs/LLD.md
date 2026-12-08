# Low-Level Design (LLD)

This document defines the concrete OOP abstractions, class hierarchies, public methods, typed parameters, state machines, and invariants for every module in the Smart Elevator Allocation System. It describes the code as submitted.

---

## 1. Domain Models & Validation (`src/models/`, `src/validation/`)

### 1.1 Class Diagram

```mermaid
classDiagram
    class FloorSet {
        +frozenset~int~ floors
        +bool is_range
        +int min_floor
        +int max_floor
        +from_raw(raw: dict | list) FloorSet
        +contains(floor: int) bool
        +is_subset_of(other: FloorSet) bool
        +sorted_floors() tuple~int, ...~
        +to_contract_raw() dict | list
    }

    class BoardingTimeConfig {
        +float mean
        +float std
        +float min
        +from_dict(data: dict) BoardingTimeConfig
        +to_dict() dict
    }

    class ElevatorConfig {
        +str id
        +FloorSet floors
        +int initial_floor
        +float max_weight_kg
        +int max_persons
        +float door_open_s
        +float door_close_s
        +float max_speed_floors_per_s
        +float acceleration_floors_per_s2
        +BoardingTimeConfig boarding_time_s
        +serves_trip(src: int, dst: int) bool
        +to_dict() dict
    }

    class BuildingMetadata {
        +Optional~str~ building_type
        +Optional~int~ lobby_floor
        +Optional~int~ occupants
        +Optional~str~ timezone
        +Optional~str~ notes
        +from_dict(data: dict) BuildingMetadata
        +to_dict() dict
    }

    class BuildingConfig {
        +str name
        +FloorSet floors
        +tuple~ElevatorConfig, ...~ elevators
        +Optional~str~ address
        +Optional~BuildingMetadata~ metadata
        +get_elevator(elevator_id: str) ElevatorConfig
        +eligible_elevators(src: int, dst: int) tuple~ElevatorConfig, ...~
        +to_dict() dict
    }

    class SimulationConfig {
        +int seed
        +BuildingConfig building
        +from_dict(data: dict) SimulationConfig
        +to_dict() dict
    }

    class Request {
        +str request_id
        +float time_s
        +int src
        +int dst
        +direction() int
        +to_dict() dict
    }

    class Response {
        +str request_id
        +str elevator_id
        +to_dict() dict
    }

    class ElevatorState {
        +str elevator_id
        +float time_s
        +int floor
        +tuple~int, ...~ queue
        +Optional~int~ persons
        +Optional~float~ load_kg
        +to_dict() dict
    }

    class OutputRow {
        +str request_id
        +float time_s
        +int src
        +int dst
        +str elevator_id
        +EventType event
        +int floor
        +to_dict() dict
        +to_csv_row() tuple
    }

    class ContractValidator {
        -SchemaValidator _schema_validator
        +validate_config_dict(data: dict) SimulationConfig
        +validate_config_file(path: Path) SimulationConfig
        +validate_request(data: dict, config: SimulationConfig) Request
        +validate_response(data: dict, request: Request, config: SimulationConfig) Response
        +validate_elevator_state(data: dict, config: SimulationConfig) ElevatorState
        +validate_output_row(data: dict, config: Optional~SimulationConfig~) OutputRow
        +validate_requests_csv(path: Path, config: SimulationConfig) list~Request~
        +validate_output_csv(path: Path, config: Optional~SimulationConfig~) list~OutputRow~
    }

    SimulationConfig *-- BuildingConfig
    BuildingConfig *-- FloorSet
    BuildingConfig *-- BuildingMetadata
    BuildingConfig *-- ElevatorConfig
    ElevatorConfig *-- FloorSet
    ElevatorConfig *-- BoardingTimeConfig
    ContractValidator ..> SimulationConfig : validates
    ContractValidator ..> Request : validates
    ContractValidator ..> Response : validates
    ContractValidator ..> ElevatorState : validates
    ContractValidator ..> OutputRow : validates
```

### 1.2 Key Public Methods & Invariants

- **`FloorSet`**:
  - `from_raw(raw: dict[str, int] | list[int]) -> FloorSet`: Parses either `{"min": int, "max": int}` (rejecting `max < min`, Rule #4) or a unique non-empty integer list (rejecting booleans and duplicates).
  - `contains(floor: int) -> bool`: O(1) membership test.
  - `is_subset_of(other: FloorSet) -> bool`: Enforces Rule #2 (`elevator.floors <= building.floors`).
- **`ContractValidator`**:
  - Enforces Draft 2020-12 JSON Schema (`additionalProperties: false` everywhere, strict non-boolean integer checks) followed by all **8 Section-13 semantic rules**:
    1. Unique elevator IDs (`Rule #1`)
    2. Every elevator's `floors` is a subset of `building.floors` (`Rule #2`)
    3. Every elevator's `initial_floor` is in its own `floors` (`Rule #3`)
    4. Floor ranges satisfy `max >= min` (`Rule #4`)
    5. `boarding_time_s.min <= boarding_time_s.mean` (`Rule #5`)
    6. Request `src != dst` and at least one elevator serves both `src` and `dst` (`Rule #6`)
    7. `metadata.lobby_floor` (when present) is in `building.floors` (`Rule #7`)
    8. Assigned elevator in `Response` serves both `src` and `dst` (`Rule #8`)

---

## 2. Physics & Discrete-Event Simulator (`src/physics/`, `src/simulator/`)

### 2.1 Class Diagram

```mermaid
classDiagram
    class KinematicsEngine {
        +critical_distance(max_speed: float, acceleration: float) float
        +travel_time(distance_floors: float, max_speed: float, acceleration: float) float
        +braking_distance(current_speed: float, acceleration: float) float
        +can_stop_at_floor(current_pos: float, target_floor: int, velocity: float, acceleration: float) bool
        +sample_motion(start_floor: float, end_floor: float, elapsed_s: float, max_speed: float, acceleration: float) MotionSample
    }

    class MotionSample {
        +float position_floor
        +float velocity_floors_per_s
        +int last_passed_floor
    }

    class ElevatorCar {
        +ElevatorConfig config
        +ElevatorStatus status
        +int current_floor
        +list~int~ stop_queue
        +list~PassengerRecord~ onboard
        +dict~int, list~PassengerRecord~~ waiting_by_floor
        +can_board(extra_persons: int, extra_weight_kg: float) bool
        +load_kg() float
        +to_elevator_state(time_s: float) ElevatorState
    }

    class SimulationEngine {
        -SimulationConfig _config
        -ElevatorAllocatorProtocol _allocator
        -ContractValidator _validator
        +run(requests: list~Request~) SimulationResult
    }

    class MetricsCollector {
        +list~OutputRow~ output_rows
        +record_assign(request: Request, elevator_id: str) None
        +record_pickup(request: Request, elevator_id: str, door_open_time_s: float) None
        +record_dropoff(request: Request, elevator_id: str, door_open_time_s: float) None
        +record_overflow_retry(root_request_id: str, retry_request_id: str) None
        +request_metrics() list~RequestMetrics~
        +compute_summary(elevator_metrics: tuple~ElevatorMetrics~, simulation_end_time_s: float) SimulationSummary
        +export_output_csv(path: Path) None
    }

    class SimulationResult {
        +tuple~OutputRow~ output_rows
        +SimulationSummary summary
        +tuple~AnimationSegment~ trace_segments
        +tuple~ElevatorState~ state_history
        +str output_csv_text
    }

    SimulationEngine *-- KinematicsEngine
    SimulationEngine *-- MetricsCollector
    SimulationEngine o-- ElevatorCar
    KinematicsEngine --> MotionSample
    SimulationEngine --> SimulationResult
```

### 2.2 `ElevatorCar` Finite State Machine

```mermaid
stateDiagram-v2
    [*] --> IDLE : t=0 at initial_floor (doors closed)
    IDLE --> DOOR_OPENING : Request assigned at current_floor
    IDLE --> MOVING : Request assigned at different floor
    MOVING --> DOOR_OPENING : Arrives at queue[0] (velocity = 0)
    DOOR_OPENING --> BOARDING_ALIGHTING : +door_open_s (log PICKUP/DROPOFF at t_open)
    BOARDING_ALIGHTING --> DOOR_CLOSING : All alighting & boarding draws finish
    DOOR_CLOSING --> MOVING : +door_close_s and stop_queue non-empty
    DOOR_CLOSING --> IDLE : +door_close_s and stop_queue empty
```

### 2.3 Key Simulator Public Methods & Determinism Rules

- **`KinematicsEngine`**:
  - `travel_time(distance_floors: float, max_speed: float, acceleration: float) -> float`: Exact trapezoidal ($d \ge v_{\max}^2 / a$) vs. triangular ($0 < d < v_{\max}^2 / a$) formula.
  - `sample_motion(...) -> MotionSample`: Used both to compute integer `last_passed_floor` for mid-flight `ElevatorState` snapshots (`Section 8`) and to generate smooth kinematic interpolation segments for the Web GUI.
- **`SimulationEngine.run(requests: list[Request]) -> SimulationResult`**:
  - Initializes a dedicated `random.Random(config.seed)` exclusively for boarding/alighting draws (`max(min, rng.gauss(mean, std))`).
  - Validates every incoming `Request` (Rule #6) and every returned `Response` (Rule #8).
  - Processes events chronologically using a deterministic `(time_s, priority, sequence_id)` min-heap.
  - At `DOOR_OPENED` (`t_open = arrival_time + door_open_s`): alights all onboard passengers targeting `floor`, then boards waiting passengers ordered by `(time_s, request_id)` while capacity (`max_persons`, `max_weight_kg`) allows; logs all `DROPOFF` and `PICKUP` rows at `t_open`; emits deterministic retry requests (`<base_id>_retry<k>`) up to `MAX_OVERFLOW_RETRIES` for any waiting passenger left behind due to a full car.
  - Emits `ElevatorState` (with strictly `int` `floor`) to the active `AllocationAlgorithm` after state transitions.

---

## 3. Request Generator (`src/generator/`)

| Class | Public Methods | Parameters & Return Types |
|---|---|---|
| `TrafficProfile` (`Enum`) | Values: `MORNING_UP_PEAK`, `EVENING_DOWN_PEAK`, `MIXED`, `STRESS_TEST` | Maps profile names in `src/constants.py`. |
| `RequestGenerator` | `__init__(config: SimulationConfig, seed: Optional[int] = None)` | Uses `seed` if provided else `config.seed` in an isolated `random.Random` instance. |
| | `generate(count: int, duration_s: float, profile: TrafficProfile) -> list[Request]` | Samples only co-servable `(src, dst)` pairs (`src != dst`), biases toward `metadata.lobby_floor` per profile, and sorts ascending by `(time_s, request_id)`. |
| | `write_requests_csv(requests: list[Request], path: Path) -> None` | Exports UTF-8 CSV with exact header `request_id,time_s,src,dst` and `.` decimal formatting. |
| | `read_requests_csv(path: Path, config: SimulationConfig) -> list[Request]` | Reads and validates a `requests.csv` file via `ContractValidator`. |

---

## 4. Allocation Algorithms & ESP32 Adapter (`src/algorithms/`, `src/esp32/`, `firmware/`)

### 4.1 Strategy Pattern Class Diagram

```mermaid
classDiagram
    class AllocationAlgorithm {
        <<abstract>>
        +str name
        +initialize(config: SimulationConfig) None
        +allocate(request: Request) Response
        +update_state(state: ElevatorState) None
    }

    class ShadowElevator {
        +ElevatorConfig config
        +int current_floor
        +float available_time_s
        +int direction
        +list~int~ stop_queue
        +int onboard_persons
        +float onboard_load_kg
        +list~ShadowPassenger~ active_passengers
        +sync_from_state(state: ElevatorState) None
    }

    class FCFSAlgorithm {
        +initialize(config: SimulationConfig) None
        +allocate(request: Request) Response
        +update_state(state: ElevatorState) None
    }

    class SCANAlgorithm {
        +initialize(config: SimulationConfig) None
        +allocate(request: Request) Response
        +update_state(state: ElevatorState) None
    }

    class SmartDestinationDispatchAlgorithm {
        -dict~str, int~ _exclusive_floor_counts
        -Optional~int~ _lobby_floor
        -Optional~str~ _building_type
        -bool _use_heuristic_adjustments
        +initialize(config: SimulationConfig) None
        +allocate(request: Request) Response
        +update_state(state: ElevatorState) None
        +evaluate_candidate(shadow: ShadowElevator, request: Request, eligible_count: int) InsertionEvaluation
        -_simulate_rollout(shadow: ShadowElevator, passengers: list, request_time_s: float) RolloutOutcome
    }

    class ESP32RemoteAlgorithm {
        -str _base_url
        -float _timeout_s
        -httpx.Client _client
        +health_check() dict
        +initialize(config: SimulationConfig) None
        +allocate(request: Request) Response
        +update_state(state: ElevatorState) None
    }

    class AlgorithmFactory {
        +create(algorithm_name: str, esp32_url: Optional~str~) AllocationAlgorithm
        +list_available() tuple~str, ...~
    }

    AllocationAlgorithm <|-- FCFSAlgorithm
    AllocationAlgorithm <|-- SCANAlgorithm
    AllocationAlgorithm <|-- SmartDestinationDispatchAlgorithm
    AllocationAlgorithm <|-- ESP32RemoteAlgorithm
    SmartDestinationDispatchAlgorithm o-- ShadowElevator
    FCFSAlgorithm o-- ShadowElevator
    SCANAlgorithm o-- ShadowElevator
    AlgorithmFactory ..> AllocationAlgorithm : creates
```

### 4.2 Algorithm Behavior Specification

1. **`FCFSAlgorithm`**: Filters to eligible cars (`src, dst in floors`) with available capacity; appends `[src, dst]` to the tail of each candidate's FIFO queue and picks the car completing `dst` earliest (or earliest available if saturated).
2. **`SCANAlgorithm`**: Filters to eligible cars; maintains a monotonic up/down sweep direction (`DIRECTION_UP` / `DIRECTION_DOWN`) and selects the car with the smallest directional sweep distance / arrival estimate to `src`, prioritizing cars already moving toward `src` in the same direction.
3. **`SmartDestinationDispatchAlgorithm`**:
   - Filters strictly to eligible cars (`src, dst in floors`).
   - Checks projected peak capacity (`persons <= max_persons` and `load_kg <= max_weight_kg`) along every candidate directional stop insertion where `src` precedes `dst`.
   - Computes the **Marginal Cost** = `new_passenger_total_journey_time + sum(existing_passengers_dropoff_delay) + overflow_penalty + heuristic_adjustment` by simulating each car's LOOK route with `KinematicsEngine`, `door_open_s`, `door_close_s`, and `boarding_time_s.mean`.
   - Grouping happens through the cost itself: a car that already stops at `src` or `dst` needs no extra stop. `heuristic_adjustment` adds small bonuses and penalties (shared/adjacent destination, zone exclusivity, idle-lobby bias from `BuildingMetadata`). `SmartDestinationDispatchAlgorithm(use_heuristic_adjustments=False)` turns them off; the benchmark uses this as the `smart_dd_pure` ablation.
   - Synchronizes shadow car state whenever `update_state(ElevatorState)` arrives.
4. **`ESP32RemoteAlgorithm` & `RunningESP32MockServer`**:
   - Serializes exact `CONTRACT.md` JSON payloads (zero extra keys) to `POST /init`, `POST /allocate`, `POST /state`, and `GET /health`.
   - `RunningESP32MockServer` (via `create_esp32_mock_app`) runs a local HTTP server backed by `SmartDestinationDispatchAlgorithm` so the full network serialization/deserialization path is exercised deterministically even without physical hardware connected.
5. **ESP32 C++ Firmware (`firmware/`)**:
   - `include/models.h`: Compact fixed-capacity C++ structs (`ElevatorSpec`, `ShadowElevator`, `RequestMsg`, `ResponseMsg`, `ElevatorStateMsg`) tailored for ESP32 SRAM.
   - `include/kinematics.h`: Inline `float travelTime(float distance_floors, float max_speed, float acceleration)` matching Python's exact trapezoidal/triangular formula.
   - `include/smart_dd.h` & `src/smart_dd.cpp`: `SmartDestinationDispatchAllocator` implementing the identical marginal-cost directional insertion algorithm in C++; allocated once on the heap during `setup()` with reusable scratch buffers (avoiding both `dram0_0_seg` static `.bss` overflow and Arduino `loopTask` stack overflow, with zero per-request heap fragmentation).
   - `src/main.cpp`: WiFi connection, Serial IP & live `[ESP32] INIT` / `[ESP32] ALLOC ... (X us)` telemetry via `micros()`, and `WebServer` routes (`GET /health`, `POST /init`, `POST /allocate`, `POST /state`) using `ArduinoJson` with strict contract input validation.

---

## 5. Web Visualization Backend & Frontend (`src/web/`)

### 5.1 FastAPI Endpoints (`src/web/app.py`)

| Method & Route | Input | Output | Purpose |
|---|---|---|---|
| `GET /` | None | `index.html` | Serves the interactive single-page Web GUI. |
| `GET /api/health` | None | JSON health & algorithm list | Backend readiness check. |
| `GET /api/presets` | None | JSON list of built-in validated configs | Loads `example.config.json` & preset buildings. |
| `POST /api/validate-config` | `SimulationConfig` JSON payload | Validation status + building summary | Live contract validation feedback. |
| `POST /api/upload-config` | Uploaded `config.json` multipart file | Validated config + building summary | Custom building JSON upload & validation. |
| `POST /api/upload-requests` | Uploaded `requests.csv` + active `config_json` | Validated requests + CSV text | Custom `requests.csv` upload & Rule #6 validation. |
| `POST /api/generate-requests` | `config`, `profile`, `count`, `duration_s`, `seed` | Sorted requests + downloadable `requests.csv` | Deterministic on-demand traffic generation. |
| `POST /api/simulate` | `config`, `requests`, `algorithm`, optional `esp32_url` | `output_rows`, `summary` KPIs, kinematic `trace_segments`, `output_csv` | Single-algorithm simulation run. |
| `POST /api/race` | `config`, `requests`, `algorithms` (`["fcfs","scan","smart_dd"]`) | Synchronized multi-algorithm results & comparative KPIs | Powers side-by-side **Algorithm Race** mode. |
| `POST /api/export-csv` | `output_rows` | `text/csv` attachment (`output.csv`) | Exact `CONTRACT.md` Section-12 CSV download. |

### 5.2 Frontend Modular JS Architecture (`src/web/static/js/`)
- `playback.js` (`PlaybackController`): Manages simulation clock `t`, `requestAnimationFrame` 60 FPS loop, Play/Pause, speed multiplier (`0.5x–20x`), timeline scrubber, and kinematic sub-floor position + door-opening-fraction easing from `trace_segments`.
- `renderer.js` (`BuildingRenderer`): Draws multi-shaft building elevation, floor labels, elevator cabins with smooth easing, animated sliding doors, cabin load gauges, and waiting/riding/exiting passengers with destination floor badges.
- `app.js` (`DashboardApp`): Coordinates single-run and synchronized 3-column **Algorithm Race** views, live KPI cards, step-by-step event log, config/CSV uploaders, inline sidebar traffic generator, ESP32 base URL configuration, and `output.csv` export.
