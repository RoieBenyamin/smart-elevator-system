# Testing Strategy (`docs/TESTING.md`)

> This is the standalone Testing Strategy document required by Assignment 3 (Deliverable #9). It is updated incrementally on every Issue to maintain 100% traceability between requirements, source modules, and automated tests.

---

## 1. Testing Philosophy & Test Pyramid

Our verification strategy follows a four-layer test pyramid executed via `pytest -v` (configured in [pyproject.toml](../pyproject.toml)):

```mermaid
flowchart TB
    E2E["Layer 4: End-to-End & Runtime Tests (CLI, FastAPI Web GUI, ESP32 Loopback)"]
    INT["Layer 3: Integration Tests (Simulator + Algorithms + CSV Round-Trip + Full-Car Retries)"]
    CON["Layer 2: Strict Contract Tests (JSON Schema 2020-12 + All 8 Section-13 Semantic Rules)"]
    UNIT["Layer 1: Unit Tests (Models, Constants, Kinematics Physics, Generator, Allocators)"]

    E2E --> INT --> CON --> UNIT
```

### Pytest Markers
Every test is tagged with one of four strict markers defined in `pyproject.toml`:
- `@pytest.mark.unit` — Fast, isolated checks of constants, domain models, kinematics formulas, traffic distributions, and helper functions.
- `@pytest.mark.contract` — Strict enforcement of `contracts/elevator-contract.schema.json` (`additionalProperties: false`) and all 8 Section-13 rules.
- `@pytest.mark.integration` — Full discrete-event simulator runs with FCFS, SCAN, Smart DD, capacity overflows, zoned elevators, and `output.csv` round-trips.
- `@pytest.mark.e2e` — CLI commands, FastAPI endpoints (`/api/simulate`, `/api/race`, `/api/export-csv`), and PC-to-ESP32 HTTP/JSON loopback tests.

---

## 2. How to Run Tests

```bash
# Run the full test suite with verbose output
pytest -v

# Run by marker
pytest -v -m contract
pytest -v -m unit
pytest -v -m integration
pytest -v -m e2e
```

---

## 3. Master Verification & Traceability Matrix

| Area | Target Issue | Test File(s) | Key Scenarios & Edge Cases Covered | Status |
|---|---|---|---|---|
| **Setup, Paths & Schema Sanity** | `#1` | `tests/unit/test_setup_and_schema.py` | Required directories exist; constants invariants; Draft 2020-12 validity; `example.config.json` valid; `additionalProperties: false` at all levels; invalid floor arrays; `Request`, `Response`, `ElevatorState`, `OutputCsvRow` schemas. | Implemented & Passing (7/7) |
| **Design Docs Integrity** | `#2` | `tests/unit/test_docs_integrity.py` | Presence & required sections of `OPTIMIZATION_PROBLEM.md`, `HLD.md`, `LLD.md`, `TESTING.md`; valid Mermaid fenced blocks; zero broken relative Markdown links. | Implemented & Passing (4/4) |
| **Domain Models & Section-13 Rules** | `#3` | `tests/unit/test_models.py`, `tests/unit/test_validator.py` | All 8 Section-13 rules (duplicate IDs, floor subset violations, invalid `initial_floor`, `max < min`, `min > mean`, `src == dst` / unservable pair, invalid `lobby_floor`, invalid `Response` elevator); boolean-as-int & NaN rejection; express pass-through `ElevatorState` floor; strict `requests.csv` & `output.csv` validation. | Implemented & Passing (17/17) |
| **Deterministic Request Generator** | `#4` | `tests/unit/test_generator.py` | Bit-identical CSV determinism for same seed; all 4 traffic profiles (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`); zoned/disjoint elevators never emit unservable pairs; `duration_s=0.0` lexicographical tie-breaking; 1-floor & invalid-count errors; `python main.py generate` E2E CLI check. | Implemented & Passing (5/5) |
| **Kinematics & Discrete-Event Simulator** | `#5` | `tests/unit/test_kinematics.py`, `tests/integration/test_simulator.py` | Exact trapezoidal vs. triangular times & boundary continuity at $d = d_{\text{crit}}$; braking distance & mid-flight motion sampling; hand-calculated single-passenger timeline; same-stop shared door-open timestamp; alighting-before-boarding swap; full-car Section-9 retry (`R2_retry1`), weight limit & `MAX_OVERFLOW_RETRIES` guard; integer `ElevatorState.floor`; byte-identical determinism & CLI `simulate` E2E. | Implemented & Passing (10/10) |
| **Baseline Algorithms (FCFS & SCAN)** | `#6` | `tests/unit/test_baselines.py`, `tests/integration/test_baselines_sim.py` | Strategy Pattern ABC & `AlgorithmFactory`; zoned floor-subset enforcement (Rule #8); capacity-aware avoidance via `ElevatorState` sync; SCAN sweep-direction preference; 100% completion across all 4 traffic profiles & valid `output.csv` CLI E2E for both `fcfs` and `scan`. | Implemented & Passing (14/14) |
| **Smart Destination Dispatch** | `#7` | `tests/unit/test_smart_dd.py`, `tests/integration/test_smart_dd_vs_baselines.py` | Destination grouping verification; marginal-delay protection of loaded cars; Rule #8 floor-subset & `ElevatorState` capacity sync; `BuildingMetadata` idle-lobby preservation; multi-seed comparative superiority over BOTH FCFS and SCAN on 4-car office tower & Ariel Tower; default CLI `smart_dd` E2E. | Implemented & Passing (9/9) |
| **Web GUI & Algorithm Race API** | `#8` | `tests/e2e/test_web_api.py` | FastAPI routes (`/`, `/api/health`, `/api/presets`, `/api/validate-config`, `/api/upload-config`, `/api/upload-requests`, `/api/generate-requests`, `/api/simulate`, `/api/race`, `/api/export-csv`); static JS/CSS asset delivery; invalid config/CSV HTTP 422 handling; exact `output.csv` download validation; live Uvicorn server smoke check. | Implemented & Passing (4/4) |
| **ESP32 Protocol & Loopback Bridge** | `#9` | `tests/unit/test_esp32_protocol.py`, `tests/e2e/test_esp32_loopback.py` | Strict zero-extra-key JSON payloads (`/init`, `/allocate`, `/state`, `/health`); Rule #8 response validation; timeout & unreachable-host error handling; live TCP HTTP `RunningESP32MockServer` matching in-process `SmartDestinationDispatchAlgorithm` bit-for-bit; Web GUI `/api/simulate` ESP32 delegation; C++ firmware structure & route verification. | Implemented & Passing (5/5) |
| **Edge-Case & Stress Suite Audit** | `#10` | Full `tests/` suite | High-load stress tests, zero-door-time & `std=0` deterministic edge cases, multi-bank disjoint zones, overflow cascade bounds, 100% pass with zero warnings. | Planned (Issue #10) |

---

## 4. Contract Edge-Case Checklist (Verified Continuously)

- [x] `additionalProperties: false` verified on all 10 `$defs` (`SimulationConfig`, `Building`, `BuildingMetadata`, `Elevator`, `Floors`, `ElevatorState`, `Request`, `Response`, `RequestsCsvRow`, `OutputCsvRow`).
- [x] All 8 Section-13 semantic rules covered by both positive and negative test cases (Issue #3).
- [x] Boolean values (`True`/`False`) explicitly rejected in integer fields (Issue #3).
- [x] `requests.csv` sorted ascending by `(time_s, request_id)` with exact UTF-8 header `request_id,time_s,src,dst` (Issue #4).
- [x] `output.csv` records `PICKUP` and `DROPOFF` at exact door-open completion time with exact header `request_id,time_s,src,dst,elevator_id,event,floor` (Issue #5).
- [x] `ElevatorState.floor` is strictly `int` at every simulation timestamp (Issue #5).
- [x] Full-elevator Section-9 retries generate deterministic unique IDs (`<base_id>_retry<k>`) bounded by `MAX_OVERFLOW_RETRIES` (Issue #5).
