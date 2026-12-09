# Testing Strategy (`docs/TESTING.md`)

Assignment 3, deliverable #9. This document describes how the system is tested: the test layers, what each test module covers, how the contract rules are checked, and how to run everything.

---

## 1. Testing Approach

Before merging a feature branch we checked:

1. **Assignment requirements**: each requirement from `I2SE_Exe3.docx` that can be checked automatically has a test (see the matrix in section 4).
2. **Contract compliance** with [contracts/CONTRACT.md](../contracts/CONTRACT.md) (`elevator-contract.schema.json` Draft 2020-12 with `additionalProperties: false`, all **8 Section-13 semantic rules**, exact `requests.csv` & `output.csv` headers/ordering/timestamps, integer `ElevatorState.floor`, and deterministic Section-9 retries).
3. **Docstrings**: an AST test (`test_code_quality_audit.py`) requires a module docstring in every Python file and `Input:`/`Output:` sections in every class and function docstring.
4. **Automated tests**: `pytest -v` passes with no failures or warnings. The same suite runs in GitHub Actions on every push (Python 3.11 and 3.12, [.github/workflows/tests.yml](../.github/workflows/tests.yml)).
5. **Manual run checks**: execution of all CLI subcommands (`generate`, `simulate`, `benchmark`, `web`, `esp32-mock`), FastAPI REST & live WebSocket endpoints (`/ws/simulate`, `/ws/race`), JS syntax checks (`node --check`), PlatformIO C++ firmware build for **ESP32-S3** (`pio run -e esp32s3`), and live TCP HTTP PC-to-ESP32 loopback runs.
6. **Documentation checks**: `test_docs_integrity.py` checks that the design documents exist, contain their required sections, have valid Mermaid blocks and no broken relative links.

---

## 2. Four-Layer Test Pyramid

Our automated suite (`tests/`, configured in [pyproject.toml](../pyproject.toml)) is organized into four strict layers tagged with custom pytest markers:

```mermaid
flowchart TB
    E2E["Layer 4: End-to-End Tests (@pytest.mark.e2e) — CLI Subprocesses, FastAPI Web GUI, Algorithm Race, Live ESP32 Loopback"]
    INT["Layer 3: Integration & Stress Tests (@pytest.mark.integration) — Discrete-Event Simulator, Smart DD vs Baselines, Multi-Bank & High-Load Bursts"]
    CON["Layer 2: Strict Contract Tests (@pytest.mark.contract) — Draft 2020-12 Schema, additionalProperties: false, All 8 Section-13 Rules & CSV Integrity"]
    UNIT["Layer 1: Unit Tests (@pytest.mark.unit) — Domain Models, Kinematics Physics, Traffic Profiles, Allocators, ESP32 Codec, AST Quality & Docs Integrity"]

    E2E --> INT --> CON --> UNIT
```

### Marker Definitions (`pyproject.toml`)
- `@pytest.mark.unit` — Fast isolated tests of pure logic, math formulas, data structures, and static quality checks.
- `@pytest.mark.contract` — Strict schema validation, `additionalProperties: false`, non-boolean integer checks, NaN/Inf rejection, all 8 Section-13 rules, and CSV syntax/sort checks.
- `@pytest.mark.integration` — Full discrete-event simulations combining `RequestGenerator`, `SimulationEngine`, `KinematicsEngine`, `MetricsCollector`, and allocation algorithms under normal, edge-case, and stress workloads.
- `@pytest.mark.e2e` — Real subprocess CLI runs (`main.py`), FastAPI HTTP workflows & uploads (`TestClient`), and live TCP HTTP PC-to-ESP32 loopback runs (`RunningESP32MockServer`).

---

## 3. How to Execute All Tests & Live Checks

### Full Automated Suite
```bash
# Run every test across all 4 layers (100 tests, 0 failures, 0 warnings)
python -m pytest -v
```

### Targeted Layer Runs (by marker or directory)
```bash
python -m pytest -v -m unit
python -m pytest -v -m contract
python -m pytest -v -m integration
python -m pytest -v -m e2e
```

### Live Runtime Verification Commands
```bash
# 1. Generate deterministic requests.csv
python main.py generate --config contracts/examples/example.config.json --output output/requests.csv --count 40 --duration 180 --profile morning_up_peak

# 2. Run discrete-event simulator with Smart Destination Dispatch
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/output.csv --algorithm smart_dd

# 3. Run local ESP32 loopback server + remote allocation check (use TWO terminals with .venv active)
# Terminal 1:
python main.py esp32-mock --host 127.0.0.1 --port 8081
# Terminal 2:
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/esp32_out.csv --algorithm esp32 --esp32-url http://127.0.0.1:8081

# 4. Run multi-seed benchmark suite
python main.py benchmark --seeds 1,2,3

# 5. Launch the Web GUI and the algorithm race
python main.py web --host 127.0.0.1 --port 8000
```

---

## 4. Master Test Suite Traceability Matrix

| Subsystem | Issue | Test File(s) | Automated Cases | Key Scenarios & Edge Cases Verified | Status |
|---|---|---|---|---|---|
| **Setup, Paths & Schema Sanity** | `#1` | `tests/unit/test_setup_and_schema.py` | 7 | Project structure, constant invariants, Draft 2020-12 schema validity, `example.config.json`, `additionalProperties: false` at all nesting levels, invalid floor arrays, runtime message schemas. | Passing (7/7) |
| **Design Docs Integrity** | `#2` | `tests/unit/test_docs_integrity.py` | 6 | Presence & required formal tokens in `SRS.md`, `OPTIMIZATION_PROBLEM.md`, `HLD.md`, `LLD.md`, `TESTING.md`, and `RESULTS.md` (including ESP32-S3 and WebSocket live-mode tokens); valid Mermaid block types (no HTML tags); zero broken relative Markdown links; zero stale legacy board references; 1-to-1 AST verification of `LLD.md` classes and methods against `src/`. | Passing (6/6) |
| **Domain Models & Section-13 Validator** | `#3` | `tests/unit/test_models.py`, `tests/unit/test_validator.py` | 18 | `FloorSet` range/array invariants, config round-trip, strict `int` `ElevatorState.floor`, all 8 Section-13 semantic rules (positive & negative), boolean/whole-float/NaN rejection, UTF-8 BOM loading, express pass-through `ElevatorState`, strict `requests.csv` sorting & full `output.csv` lifecycle validation. | Passing (18/18) |
| **Deterministic Request Generator** | `#4` | `tests/unit/test_generator.py` | 5 | Bit-identical CSV determinism for same seed, all 4 traffic profiles (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`), disjoint-zone co-servability (Rule #6), `duration_s=0.0` tie-breaking, 1-floor & invalid-count errors, CLI `generate` E2E. | Passing (5/5) |
| **Kinematics, Simulator & Live Stepping** | `#5` | `tests/unit/test_kinematics.py`, `tests/integration/test_simulator.py`, `tests/integration/test_live_engine.py` | 14 | Trapezoidal vs. triangular exact travel times & continuity at $d = d_{\text{crit}}$; negative basement floors & finiteness guards; hand-calculated single-passenger timeline; shared door-open timestamps; alighting-before-boarding swap; full-car Section-9 retry, weight limit & retry guard; integer `ElevatorState.floor`; **live `step_until` bit-exact equivalence to batch `run()` with strict online clock spy**; **live mid-run `inject_request` contract validation**. | Passing (14/14) |
| **Baseline Algorithms (FCFS & SCAN)** | `#6` | `tests/unit/test_baselines.py`, `tests/integration/test_baselines_sim.py` | 15 | Strategy Pattern ABC & `AlgorithmFactory`; floor-subset Rule #8 enforcement; capacity-aware avoidance via `ElevatorState`; SCAN sweep-direction preference & reverse-sweep non-double-counting; every passenger delivered & valid `output.csv` across all 4 profiles + CLI E2E. | Passing (15/15) |
| **Smart Destination Dispatch** | `#7` | `tests/unit/test_smart_dd.py`, `tests/integration/test_smart_dd_vs_baselines.py` | 10 | Exact destination grouping; marginal-delay protection of loaded cars; Rule #8 & `ElevatorState` sync; `BuildingMetadata` idle-lobby preservation; `DOOR_CLOSING` shadow grace window & untracked full-car rollout protection; Smart DD beats FCFS and SCAN on fixed regression scenarios (4-car office tower & Ariel Tower) + default CLI `smart_dd` E2E. | Passing (10/10) |
| **Live WebSocket & REST Web GUI API** | `#8` | `tests/e2e/test_web_api.py` | 7 | FastAPI HTML/CSS/JS asset serving, `/api/health`, `/api/presets`, `/api/validate-config`, `/api/upload-config`, `/api/upload-requests`, `/api/generate-requests`, `/api/simulate`, `/api/race`, `/api/export-csv` Section-12 CSV validation, HTTP 422/400/502 error handling, state isolation, **live `/ws/simulate` (pause/resume/inject_request/CSV export)**, **live `/ws/race` lockstep 3-way race**, and **live `/ws/simulate` ESP32 mock loopback with RTT telemetry**. | Passing (7/7) |
| **ESP32-S3 Protocol, Loopback & Firmware** | `#9` | `tests/unit/test_esp32_protocol.py`, `tests/e2e/test_esp32_loopback.py` | 6 | Exact zero-extra-key `/init`, `/allocate`, `/state` payloads; Rule #8 response validation; HTTP 500/malformed JSON/non-object JSON/timeout error branches, retry policy & context-manager lifecycle; live TCP HTTP `RunningESP32MockServer` bit-exact parity; Web GUI ESP32 delegation; C++ ESP32-S3 firmware structure, `platformio.ini` (`esp32s3`, 4 MB `dio` flash, Native USB CDC, `monitor_rts/dtr/echo`), `IP`/`WIFI`/`TEST` commands, and REST routes. | Passing (6/6) |
| **Edge Cases, Stress & Quality Audit** | `#10` | `tests/integration/test_edge_cases_and_stress.py`, `tests/unit/test_code_quality_audit.py` | 8 | Zero door times (`0.0s`) & `std=0` boundary; empty request stream `[]`; late-joiner boarding while doors open; mid-flight safe kinematic diversion; 3-bank disjoint express tower across all 3 algorithms; 160-request high-burst stress test on Ariel Tower; full AST docstring hygiene audit across entire repo. | Passing (8/8) |
| **Reproducible Benchmark CLI & Results** | `#11` | `tests/e2e/test_benchmark_cli.py`, `tests/unit/test_benchmark_stats.py` | 4 | `BenchmarkRunner` multi-building run + `python main.py benchmark --markdown-out` E2E; sign convention of the Δ column, paired seed wins, std over seeds, ablation variant (`smart_dd_pure`). | Passing (4/4) |
| **Passenger-level metrics** | `#5` | `tests/integration/test_simulator.py`, `tests/integration/test_baselines_sim.py` | (included above) | Full-car retry: the passenger's total time is measured from the original call, and average total = average waiting + average ride (with median, P95, and max breakdowns). | Passing |
| **TOTAL** | | **19 test modules** | **100** | | **100/100 passing** |

**Coverage**: `python -m pytest --cov=src` reports **92% line coverage** of `src/`. The C++ **ESP32-S3** firmware (`firmware/`) is compiled locally with PlatformIO (`pio run -e esp32s3`) and verified against the HTTP/JSON protocol via `RunningESP32MockServer` in automated CI (see [RESULTS.md](RESULTS.md), Section 5.1).

---

## 5. Section-13 Semantic Rules Coverage Matrix

Every rule from `CONTRACT.md` Section 13 (rules JSON Schema cannot express) is enforced in `ContractValidator` and verified by dedicated negative & positive tests:

| Rule # | Contract Requirement | Enforced In | Verified By Test Function(s) |
|---|---|---|---|
| **Rule #1** | Unique elevator IDs | `ContractValidator.validate_config_dict` | `test_rule_1_duplicate_elevator_ids_rejected` |
| **Rule #2** | Elevator floors $\subseteq$ building floors | `ContractValidator.validate_config_dict` | `test_rule_2_elevator_floors_outside_building_rejected` |
| **Rule #3** | `initial_floor` $\in$ elevator's `floors` | `ContractValidator.validate_config_dict` | `test_rule_3_initial_floor_outside_elevator_floors_rejected` |
| **Rule #4** | Floor range satisfies `max >= min` | `ContractValidator._validate_floor_range_order` | `test_rule_4_inverted_floor_range_rejected` |
| **Rule #5** | `boarding_time_s.min <= mean` | `ContractValidator.validate_config_dict` | `test_rule_5_boarding_min_greater_than_mean_rejected` |
| **Rule #6** | `src != dst` & $\ge 1$ elevator serves both | `ContractValidator.validate_request` | `test_rule_6_request_same_floor_or_unservable_trip_rejected`, `test_zoned_disjoint_elevators_never_generate_unservable_trips` |
| **Rule #7** | `metadata.lobby_floor` $\in$ building floors | `ContractValidator.validate_config_dict` | `test_rule_7_lobby_floor_outside_building_rejected` |
| **Rule #8** | `Response.elevator_id` serves both `src` & `dst` | `ContractValidator.validate_response` | `test_rule_8_response_ineligible_or_unknown_elevator_rejected`, `test_esp32_protocol_exact_contract_serialization_and_response_validation` |

---

## 6. Contract Edge-Case Verification Checklist

- [x] `additionalProperties: false` verified on all 10 `$defs` (`SimulationConfig`, `Building`, `BuildingMetadata`, `Elevator`, `Floors`, `ElevatorState`, `Request`, `Response`, `RequestsCsvRow`, `OutputCsvRow`).
- [x] All 8 Section-13 semantic rules covered by positive and negative automated tests.
- [x] Boolean values (`True`/`False`) and non-finite floats (`NaN`, `Inf`) explicitly rejected.
- [x] `requests.csv` sorted ascending by `(time_s, request_id)` with exact UTF-8 header `request_id,time_s,src,dst`.
- [x] `output.csv` records `PICKUP` and `DROPOFF` at exact door-open completion time with exact header `request_id,time_s,src,dst,elevator_id,event,floor`.
- [x] `ElevatorState.floor` is strictly `int` at every simulation timestamp (including express pass-through floors).
- [x] Full-elevator Section-9 retries generate deterministic unique IDs (`<base_id>_retry<k>`) bounded by `MAX_OVERFLOW_RETRIES`, enforcing both `max_persons` and `max_weight_kg`.
- [x] Live incremental stepping (`step_until`) verified bit-identical to batch `SimulationEngine.run()` with strict online clock enforcement and live mid-run `inject_request` validation.
- [x] Live bidirectional WebSockets (`/ws/simulate`, `/ws/race`) verified end-to-end with pause/resume, live call injection, lockstep 3-way race, Section-12 CSV export, and live `RunningESP32MockServer` RTT telemetry.
- [x] Standalone C++ **ESP32-S3** firmware (`firmware/`, `esp32-s3-devkitc-1`, 4 MB `dio` flash, Native USB CDC) compiled cleanly via `pio run -e esp32s3` with zero compiler warnings, verified on physical ESP32-S3 hardware, and checked for HTTP/JSON protocol structure (see [RESULTS.md](RESULTS.md), Section 5.1).
- [ ] Not covered in automated CI: compiling and executing C++ firmware directly on physical ESP32-S3 hardware inside GitHub Actions (see [RESULTS.md](RESULTS.md), Section 6).
