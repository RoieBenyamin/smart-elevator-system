# Low-Level Design (LLD)

This document defines the concrete OOP abstractions, class hierarchies, public methods, typed parameters, state machines, and invariants for every module in the Smart Elevator Allocation System. Every class, property, method, and endpoint matches the codebase 1-to-1.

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
        +from_dict(data: dict) ElevatorConfig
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
        +from_dict(data: dict) BuildingConfig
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
        +from_dict(data: dict) Request
        +direction() int
        +to_dict() dict
        +to_csv_row() tuple
    }

    class Response {
        +str request_id
        +str elevator_id
        +from_dict(data: dict) Response
        +to_dict() dict
    }

    class ElevatorState {
        +str elevator_id
        +float time_s
        +int floor
        +tuple~int, ...~ queue
        +Optional~int~ persons
        +Optional~float~ load_kg
        +from_dict(data: dict) ElevatorState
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
        +from_dict(data: dict) OutputRow
        +to_dict() dict
        +to_csv_row() tuple
    }

    class SchemaValidator {
        -dict _root_schema
        -Registry _registry
        +validate(payload: dict, definition_name: str) None
    }

    class ContractValidationError {
        +str message
    }

    class SemanticRuleError {
        +int rule_number
        +str message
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
    ContractValidationError <|-- SemanticRuleError
    ContractValidator *-- SchemaValidator
    ContractValidator ..> ContractValidationError : raises
    ContractValidator ..> SimulationConfig : validates
    ContractValidator ..> Request : validates
    ContractValidator ..> Response : validates
    ContractValidator ..> ElevatorState : validates
    ContractValidator ..> OutputRow : validates
```

### 1.2 Key Public Methods & Invariants

- **`FloorSet`** (`src/models/floor_set.py`):
  - `from_raw(raw: dict[str, int] | list[int]) -> FloorSet`: Parses either `{"min": int, "max": int}` (rejecting `max < min`, Rule #4) or a unique non-empty integer list (rejecting booleans, floats, and duplicates).
  - `contains(floor: int) -> bool`: O(1) membership test.
  - `is_subset_of(other: FloorSet) -> bool`: Enforces Rule #2 (`elevator.floors <= building.floors`).
- **`SchemaValidator` & `ContractValidator`** (`src/validation/`):
  - `SchemaValidator` uses `StrictDraft202012Validator` with a custom `TypeChecker` that enforces strict Python `int` (rejecting booleans AND whole-number floats such as `42.0` or `0.0`) alongside `additionalProperties: false` across all 10 schema `$defs`.
  - `ContractValidator` reads UTF-8 BOM-safe files (`utf-8-sig`), rejects non-standard numeric formatting (such as underscore literals `1_0.5`), validates full per-`request_id` lifecycles in `output.csv` (`{ASSIGN}` or `{ASSIGN, PICKUP, DROPOFF}` with chronological ordering and consistent `(src, dst, elevator_id)`), and enforces all **8 Section-13 semantic rules**:
    1. Unique elevator IDs (`Rule #1`)
    2. Every elevator's `floors` is a subset of `building.floors` (`Rule #2`)
    3. Every elevator's `initial_floor` is in its own `floors` (`Rule #3`)
    4. Floor ranges satisfy `max >= min` (`Rule #4`)
    5. `boarding_time_s.min <= boarding_time_s.mean` (`Rule #5`)
    6. Request `src != dst` and at least one elevator serves both `src` and `dst` (`Rule #6`)
    7. `metadata.lobby_floor` (when present) is in `building.floors` (`Rule #7`)
    8. Assigned elevator in `Response` serves both `src` and `dst` (`Rule #8`)
- **Metrics Models** (`src/models/metrics.py`):
  - `RequestMetrics`: Per-passenger `assign_time_s`, `pickup_time_s`, `dropoff_time_s`, and properties `waiting_time_s`, `ride_time_s`, `total_journey_time_s`.
  - `ElevatorMetrics`: Per-car `served_passengers`, `total_stops`, `total_floors_traveled`, `peak_persons`.
  - `SimulationSummary`: Aggregates `avg_*`, `median_*`, `p95_*`, and `max_*` for waiting, ride, and total times plus `overflow_requeues` and `elevator_metrics`.

---

## 2. Physics, Discrete-Event Simulator & Benchmarks (`src/physics/`, `src/simulator/`)

### 2.1 Class Diagram

```mermaid
classDiagram
    class KinematicsEngine {
        +critical_distance(max_speed: float, acceleration: float) float
        +travel_time(distance_floors: float, max_speed: float, acceleration: float) float
        +travel_time_from_velocity(distance_floors: float, initial_speed: float, max_speed: float, acceleration: float) float
        +braking_distance(current_speed: float, acceleration: float) float
        +can_stop_at_floor(current_pos: float, target_floor: int, velocity: float, acceleration: float) bool
        +sample_motion(start_floor: float, end_floor: float, elapsed_s: float, max_speed: float, acceleration: float, initial_speed: float) MotionSample
    }

    class MotionSample {
        +float position_floor
        +float velocity_floors_per_s
        +int last_passed_floor
    }

    class SimEvent {
        +float time_s
        +int priority
        +int seq_id
        +SimEventType event_type
        +Optional~str~ elevator_id
        +Optional~PassengerRecord~ passenger
        +int version
    }

    class EventQueue {
        -list~SimEvent~ _heap
        -int _next_seq
        +push(time_s: float, event_type: SimEventType, elevator_id: Optional~str~, version: int, payload: Any) SimEvent
        +pop() SimEvent
        +peek() Optional~SimEvent~
    }

    class ElevatorCar {
        +ElevatorConfig config
        +ElevatorStatus status
        +int current_floor
        +int direction
        +list~int~ stop_queue
        +list~PassengerRecord~ onboard
        +dict~int, list~PassengerRecord~~ waiting_by_floor
        +int persons
        +float load_kg
        +can_board(extra_persons: int, extra_weight_kg: float) bool
        +door_open_ratio_at(time_s: float) float
        +add_waiting_passenger(record: PassengerRecord) None
        +rebuild_stop_queue(time_s: float, defer_current_floor: bool) list~int~
        +start_leg(time_s: float, target_floor: int, start_pos: Optional~float~, initial_speed: float) float
        +finish_leg_arrival() AnimationSegment
        +sample_at(time_s: float) MotionSample
        +to_elevator_state(time_s: float) ElevatorState
        +to_metrics() ElevatorMetrics
    }

    class AnimationSegment {
        +str elevator_id
        +float start_time_s
        +float end_time_s
        +float start_floor
        +float end_floor
        +float initial_speed_floors_per_s
        +float final_speed_floors_per_s
        +ElevatorStatus status
        +int persons
        +float load_kg
        +tuple~int, ...~ onboard_destinations
        +to_dict() dict
    }

    class SimulationEngine {
        -SimulationConfig _config
        -ElevatorAllocatorProtocol _allocator
        -ContractValidator _validator
        -Optional~_SimulationContext~ _live_ctx
        +float current_time_s
        +Optional~float~ next_event_time_s
        +initialize_live(requests: list~Request~) None
        +step_until(target_time_s: float) list~OutputRow~
        +inject_request(src: int, dst: int, request_id: Optional~str~) Request
        +drain_new_output_rows() list~OutputRow~
        +get_live_snapshot() dict
        +is_finished() bool
        +finalize_live() SimulationResult
        +run(requests: list~Request~) SimulationResult
    }

    class MetricsCollector {
        +list~OutputRow~ output_rows
        +record_assign(request: Request, elevator_id: str) None
        +record_pickup(request: Request, elevator_id: str, door_open_time_s: float) None
        +record_dropoff(request: Request, elevator_id: str, door_open_time_s: float) None
        +record_overflow_retry(root_request_id: str, retry_request_id: str) None
        +request_metrics() list~RequestMetrics~
        +compute_summary(elevator_metrics: tuple~ElevatorMetrics~, simulation_end_time_s: Optional~float~) SimulationSummary
        +export_output_csv(path: Path, config: Optional~SimulationConfig~, validate: bool) None
    }

    class SimulationResult {
        +tuple~OutputRow~ output_rows
        +SimulationSummary summary
        +tuple~AnimationSegment~ trace_segments
        +tuple~ElevatorState~ state_history
        +str output_csv_text
    }

    class BenchmarkRunner {
        -tuple~int, ...~ _seeds
        -int _request_count
        -float _duration_s
        +run_all(profiles: tuple~TrafficProfile, ...~) list~BenchmarkScenarioResult~
        +format_markdown_table(results: list~BenchmarkScenarioResult~) str
    }

    SimulationEngine ..> KinematicsEngine : computes travel
    SimulationEngine *-- EventQueue
    SimulationEngine *-- MetricsCollector
    SimulationEngine o-- ElevatorCar
    EventQueue o-- SimEvent
    ElevatorCar --> AnimationSegment
    KinematicsEngine --> MotionSample
    SimulationEngine --> SimulationResult
    BenchmarkRunner ..> SimulationEngine : runs paired seeds
```

### 2.2 `ElevatorCar` Finite State Machine

```mermaid
stateDiagram-v2
    [*] --> IDLE : t=0 at initial_floor (doors closed)
    IDLE --> DOOR_OPENING : Request assigned at current_floor
    IDLE --> MOVING : Request assigned at different floor
    MOVING --> MOVING : Mid-flight safe diversion (remaining >= d_brake)
    MOVING --> DOOR_OPENING : Arrives at queue[0] (velocity = 0)
    DOOR_OPENING --> BOARDING_ALIGHTING : +door_open_s (log PICKUP/DROPOFF at t_open)
    BOARDING_ALIGHTING --> BOARDING_ALIGHTING : Late-arriving passenger boards open doors
    BOARDING_ALIGHTING --> DOOR_CLOSING : All alighting & boarding draws finish
    DOOR_CLOSING --> DOOR_OPENING : +door_close_s and next stop is current_floor
    DOOR_CLOSING --> MOVING : +door_close_s and stop_queue[0] != current_floor
    DOOR_CLOSING --> IDLE : +door_close_s and stop_queue empty
```

### 2.3 Key Simulator Public Methods & Determinism Rules

- **`KinematicsEngine`**:
  - `travel_time(distance_floors: float, max_speed: float, acceleration: float) -> float`: Exact trapezoidal ($d \ge v_{\max}^2 / a$) vs. triangular ($0 < d < v_{\max}^2 / a$) formula with strict `math.isfinite` and non-negative guards.
  - `travel_time_from_velocity(...) -> float`: Exact travel time when diverting mid-flight from non-zero `initial_speed` (rejecting physically impossible braking distances).
  - `sample_motion(..., initial_speed: float = 0.0) -> MotionSample`: Computes integer `last_passed_floor` for mid-flight `ElevatorState` snapshots (`Section 8`) and smooth kinematic interpolation parameters for the Web GUI.
- **`SimulationEngine` (Batch & Live Incremental API)**:
  - `initialize_live(requests)` seeds an isolated `random.Random(config.seed)`, validates every incoming `Request` (Rule #6), initializes `allocator.initialize(config)`, and enqueues `REQUEST_ARRIVAL` events without calling `allocate()` early.
  - `step_until(target_time_s)` pops and dispatches every `SimEvent` with `event.time_s <= target_time_s + FLOAT_TOLERANCE` in `(time_s, priority, seq_id)` order, returning only newly emitted `OutputRow` deltas.
  - `inject_request(src, dst)` validates Rule #6, assigns a unique `LIVE_<N>` ID at `current_time_s`, and immediately invokes `allocator.allocate()` (including physical ESP32-S3 HTTP dispatch).
  - `get_live_snapshot()` samples continuous car kinematics (`sample_at`), sliding door ratio (`door_open_ratio_at`), waiting/riding/exiting passengers, live KPIs, and optional `esp32_rtt_ms`.
  - `finalize_live()` builds the immutable `SimulationResult`, and `run(requests)` delegates directly to `initialize_live()` + event-queue drain + `finalize_live()` so batch and live modes are 100% mathematically identical.

---

## 3. Request Generator (`src/generator/`)

| Class | Public Methods | Parameters & Return Types |
|---|---|---|
| `TrafficProfile` (`Enum`) | Values: `MORNING_UP_PEAK`, `EVENING_DOWN_PEAK`, `MIXED`, `STRESS_TEST` | Maps profile names in `src/constants.py`. |
| `RequestGenerator` | `__init__(config: SimulationConfig, seed: Optional[int] = None)` | Validates strict integer `seed` (defaults to `config.seed`), precomputes co-servable `(src, dst)` pairs and directional lobby pools. |
| | `generate(count: int, duration_s: float, profile: TrafficProfile) -> list[Request]` | Samples only co-servable `(src, dst)` pairs (`src != dst`), biases toward `metadata.lobby_floor` and `building_type` (`office`, `residential`, `hotel`, `hospital`, `mixed`), and sorts ascending by `(time_s, request_id)`. |
| | `write_requests_csv(requests: list[Request], path: Path) -> None` | Exports UTF-8 CSV (`\n` line endings) with exact header `request_id,time_s,src,dst` and `.` decimal formatting. |
| | `read_requests_csv(path: Path, config: SimulationConfig) -> list[Request]` | Reads and validates a `requests.csv` file via `ContractValidator`. |

---

## 4. Allocation Algorithms & ESP32 Adapter (`src/algorithms/`, `src/esp32/`, `firmware/`)

### 4.1 Strategy Pattern & Adapter Class Diagram

```mermaid
classDiagram
    class AllocationAlgorithm {
        <<abstract>>
        +str name
        +initialize(config: SimulationConfig) None
        +allocate(request: Request) Response
        +update_state(state: ElevatorState) None
        +close() None
    }

    class ShadowElevator {
        +ElevatorConfig config
        +int current_floor
        +float last_update_time_s
        +int direction
        +list~int~ stop_queue
        +int onboard_persons
        +float onboard_load_kg
        +bool departed_floor
        +list~ShadowPassenger~ active_passengers
        +has_capacity_for_additional(extra_persons: int, extra_weight_kg: float) bool
        +register_assignment(request: Request) None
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

    class ESP32Protocol {
        +serialize_init(config: SimulationConfig) dict
        +serialize_request(request: Request, config: SimulationConfig) dict
        +serialize_state(state: ElevatorState, config: SimulationConfig) dict
        +parse_response(data: dict, request: Request, config: SimulationConfig) Response
    }

    class ESP32TransportError {
        +str message
    }

    class ESP32RemoteAlgorithm {
        -str _base_url
        -float _timeout_s
        -int _max_retries
        -Optional~float~ _last_allocate_rtt_ms
        -httpx.Client _client
        +Optional~float~ last_allocate_rtt_ms
        +health_check() dict
        +initialize(config: SimulationConfig) None
        +allocate(request: Request) Response
        +update_state(state: ElevatorState) None
        +close() None
    }

    class RunningESP32MockServer {
        +str host
        +int port
        +str base_url
        +stop() None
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
    ESP32RemoteAlgorithm ..> ESP32Protocol : serializes
    ESP32RemoteAlgorithm ..> ESP32TransportError : raises
    ESP32RemoteAlgorithm ..> RunningESP32MockServer : connects in loopback
    AlgorithmFactory ..> AllocationAlgorithm : creates
```

### 4.2 Algorithm Behavior Specification

1. **`FCFSAlgorithm`**: Filters to eligible cars (`src, dst in floors`) with available capacity; estimates completion ETA at the tail of each candidate's FIFO queue with `FLOAT_TOLERANCE` tie-breaking.
2. **`SCANAlgorithm`**: Filters to eligible cars; computes deduplicated monotonic sweep distance and intermediate stop count along `DIRECTION_UP` / `DIRECTION_DOWN` without double-counting stops on return legs, selecting the car minimizing pickup ETA.
3. **`SmartDestinationDispatchAlgorithm`**:
   - Filters strictly to eligible cars (`src, dst in floors`).
   - Runs baseline and candidate LOOK rollouts starting from `max(request.time_s, shadow.last_update_time_s)`, honoring `shadow.departed_floor` so a moving or door-closing car does not hallucinate an instant stop at the floor it just left, tracking untracked sensor riders across `shadow.stop_queue`, and enforcing both `max_persons` and `max_weight_kg`.
   - Computes **Marginal Cost** = `new_passenger_total_journey_time + sum(existing_passengers_dropoff_delay) + overflow_penalty + heuristic_adjustment`. Passing `use_heuristic_adjustments=False` (registered in `AlgorithmFactory` as `smart_dd_pure`) disables heuristic bonuses for ablation testing.
   - Reconciles passenger states via two-pass `ShadowElevator._reconcile_passengers` (preserving `DOOR_CLOSING` waiters within `door_open_s + door_close_s` and verifying `boarded_count < onboard_persons` before confirming boarding).
4. **`ESP32RemoteAlgorithm`, `ESP32Protocol` & `RunningESP32MockServer`**:
   - `ESP32Protocol` serializes exact `CONTRACT.md` JSON payloads (zero extra keys) to `POST /init`, `POST /allocate`, `POST /state`, and `GET /health`.
   - `ESP32RemoteAlgorithm` supports context-manager lifecycle (`__enter__`/`__exit__`/`close()`), retries idempotent calls, never retries non-idempotent `POST /allocate`, and raises `ESP32TransportError` on transport/HTTP/schema/Rule #8 errors.
   - `RunningESP32MockServer` (backed by `_MockESP32StateHolder` in `create_esp32_mock_app`) runs a local HTTP server exercising the full serialization/deserialization path deterministically without hardware.
5. **ESP32-S3 C++ Firmware (`firmware/`)**:
   - `platformio.ini`: Defaults to `esp32s3` (`board = esp32-s3-devkitc-1`, `4MB` `dio` Flash, `default.csv` partitions, Native USB CDC `-DARDUINO_USB_MODE=1` / `-DARDUINO_USB_CDC_ON_BOOT=1`, `monitor_rts = 0` / `monitor_dtr = 0`, `monitor_echo = yes`, `monitor_eol = LF`, `monitor_filters = send_on_enter`) with optional `esp32dev` fallback.
   - `include/config.h` & `include/secrets.h.example` (gitignored `secrets.h`): Hardware, Wi-Fi retry/boot-settle timing constants (`BOOT_SETTLE_DELAY_MS = 2000`, `WIFI_BOOT_MAX_ROUNDS = 3`, `WIFI_AUTO_RETRY_INTERVAL_MS = 10000`), `MAX_HTTP_BODY_BYTES = 16384`, `LOOP_TASK_STACK_BYTES = 16384`, and safe WiFi credential injection.
   - `include/models.h`: Compact fixed-capacity C++ structs (`ElevatorSpec`, `ShadowElevator` with `departed_floor`, `RequestMsg`, `ResponseMsg`, `ElevatorStateMsg`).
   - `include/kinematics.h`: Inline `float travelTime(float distance_floors, float max_speed, float acceleration)` matching Python's exact trapezoidal/triangular formula.
   - `include/smart_dd.h` & `src/smart_dd.cpp`: `SmartDestinationDispatchAllocator` mirroring Python's exact LOOK rollout, `departed_floor`, two-pass reconciliation, and `FLOAT_TOLERANCE` tie-breaking; allocated once on the heap in `setup()` (~68 KB) with zero per-request heap fragmentation.
   - `src/main.cpp`: `SET_LOOP_TASK_STACK_SIZE(LOOP_TASK_STACK_BYTES)`, resilient Wi-Fi bring-up (`WIFI_POWER_8_5dBm`, 3 boot auto-connect rounds, non-blocking 10 s background reconnect), interactive Serial Monitor commands (`IP`, `WIFI`, `TEST`), live `[ESP32-S3] INIT`, `[ESP32-S3] ALLOC ... (X us)`, and `[ESP32-S3] STATE` Serial logs, JSON 404 handler, and `WebServer` routes (`GET /health`, `POST /init`, `POST /allocate`, `POST /state`) with strict type/range/Rule #1–#7 validation.

---

## 5. Live WebSocket & REST Visualization Backend & Frontend (`src/web/`)

### 5.1 Live WebSocket Endpoints (`src/web/live_session.py`, `src/web/app.py`)

| Protocol & Route | Client -> Server Messages | Server -> Client Messages | Purpose |
|---|---|---|---|
| `WS /ws/simulate` | `start` (`config`, `requests`, `algorithm`, `esp32_url`, `speed`), `pause`, `resume`, `stop`, `set_speed`, `inject_request` (`src`, `dst`) | `started`, 25 Hz `frame` (`sim_time_s`, `cars`, `waiting_by_floor`, `exiting_by_floor`, `new_events`, `kpis`, `esp32_rtt_ms`, `paused`, `speed`), `injected`, `completed` (full `result` for CSV export), `error` | True live real-time single simulation via `LiveSingleSession` (worker-thread `step_until` & live ESP32-S3 HTTP dispatch). |
| `WS /ws/race` | `start` (`config`, `requests`, `algorithms`, `speed`), `pause`, `resume`, `stop`, `set_speed` | `started`, 25 Hz `race_frame` (`sim_time_s`, `runs`, live `leaderboard`), `race_completed`, `error` | Lockstep 3-way real-time live Algorithm Race (`FCFS` vs `SCAN` vs `Smart DD`) via `LiveRaceSession`. |

### 5.2 FastAPI REST Endpoints (`src/web/app.py` via `_WebAPIController`)

| Method & Route | Input | Output | Purpose |
|---|---|---|---|
| `GET /` | None | `index.html` | Serves the interactive single-page Live Web GUI. |
| `GET /api/health` | None | JSON health, algorithms & profiles | Backend readiness check. |
| `GET /api/presets` | None | JSON list of built-in validated configs | Loads `office_4car`, `ariel_tower`, and `skyline_zoned`. |
| `POST /api/validate-config` | `{"config": SimulationConfig}` JSON wrapper | Validation status + building summary | Live contract validation feedback. |
| `POST /api/upload-config` | Uploaded `config.json` multipart file (<= 5 MB) | Validated config + building summary | Custom building JSON upload & validation (BOM-safe). |
| `POST /api/upload-requests` | Uploaded `requests.csv` (<= 5 MB) + `config_json` form field | Validated requests + CSV text | Custom `requests.csv` upload & Rule #6 validation (BOM-safe). |
| `POST /api/generate-requests` | `config`, `profile`, `count` (1..2000), `duration_s` (0..86400), `seed` | Sorted requests + downloadable `requests.csv` | Deterministic on-demand traffic generation. |
| `POST /api/simulate` | `config`, `requests` (<= 5000), `algorithm`, optional `esp32_url` | `output_rows`, `summary` KPIs, kinematic `trace_segments`, `output_csv` | Batch REST simulation endpoint (`ESP32TransportError` -> HTTP `502`, local `RuntimeError` -> HTTP `422`). |
| `POST /api/race` | `config`, `requests` (<= 5000), `algorithms` (`["fcfs","scan","smart_dd"]`) | Synchronized runs & leaderboard (`avg`, `median`, `p95`, `max`) | Batch REST Algorithm Race endpoint. |
| `POST /api/export-csv` | `{"output_rows": [...]}` (<= 20000 rows) | `text/csv` attachment (`output.csv`) | Exact `CONTRACT.md` Section-12 CSV download from live or REST runs. |

### 5.3 Frontend Modular JS Architecture (`src/web/static/js/`)
- `playback.js` (`LiveStreamInterpolator`, `SimulationTimeline`): `LiveStreamInterpolator` smoothly interpolates 25 Hz live WebSocket frames (`floor_pos + velocity * dt`, sliding `door_open_ratio`) to 60 FPS Canvas frames without ever executing future events ahead of the live clock.
- `renderer.js` (`BuildingRenderer`): Uses hoisted `CANVAS_LAYOUT` constants and Carbon Graphite theme tokens to render multi-shaft building elevations (including negative basements and floor `0`), elevator cabins, animated sliding doors, dual person+weight load gauges, and waiting/riding/exiting passengers with destination badges.
- `app.js` (`DashboardApp`): Manages live `/ws/simulate` and `/ws/race` WebSocket lifecycles (`LIVE` pulsing badge, real-time clock, `Pause/Resume/Stop`, speed pills `1x/2x/5x/10x/20x`, ESP32-S3 RTT badge), mid-run **Live Call Injection** (`From -> To` -> `Call Now`), progressive container-local Event Log (zero `scrollIntoView()`), live KPI cards & Race leaderboard, config/CSV uploaders, and Section-12 `output.csv` download upon completion or Stop.
