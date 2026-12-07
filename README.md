# Smart Elevator Allocation System

End-to-End Smart Elevator Allocation System built for **Introduction to Software Engineering (OOP/OOD — Assignment 3, Ariel University)** by **Ilay** and **Roie**.

The system implements a strict shared class contract (`CONTRACT.md`), deterministic traffic generation, an exact continuous-kinematics discrete-event simulator, real-time online destination-dispatch allocation algorithms (FCFS, SCAN, Smart Destination Dispatch), an ESP32 WiFi microcontroller bridge & C++ firmware, and an interactive 60 FPS Web Visualization GUI with synchronized Algorithm Race mode.

---

## Core Objectives & Contract Alignment

- **Optimization Objective**: Minimize passenger **Total Journey Time** (`DROPOFF - ASSIGN`), decomposed into Waiting Time (`PICKUP - ASSIGN`) and Ride Time (`DROPOFF - PICKUP`).
- **Strict Shared Contract**: 100% compliance with [contracts/CONTRACT.md](contracts/CONTRACT.md) and [contracts/elevator-contract.schema.json](contracts/elevator-contract.schema.json) (Draft 2020-12, `additionalProperties: false` everywhere) plus all **8 Section-13 semantic rules**.
- **Locked-Down Contract Semantics**:
  1. **Full-Elevator Re-Request (Section 9)**: When an assigned elevator arrives at capacity (`max_persons` or `max_weight_kg`), the passenger emits a new request with a deterministic retry ID (`<base_id>_retry<n>`, e.g. `R1_retry1`) protected by a configurable max-retry guard.
  2. **`output.csv` Event Timestamps (Section 12)**: `PICKUP` and `DROPOFF` are recorded at the exact moment doors finish opening (`door_open_s`), so all passengers served at the same stop share `(elevator_id, floor, time_s)`.
  3. **`ElevatorState.floor` (Section 8)**: Strictly an integer (`int`) reporting the last passed floor while moving; continuous sub-floor interpolation belongs strictly to the Web GUI layer.
  4. **Strict Payload Hygiene**: Zero extra JSON keys anywhere in configs, requests, responses, state updates, or CSV outputs.

---

## Project Structure

```text
smart-elevator-system/
├── contracts/
│   ├── CONTRACT.md                      # Canonical class contract specification
│   ├── elevator-contract.schema.json    # JSON Schema (Draft 2020-12)
│   └── examples/
│       └── example.config.json          # Verified Ariel Tower reference configuration
├── docs/                                # Formal design, testing & benchmark documentation
│   ├── OPTIMIZATION_PROBLEM.md          # Mathematical problem formulation
│   ├── HLD.md                           # High-Level Design & Mermaid diagrams
│   ├── LLD.md                           # Low-Level Design & class diagrams
│   ├── TESTING.md                       # Dedicated Testing Strategy & test matrices
│   └── RESULTS.md                       # Empirical benchmarks & conclusions (Issue #11)
├── firmware/                            # ESP32 C++ PlatformIO firmware (Issue #9)
│   ├── include/
│   └── src/
├── src/
│   ├── constants.py                     # All named system constants (zero magic numbers)
│   ├── models/                          # Domain data models matching CONTRACT.md $defs
│   ├── validation/                      # JSON Schema + all 8 Section-13 semantic validators
│   ├── physics/                         # Exact trapezoidal/triangular kinematics engine
│   ├── generator/                       # Deterministic seeded requests.csv generator
│   ├── simulator/                       # Discrete-event elevator simulation engine
│   ├── algorithms/                      # Strategy Pattern: FCFS, SCAN, Smart DD
│   ├── esp32/                           # WiFi HTTP/JSON remote allocator & loopback mock
│   └── web/                             # FastAPI backend + 60 FPS Canvas/SVG Web GUI
├── tests/
│   ├── conftest.py                      # Shared fixtures & contract loaders
│   ├── unit/                            # Isolated unit & schema validation tests
│   ├── integration/                     # Cross-module simulator & protocol tests
│   └── e2e/                             # CLI, Web API & end-to-end verification tests
├── pyproject.toml                       # Project metadata & pytest configuration
├── requirements.txt                     # Python dependencies
└── README.md
```

---

## Setup & Installation

### Prerequisites
- **Python 3.11+** (tested on Python 3.15)
- **Git** with local author aliases (`git ilay` / `git roie`)
- *(Optional, for hardware milestone)* **PlatformIO** for building and flashing `firmware/` onto an ESP32 board

### Install Dependencies
```bash
# Optional: create and activate a virtual environment
python -m venv .venv
# Windows (PowerShell): .venv\Scripts\Activate.ps1
# Windows (Git Bash):   source .venv/Scripts/activate

pip install -r requirements.txt
```

### Generate Deterministic Requests (`requests.csv`)
```bash
python main.py generate \
  --config contracts/examples/example.config.json \
  --output output/requests.csv \
  --count 100 \
  --duration 600 \
  --profile morning_up_peak
```

### Run the Discrete-Event Simulator (`output.csv`)
```bash
python main.py simulate \
  --config contracts/examples/example.config.json \
  --requests output/requests.csv \
  --output output/output.csv \
  --algorithm smart_dd
```

### Launch the Interactive 60 FPS Web GUI & Algorithm Race
```bash
python main.py web
# Open http://127.0.0.1:8000 in your browser
```

### Run with ESP32 Hardware or Local Mock/Loopback Server
See [firmware/README.md](firmware/README.md) for PlatformIO/Arduino flashing instructions. To test the complete WiFi HTTP/JSON protocol locally without physical hardware:
```bash
# Terminal 1: Start local ESP32 loopback server
python main.py esp32-mock --host 127.0.0.1 --port 8081

# Terminal 2: Run CLI simulation (or select ESP32 mode in Web GUI)
python main.py simulate \
  --config contracts/examples/example.config.json \
  --requests output/requests.csv \
  --output output/esp32_output.csv \
  --algorithm esp32 \
  --esp32-url http://127.0.0.1:8081
```

### Run Tests
```bash
pytest -v
```

---

## Git Collaboration Workflow

This repository follows a clean trunk/develop branching model with **Conventional Commits** and explicit author attribution:

1. Always branch from `develop` using descriptive branch names (`docs/...`, `feat/...`, `test/...`).
2. Switch author identity before committing using local aliases:
   - `git ilay` — Ilay's issues (`#1`, `#3`, `#5`, `#8`, `#10`)
   - `git roie` — Roie's issues (`#2`, `#4`, `#6`, `#7`, `#9`, `#11`)
3. Reference the GitHub Issue in every commit message (e.g., `chore(setup): initialize repo structure, contract schema and constants (#1)`).
4. Tag milestones upon merging into `develop` (`v0.1.0-design`, `v0.2.0-core-sim`, `v0.3.0-algorithms`, `v0.4.0-web-gui`, `v0.5.0-esp32`, `v1.0.0`).

---

## Documentation Index

- [contracts/CONTRACT.md](contracts/CONTRACT.md) — Shared class JSON & CSV contract specification
- [docs/OPTIMIZATION_PROBLEM.md](docs/OPTIMIZATION_PROBLEM.md) — Formal online Destination Dispatch optimization problem & kinematic dynamics
- [docs/HLD.md](docs/HLD.md) — High-Level Design (Simulator, Web GUI, and ESP32 WiFi architecture)
- [docs/LLD.md](docs/LLD.md) — Low-Level Design (Class diagrams, state machine, public APIs & invariants)
- [docs/TESTING.md](docs/TESTING.md) — Standalone Testing Strategy & traceability matrix

---

## Roadmap & Milestones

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
| `#10` | Ilay | Finalize `docs/TESTING.md` & full pytest suite | Planned |
| `#11` | Roie | Benchmarks, `docs/RESULTS.md` & final polish | Planned |
