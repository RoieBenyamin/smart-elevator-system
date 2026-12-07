# Smart Elevator Allocation System

End-to-End Smart Elevator Allocation System built for **Introduction to Software Engineering (OOP/OOD — Assignment 3, Ariel University)** by **Ilay** and **Roie**.

The system integrates a strict class-shared JSON/CSV contract (`CONTRACT.md`), deterministic traffic generation, an exact linear-kinematics discrete-event simulator, real-time online Destination Dispatch optimization (**Minimum Marginal Cost Insertion** benchmarked against **FCFS** and **SCAN**), an **ESP32 C++ WiFi microcontroller** allocator & loopback bridge, and a **60 FPS interactive Web GUI** featuring synchronized **Algorithm Race** mode.

---

## 12-Point Assignment Deliverables Map

| # | Official Assignment Requirement (`I2SE_Exe3.docx`) | Delivered Artifact(s) |
|---|---|---|
| 1 | Clean, well-structured Git repository | Full modular repository, Conventional Commits, feature branching, and milestone release tags `v0.1.0-design`–`v1.0.0-final` |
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

Measured by the primary objective **Average End-to-End Total Journey Time (`DROPOFF - ASSIGN`)**:

| Building | FCFS (s) | SCAN (s) | Smart DD (s) | Smart DD vs. FCFS | Smart DD vs. SCAN |
|---|---:|---:|---:|---:|---:|
| **Destination Dispatch Tower (4 Cars)** | 87.21 | 82.23 | **67.64** | **+22.4% faster** | **+17.7% faster** |
| **Skyline Express Tower (3 Zoned Cars)** | 109.59 | 106.57 | **100.61** | **+8.2% faster** | **+5.6% faster** |
| **Ariel Tower (`example.config.json`)** | 177.50 | 184.11 | **175.68** | **+1.0% faster** | **+4.6% faster** |
| **Overall Macro-Average (12 Scenarios)** | **124.76** | **124.30** | **114.64** | **+8.1% faster** | **+7.8% faster** |

See [docs/RESULTS.md](docs/RESULTS.md) for the complete 12-scenario breakdown, Wait vs. Ride trade-off analysis, P95 tail latency tables, and Mermaid chart.

---

## How to Run

Every command below is a single line and copy-paste ready across **Windows** (PowerShell, Git Bash, CMD) and **macOS / Linux**.

### Prerequisites & Installation (Step-by-Step with `.venv`)

- **Python 3.11+**

**Step 1 — Clone the repository and enter the project directory:**
```bash
git clone https://github.com/RoieBenyamin/smart-elevator-system.git
cd smart-elevator-system
```

**Step 2 — Create a virtual environment:**
```bash
python -m venv .venv
```

**Step 3 — Activate the virtual environment:**
- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```
- **Windows (Git Bash):**
  ```bash
  source .venv/Scripts/activate
  ```
- **Windows (CMD):**
  ```cmd
  .venv\Scripts\activate.bat
  ```
- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  ```

> **Windows PowerShell Tip:** If script execution is restricted, either run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or invoke Python directly without activating via `.\.venv\Scripts\python.exe` (for example, `.\.venv\Scripts\python.exe main.py web`).

**Step 4 — Install dependencies inside the active environment:**
```bash
python -m pip install -r requirements.txt
```

---

All commands below assume the `.venv` virtual environment is active.

### Option 1: Interactive 60 FPS Web GUI (Recommended)
```bash
python main.py web --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000** in your browser *(press `Ctrl+C` in the terminal to stop the server)*:
- **Single Simulation**: Select from 3 validated preset buildings (or upload custom `config.json` / `requests.csv`), pick an algorithm (`smart_dd`, `scan`, `fcfs`, or `esp32`), and watch 60 FPS kinematic car animation with sliding doors, destination badges, live load meters, and step-by-step event logs.
- **3-Way Algorithm Race**: Click **Run 3-Way Algorithm Race** to watch **FCFS vs. SCAN vs. Smart Destination Dispatch** race side-by-side on identical requests with a live KPI leaderboard.
- **Live Traffic Generator**: Generate deterministic workloads across any traffic profile (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`) with configurable count, duration, and seed.
- **Contract CSV Export**: Download exact `CONTRACT.md`-compliant `requests.csv` and Section-12 `output.csv` files directly from the UI.

### Option 2: Command-Line Interface (CLI)

**Step 1 — Generate a deterministic `requests.csv`:**
```bash
python main.py generate --config contracts/examples/example.config.json --output output/requests.csv --count 100 --duration 600 --profile morning_up_peak
```
Valid `--profile` values: `morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`. Optional `--seed <int>` overrides the seed from `config.json`.

**Step 2 — Run the discrete-event simulator and export `output.csv`:**
```bash
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/output.csv --algorithm smart_dd
```
Valid `--algorithm` values: `smart_dd` *(default)*, `scan`, `fcfs`, `esp32`.

**Step 3 — Run the full 180-simulation empirical benchmark suite:**
```bash
python main.py benchmark
```
Optional flags: `--count 80`, `--duration 240`, `--seeds 1,7,42,100,2026`, `--markdown-out output/benchmarks.md`.

> **CLI Help Tip:** Run `python main.py --help` or `python main.py <command> --help` to inspect every flag and default value.

### Option 3: ESP32 Integration (Local Mock & Physical Hardware)

Make sure `output/requests.csv` has been generated first (**Option 2, Step 1**), and ensure **both terminals have `.venv` activated**.

**Terminal 1 — Start the local ESP32 loopback HTTP server:**
```bash
python main.py esp32-mock --host 127.0.0.1 --port 8081
```

**Terminal 2 — Run the simulator delegating real-time allocations to the mock ESP32:**
```bash
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/esp32_output.csv --algorithm esp32 --esp32-url http://127.0.0.1:8081
```

- **Connect via Web GUI**: With Terminal 1 running, launch the Web GUI (`python main.py web`), select **ESP32 Remote (WiFi HTTP)**, enter `http://127.0.0.1:8081`, and click **Run Simulation**.
- **Connect to Physical ESP32 Hardware**: Flash `firmware/` onto your ESP32 board and read its WiFi IP from the Serial Monitor (see [firmware/README.md](firmware/README.md)), then pass `--esp32-url http://<ESP32_IP>` to the CLI command above or enter `http://<ESP32_IP>` in the Web GUI.

### Option 4: Automated Test Suite

Run the full 84-test suite:
```bash
python -m pytest -v
```

Run targeted test layers:
```bash
python -m pytest tests/unit -v
python -m pytest tests/integration -v
python -m pytest tests/e2e -v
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
