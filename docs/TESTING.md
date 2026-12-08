# Testing Strategy (`docs/TESTING.md`)

Assignment 3, deliverable #9. This document describes how the system is tested: the test layers, what each test module covers, how the contract rules are checked, and how to run everything.

---

## 1. Testing Approach

Before merging a feature branch we checked:

1. **Assignment requirements**: each requirement from `I2SE_Exe3.docx` that can be checked automatically has a test (see the matrix in section 4).
2. **Contract compliance** with [contracts/CONTRACT.md](../contracts/CONTRACT.md) (`elevator-contract.schema.json` Draft 2020-12 with `additionalProperties: false`, all **8 Section-13 semantic rules**, exact `requests.csv` & `output.csv` headers/ordering/timestamps, integer `ElevatorState.floor`, and deterministic Section-9 retries).
3. **Docstrings**: an AST test (`test_code_quality_audit.py`) requires a module docstring in every Python file and `Input:`/`Output:` sections in every class and function docstring.
4. **Automated tests**: `pytest -v` passes with no failures or warnings. The same suite runs in GitHub Actions on every push (Python 3.11 and 3.12, [.github/workflows/tests.yml](../.github/workflows/tests.yml)).
5. **Manual run checks**: execution of CLI subcommands (`generate`, `simulate`, `web`, `esp32-mock`), FastAPI endpoints, JS syntax checks (`node --check`), and live TCP HTTP PC-to-ESP32 loopback runs.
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
# Run every test across all 4 layers (0 failures, 0 warnings)
pytest -v
```

### Targeted Layer Runs
```bash
pytest -v -m unit
pytest -v -m contract
pytest -v -m integration
pytest -v -m e2e
```

### Live Runtime Verification Commands
```bash
# 1. Generate deterministic requests.csv
python main.py generate --config contracts/examples/example.config.json --output output/requests.csv --count 40 --duration 180 --profile morning_up_peak

# 2. Run discrete-event simulator with Smart Destination Dispatch
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/output.csv --algorithm smart_dd

# 3. Run local ESP32 loopback server + remote allocation check
python main.py esp32-mock --host 127.0.0.1 --port 8081
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/esp32_out.csv --algorithm esp32 --esp32-url http://127.0.0.1:8081

# 4. Launch the Web GUI and the algorithm race
python main.py web --host 127.0.0.1 --port 8000
```

---

## 4. Master Test Suite Traceability Matrix

| Subsystem | Issue | Test File(s) | Automated Cases | Key Scenarios & Edge Cases Verified | Status |
|---|---|---|---|---|---|
| **Setup, Paths & Schema Sanity** | `#1` | `tests/unit/test_setup_and_schema.py` | 7 | Project structure, constant invariants, Draft 2020-12 schema validity, `example.config.json`, `additionalProperties: false` at all nesting levels, invalid floor arrays, runtime message schemas. | Passing (7/7) |
| **Design Docs Integrity** | `#2` | `tests/unit/test_docs_integrity.py` | 4 | Presence & required formal tokens in `OPTIMIZATION_PROBLEM.md`, `HLD.md`, `LLD.md`, `TESTING.md`; valid Mermaid block types; zero broken relative Markdown links. | Passing (4/4) |
| **Domain Models & Section-13 Validator** | `#3` | `tests/unit/test_models.py`, `tests/unit/test_validator.py` | 17 | `FloorSet` range/array invariants, config round-trip, strict `int` `ElevatorState.floor`, all 8 Section-13 semantic rules (positive & negative), boolean/NaN rejection, express pass-through `ElevatorState`, strict `requests.csv` & `output.csv` parsing. | Passing (17/17) |
| **Deterministic Request Generator** | `#4` | `tests/unit/test_generator.py` | 5 | Bit-identical CSV determinism for same seed, all 4 traffic profiles (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`), disjoint-zone co-servability (Rule #6), `duration_s=0.0` tie-breaking, 1-floor & invalid-count errors, CLI `generate` E2E. | Passing (5/5) |
| **Kinematics & Discrete-Event Simulator** | `#5` | `tests/unit/test_kinematics.py`, `tests/integration/test_simulator.py` | 10 | Trapezoidal vs. triangular exact travel times & continuity at $d = d_{\text{crit}}$; braking distance & motion sampling; hand-calculated single-passenger timeline; shared door-open timestamps; alighting-before-boarding swap; full-car Section-9 retry (`R2_retry1`), weight limit & `MAX_OVERFLOW_RETRIES` guard; integer `ElevatorState.floor`; determinism & CLI `simulate` E2E. | Passing (10/10) |
| **Baseline Algorithms (FCFS & SCAN)** | `#6` | `tests/unit/test_baselines.py`, `tests/integration/test_baselines_sim.py` | 14 | Strategy Pattern ABC & `AlgorithmFactory`; floor-subset Rule #8 enforcement; capacity-aware avoidance via `ElevatorState`; SCAN sweep-direction preference; every passenger delivered & valid `output.csv` across all 4 profiles + CLI E2E. | Passing (14/14) |
| **Smart Destination Dispatch** | `#7` | `tests/unit/test_smart_dd.py`, `tests/integration/test_smart_dd_vs_baselines.py` | 9 | Exact destination grouping; marginal-delay protection of loaded cars; Rule #8 & `ElevatorState` sync; `BuildingMetadata` idle-lobby preservation; Smart DD beats FCFS and SCAN on fixed regression scenarios (4-car office tower, several seeds; one Ariel Tower morning-peak run). The full statistical comparison is in [RESULTS.md](RESULTS.md), not in the tests; default CLI `smart_dd` E2E. | Passing (9/9) |
| **Web GUI & Algorithm Race API** | `#8` | `tests/e2e/test_web_api.py` | 4 | FastAPI HTML/CSS/JS asset serving, `/api/health`, `/api/presets`, `/api/validate-config`, `/api/upload-config`, `/api/upload-requests`, `/api/generate-requests`, `/api/simulate`, `/api/race`, `/api/export-csv` Section-12 CSV validation, HTTP 422 rejection of malformed configs/CSVs. | Passing (4/4) |
| **ESP32 Protocol, Loopback & Firmware** | `#9` | `tests/unit/test_esp32_protocol.py`, `tests/e2e/test_esp32_loopback.py` | 5 | Exact zero-extra-key `/init`, `/allocate`, `/state` payloads; Rule #8 response validation; unreachable-host & timeout handling; live TCP HTTP `RunningESP32MockServer` giving the same `output.csv` as the in-process algorithm (checks protocol & adapter in CI); Web GUI ESP32 delegation; C++ firmware file structure & routes. Physical ESP32-C6 hardware-in-the-loop parity and latency were verified manually over WiFi (see [RESULTS.md](RESULTS.md)). | Passing (5/5) |
| **Edge Cases, Stress & Quality Audit** | `#10` | `tests/integration/test_edge_cases_and_stress.py`, `tests/unit/test_code_quality_audit.py` | 8 | Zero door times (`0.0s`) & `std=0` boundary; empty request stream `[]`; late-joiner boarding while doors open; mid-flight safe kinematic diversion; 3-bank disjoint express tower across all 3 algorithms; 160-request high-burst stress test on Ariel Tower; full AST docstring hygiene audit across entire repo. | Passing (8/8) |
| **Reproducible Benchmark CLI & Results** | `#11` | `tests/e2e/test_benchmark_cli.py`, `tests/unit/test_benchmark_stats.py` | 4 | `BenchmarkRunner` multi-building run + `python main.py benchmark --markdown-out` E2E; sign convention of the Δ column, paired seed wins, std over seeds, ablation variant (`smart_dd_pure`). | Passing (4/4) |
| **Passenger-level metrics** | `#5` | `tests/integration/test_simulator.py`, `tests/integration/test_baselines_sim.py` | (included above) | Full-car retry: the passenger's total time is measured from the original call, and average total = average waiting + average ride. | Passing |
| **TOTAL** | | **18 test modules** | **87** | | **87/87 passing** |

**Coverage**: `python -m pytest --cov=src` reports **93% line coverage** of `src/`. The lowest modules are `src/esp32/remote_algorithm.py` (81%, mostly network error branches) and `src/web/app.py` (82%). The C++ firmware is verified manually on physical ESP32-C6 hardware (see [RESULTS.md](RESULTS.md), section 5.1) and is not covered by automated CI tests.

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
- [x] Live TCP HTTP PC-to-mock-ESP32 loopback produces the same `output.csv` as the in-process `SmartDestinationDispatchAlgorithm`. The mock runs the Python algorithm, so this verifies the HTTP/JSON protocol and the adapter in automated CI.
- [x] Manual hardware-in-the-loop verification on physical **ESP32-C6** over 2.4 GHz WiFi: byte-for-byte identical `output.csv` on Ariel Tower (45 requests, 140 rows, 5 retries) and `250–1,034 µs` on-chip allocation latency on 4-car Destination Dispatch Tower (see [RESULTS.md](RESULTS.md), section 5.1).
- [ ] Not covered in automated CI: compiling and unit-testing the C++ firmware in GitHub Actions (see [RESULTS.md](RESULTS.md), section 6).
