# Smart Elevator Allocation System

End-to-End Smart Elevator Allocation System built for **Introduction to Software Engineering (OOP/OOD — Assignment 3, Ariel University)** by **Ilay** and **Roie**.

The system integrates a strict class-shared JSON/CSV contract (`CONTRACT.md`), deterministic traffic generation, an exact linear-kinematics discrete-event simulator, real-time online Destination Dispatch optimization (**Minimum Marginal Cost Insertion** benchmarked against **FCFS** and **SCAN**), an **ESP32 C++ WiFi microcontroller** allocator & loopback bridge, and a **60 FPS interactive Web GUI** featuring synchronized **Algorithm Race** mode.

---

## 12-Point Assignment Deliverables Map

| # | Official Assignment Requirement (`I2SE_Exe3.docx`) | Delivered Artifact(s) |
|---|---|---|
| 1 | Clean, well-structured Git repository | Full modular repo, Conventional Commits, `git ilay` / `git roie` attribution, milestone tags `v0.1.0`–`v1.0.0-final` |
| 2 | Formal definition of the online optimization problem | [docs/OPTIMIZATION_PROBLEM.md](docs/OPTIMIZATION_PROBLEM.md) |
| 3 | High-Level Design (Simulator + Web GUI + ESP32) | [docs/HLD.md](docs/HLD.md) (with 3 Mermaid architecture & sequence diagrams) |
| 4 | Low-Level Design (classes, methods, parameters, diagrams) | [docs/LLD.md](docs/LLD.md) (with 3 Mermaid class diagrams & car state machine) |
| 5 | Real-time online Destination Dispatch algorithm vs. baselines | [src/algorithms/smart_dd.py](src/algorithms/smart_dd.py), [fcfs.py](src/algorithms/fcfs.py), [scan.py](src/algorithms/scan.py) |
| 6 | Class-agreed JSON simulation parameters & strict validation | [contracts/CONTRACT.md](contracts/CONTRACT.md), [elevator-contract.schema.json](contracts/elevator-contract.schema.json), [src/validation/contract_validator.py](src/validation/contract_validator.py) |
| 7 | Time-based `requests.csv` & deterministic auto-generator | [src/generator/request_generator.py](src/generator/request_generator.py) (`python main.py generate`) |
| 8 | Complete discrete-event Simulator + 60 FPS animated Web GUI | [src/simulator/engine.py](src/simulator/engine.py), [src/web/app.py](src/web/app.py), [src/web/static/](src/web/static/) (`python main.py web`) |
| 9 | Dedicated standalone Testing Strategy + full pytest suite | [docs/TESTING.md](docs/TESTING.md) + `tests/` (**84/84 passing, 0 warnings**) |
| 10 | Exact `output.csv` (`ASSIGN`, `PICKUP`, `DROPOFF` at door-open) | [src/simulator/metrics_collector.py](src/simulator/metrics_collector.py) |
| 11 | Real Smart DD algorithm on ESP32 + WiFi HTTP bridge & mock | [firmware/](firmware/), [firmware/README.md](firmware/README.md), [src/esp32/](src/esp32/) (`python main.py esp32-mock`) |
| 12 | Empirical benchmarks, comparative analysis & conclusions | [docs/RESULTS.md](docs/RESULTS.md), [src/simulator/benchmark.py](src/simulator/benchmark.py) (`python main.py benchmark`) |

---

## Headline Empirical Results (180 Simulations — 3 Buildings × 4 Profiles × 5 Seeds)

Measured by the primary objective **Average Total Journey Time (`DROPOFF - ASSIGN`)**:

| Building | FCFS (s) | SCAN (s) | Smart DD (s) | Smart DD vs. FCFS | Smart DD vs. SCAN |
|---|---:|---:|---:|---:|---:|
| **Destination Dispatch Tower (4 Cars)** | 91.22 | 82.67 | **71.53** | **+21.6% faster** | **+13.5% faster** |
| **Skyline Express Tower (3 Zoned Cars)** | 108.95 | 105.37 | **100.79** | **+7.5% faster** | **+4.3% faster** |
| **Ariel Tower (`example.config.json`)** | 157.49 | 157.27 | **155.07** | **+1.5% faster** | **+1.4% faster** |
| **Overall Macro-Average (12 Scenarios)** | **119.22** | **115.10** | **109.13** | **+8.5% faster** | **+5.2% faster** |

See [docs/RESULTS.md](docs/RESULTS.md) for the complete 12-scenario breakdown, Wait vs. Ride trade-off analysis, P95 tail latency tables, and Mermaid chart.

---

## Quick Start & CLI Reference

### 1. Install Dependencies
```bash
# Python 3.11+ required
pip install -r requirements.txt
```

### 2. Launch the Interactive 60 FPS Web GUI & Algorithm Race
```bash
python main.py web --host 127.0.0.1 --port 8000
# Open http://127.0.0.1:8000 in your browser
```
- Upload custom `config.json` / `requests.csv` or pick from 3 built-in validated buildings.
- Generate deterministic traffic live across all 4 profiles (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`).
- Watch **Single Simulation** with kinematic car easing, animated sliding doors, passenger destination badges, live KPIs, and step-by-step event log — or click **Run 3-Way Algorithm Race** to watch **FCFS vs. SCAN vs. Smart DD** race side-by-side!
- Download exact `CONTRACT.md` Section-12 `output.csv`.

### 3. Command-Line Interface (`main.py`)
```bash
# Generate deterministic requests.csv
python main.py generate \
  --config contracts/examples/example.config.json \
  --output output/requests.csv \
  --count 100 --duration 600 --profile morning_up_peak

# Simulate with Smart Destination Dispatch (or --algorithm fcfs | scan)
python main.py simulate \
  --config contracts/examples/example.config.json \
  --requests output/requests.csv \
  --output output/output.csv \
  --algorithm smart_dd

# Run the complete 180-simulation empirical benchmark suite
python main.py benchmark

# Run local ESP32 Mock/Loopback HTTP server (for PC-only hardware protocol testing)
python main.py esp32-mock --host 127.0.0.1 --port 8081

# Run simulator delegating real-time allocation over WiFi HTTP to ESP32 (or local mock)
python main.py simulate \
  --config contracts/examples/example.config.json \
  --requests output/requests.csv \
  --output output/esp32_output.csv \
  --algorithm esp32 \
  --esp32-url http://127.0.0.1:8081
```

### 4. Run Automated Tests
```bash
pytest -v
```

---

## Project Architecture & Directory Structure

```text
smart-elevator-system/
├── main.py                              # Unified CLI (generate, simulate, benchmark, web, esp32-mock)
├── pyproject.toml                       # PEP 621 project metadata & pytest configuration
├── requirements.txt                     # Runtime & test dependencies
├── contracts/
│   ├── CONTRACT.md                      # Canonical class JSON/CSV contract specification
│   ├── elevator-contract.schema.json    # Draft 2020-12 JSON Schema (additionalProperties: false)
│   └── examples/example.config.json     # Verified Ariel Tower reference config
├── docs/
│   ├── OPTIMIZATION_PROBLEM.md          # Formal online Destination Dispatch problem definition
│   ├── HLD.md                           # High-Level Design & Mermaid architecture diagrams
│   ├── LLD.md                           # Low-Level Design, class diagrams & car state machine
│   ├── TESTING.md                       # Standalone Testing Strategy & 84-test traceability matrix
│   └── RESULTS.md                       # Multi-seed empirical benchmarks & engineering conclusions
├── firmware/                            # ESP32 C++ PlatformIO/Arduino Smart DD firmware
│   ├── platformio.ini                   # ESP32 build & ArduinoJson dependency config
│   ├── README.md                        # Plug-and-play flashing, WiFi IP & BLE extension guide
│   ├── include/                         # config.h, models.h, kinematics.h, smart_dd.h
│   └── src/                             # smart_dd.cpp, main.cpp (REST server + Serial self-test)
├── src/
│   ├── constants.py                     # Centralized named constants (zero magic numbers)
│   ├── models/                          # Domain dataclasses & shared validated presets
│   ├── validation/                      # Draft 2020-12 Schema + all 8 Section-13 rules & CSV validator
│   ├── physics/                         # Exact trapezoidal/triangular KinematicsEngine
│   ├── generator/                       # Seeded deterministic RequestGenerator & 4 traffic profiles
│   ├── simulator/                       # Discrete-event SimulationEngine, ElevatorCar, Metrics & BenchmarkRunner
│   ├── algorithms/                      # Strategy Pattern: FCFS, SCAN, Smart DD & AlgorithmFactory
│   ├── esp32/                           # ESP32Protocol, ESP32RemoteAlgorithm & RunningESP32MockServer
│   └── web/                             # FastAPI backend + 60 FPS Canvas/SVG Web GUI & Race UI
└── tests/
    ├── unit/                            # Models, validation, kinematics, generator, allocators, docs, AST audit
    ├── integration/                     # Simulator, baselines, Smart DD superiority, edge cases & stress
    └── e2e/                             # FastAPI Web API, CLI benchmark & live ESP32 HTTP loopback
```

---

## Documentation Index

- [contracts/CONTRACT.md](contracts/CONTRACT.md) — Shared class JSON & CSV contract specification
- [docs/OPTIMIZATION_PROBLEM.md](docs/OPTIMIZATION_PROBLEM.md) — Formal online Destination Dispatch problem & kinematic dynamics
- [docs/HLD.md](docs/HLD.md) — High-Level Design (Simulator, Web GUI & ESP32 WiFi architecture)
- [docs/LLD.md](docs/LLD.md) — Low-Level Design (Class diagrams, state machine, public APIs & invariants)
- [docs/TESTING.md](docs/TESTING.md) — Standalone Testing Strategy & traceability matrix
- [docs/RESULTS.md](docs/RESULTS.md) — Multi-seed empirical benchmarks & conclusions
- [firmware/README.md](firmware/README.md) — ESP32 firmware build, flashing & WiFi/BLE connection guide

---

## Completed Milestones & Team Ownership

| Issue | Owner | Scope | Status |
|---|---|---|---|
| `#1` | Ilay | Repo structure, Git workflow, `CONTRACT.md`, JSON Schema & constants | Done |
| `#2` | Roie | `OPTIMIZATION_PROBLEM.md`, `HLD.md`, `LLD.md` & initial `TESTING.md` | Done |
| `#3` | Ilay | Domain models & strict Contract Validator (Schema + Section 13) | Done |
| `#4` | Roie | Deterministic `requests.csv` generator & traffic profiles | Done |
| `#5` | Ilay | Kinematics physics engine & discrete-event simulator | Done |
| `#6` | Roie | Strategy Pattern (`AllocationAlgorithm`) + FCFS & SCAN baselines | Done |
| `#7` | Roie | Smart Destination Dispatch (Marginal Cost Insertion) | Done |
| `#8` | Ilay | 60 FPS Web GUI + synchronized Algorithm Race mode | Done |
| `#9` | Roie | ESP32 C++ firmware & WiFi HTTP/JSON bridge + mock server | Done |
| `#10` | Ilay | Finalize standalone `docs/TESTING.md` & full pytest suite | Done |
| `#11` | Roie | Benchmarks, `docs/RESULTS.md` & final README polish (`v1.0.0-final`) | Done |
