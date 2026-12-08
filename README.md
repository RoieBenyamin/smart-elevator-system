# Smart Elevator Allocation System

End-to-End Smart Elevator Allocation System built for **Introduction to Software Engineering (OOP/OOD — Assignment 3, Ariel University)** by **Ilay** and **Roie**.

The project contains: the class JSON/CSV contract with a validator, a seeded request generator, a discrete-event simulator with trapezoidal/triangular motion, three allocation algorithms (FCFS, SCAN and Smart Destination Dispatch, a minimum marginal cost insertion method), a Web GUI with a side-by-side algorithm race, and an HTTP bridge with C++ firmware for an ESP32.

---

## 12-Point Assignment Deliverables Map

| # | Official Assignment Requirement (`I2SE_Exe3.docx`) | Delivered Artifact(s) |
|---|---|---|
| 1 | Clean, well-structured Git repository | Modular repository, Conventional Commits, feature branches, release tags `v0.1.0-design`–`v1.0.0-final`, CI on every push ([.github/workflows/tests.yml](.github/workflows/tests.yml)) |
| 2 | Formal definition of the online optimization problem | [docs/OPTIMIZATION_PROBLEM.md](docs/OPTIMIZATION_PROBLEM.md) |
| 3 | High-Level Design (Simulator + Web GUI + ESP32) | [docs/HLD.md](docs/HLD.md) (Mermaid architecture & sequence diagrams) |
| 4 | Low-Level Design (classes, methods, parameters, diagrams) | [docs/LLD.md](docs/LLD.md) (with 3 Mermaid class diagrams & car state machine) |
| 5 | Real-time online Destination Dispatch algorithm vs. baselines | [src/algorithms/smart_dd.py](src/algorithms/smart_dd.py), [fcfs.py](src/algorithms/fcfs.py), [scan.py](src/algorithms/scan.py) |
| 6 | Class-agreed JSON simulation parameters & strict validation | [contracts/CONTRACT.md](contracts/CONTRACT.md), [elevator-contract.schema.json](contracts/elevator-contract.schema.json), [src/validation/contract_validator.py](src/validation/contract_validator.py) |
| 7 | Time-based `requests.csv` & deterministic auto-generator | [src/generator/request_generator.py](src/generator/request_generator.py) (`python main.py generate`) |
| 8 | Discrete-event simulator + animated Web GUI | [src/simulator/engine.py](src/simulator/engine.py), [src/web/app.py](src/web/app.py), [src/web/static/](src/web/static/) (`python main.py web`) |
| 9 | Dedicated standalone Testing Strategy + full pytest suite | [docs/TESTING.md](docs/TESTING.md) + `tests/` (87 tests, 93% line coverage of `src/`) |
| 10 | `output.csv` (`ASSIGN`, `PICKUP`, `DROPOFF` at door-open) | [src/simulator/metrics_collector.py](src/simulator/metrics_collector.py) |
| 11 | Smart DD in C++ for ESP32 + WiFi HTTP bridge & mock (verified on physical ESP32-C6 over WiFi) | [firmware/](firmware/), [firmware/README.md](firmware/README.md), [src/esp32/](src/esp32/) (`python main.py esp32-mock`) |
| 12 | Empirical benchmarks, comparative analysis & conclusions | [docs/RESULTS.md](docs/RESULTS.md), [src/simulator/benchmark.py](src/simulator/benchmark.py) (`python main.py benchmark`) |

---

## Results Summary

Mean total journey time per passenger (`DROPOFF - ASSIGN`, including any full-car retries), 80 requests over 720 s, mean over 4 traffic profiles and 20 seeds. Negative change = Smart DD is faster.

| Building | FCFS (s) | SCAN (s) | Smart DD (s) | Δ vs FCFS | Δ vs SCAN | Seeds won vs FCFS |
|---|---:|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 cars) | 40.8 | 43.5 | **36.5** | -10.5% | -16.1% | 79/80 |
| Skyline Express Tower (3 zoned cars) | 55.5 | 57.5 | **52.8** | -4.9% | -8.2% | 67/80 |
| Ariel Tower (`example.config.json`) | 107.8 | 113.9 | **105.8** | -1.9% | -7.2% | 37/80 |

- With several cars that can serve the same trips, Smart DD is better in almost every seed; the gain comes mostly from shorter rides.
- In Ariel Tower most trips can only use `E1`, so there is little to choose, and Smart DD is **not** reliably better than FCFS (it wins 37 of 80 runs).
- Turning off the hand-tuned heuristic bonuses changes the result by less than 1 s: the gain comes from the marginal-cost calculation itself.
- **Physical ESP32-C6 hardware verification:** Running the C++ firmware on a real **ESP32-C6** over 2.4 GHz WiFi produced **byte-for-byte identical `output.csv`** to Python `smart_dd` on Ariel Tower (45 requests, 140 rows, 5 retries, SHA-256 `86390e62...`), and achieved **0.25–1.03 ms** on-chip `allocate()` latency (median `0.82 ms`) on the 4-car Destination Dispatch Tower.

Full tables (both load levels, ± std, waiting/ride/P95, ablation, ESP32-C6 hardware telemetry, limitations): [docs/RESULTS.md](docs/RESULTS.md).

### Verification Scope & Limitations
- **Automated CI vs. Physical ESP32 Hardware.** The C++ firmware in [firmware/](firmware/) was compiled, flashed, and verified manually on a physical **ESP32-C6** board over WiFi (see [docs/RESULTS.md, section 5.1](docs/RESULTS.md#51-hardware-in-the-loop-verification-physical-esp32-c6)). Automated `pytest` / GitHub Actions runs do not compile the firmware and test the HTTP/JSON protocol via `RunningESP32MockServer` (the Python mock).
- Simulator simplifications (fixed 75 kg passengers, no door reopening, and others) are listed in [docs/OPTIMIZATION_PROBLEM.md, section 6](docs/OPTIMIZATION_PROBLEM.md#6-modeling-assumptions-and-limitations).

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

### Option 1: Web GUI (Recommended)
```bash
python main.py web --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000** in your browser *(press `Ctrl+C` in the terminal to stop the server)*:
- **Single Simulation**: Select from 3 validated preset buildings (or upload custom `config.json` / `requests.csv`), pick an algorithm (`smart_dd`, `scan`, `fcfs`, or `esp32`), and watch the animated cars with sliding doors, destination badges, live load meters, and step-by-step event logs.
- **3-Way Algorithm Race**: Click **Run 3-Way Algorithm Race** to watch **FCFS vs. SCAN vs. Smart Destination Dispatch** race side-by-side on identical requests with a live KPI leaderboard.
- **Live Traffic Generator**: Generate deterministic workloads across any traffic profile (`morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`) with configurable count, duration, and seed.
- **Contract CSV Export**: Download `CONTRACT.md`-compliant `requests.csv` and Section-12 `output.csv` files directly from the UI.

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

**Step 3 — Run the benchmark (3 buildings × 4 profiles × 20 seeds × 4 algorithms):**
```bash
python main.py benchmark
```
Defaults: `--count 80 --duration 720` (moderate load) and seeds `1..20`. Use `--duration 240` for the peak-load run, `--seeds 1,2,3` for a quick run, and `--markdown-out output/benchmarks.md` to save the tables.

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

Run the full test suite (87 tests):
```bash
python -m pytest -v
```

With coverage:
```bash
python -m pytest --cov=src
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
├── .github/workflows/tests.yml          # CI: pytest + coverage on Python 3.11 / 3.12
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
│   ├── TESTING.md                       # Testing strategy & test traceability matrix
│   └── RESULTS.md                       # Benchmarks, ablation, limitations & conclusions
├── firmware/                            # ESP32 C++ PlatformIO/Arduino Smart DD firmware
│   ├── platformio.ini                   # ESP32 build & ArduinoJson dependency config
│   ├── README.md                        # Flashing, WiFi setup & BLE extension notes
│   ├── include/                         # config.h, models.h, kinematics.h, smart_dd.h
│   └── src/                             # smart_dd.cpp, main.cpp (REST server + Serial self-test)
├── src/
│   ├── constants.py                     # Named constants
│   ├── models/                          # Domain dataclasses & shared validated presets
│   ├── validation/                      # Draft 2020-12 Schema + all 8 Section-13 rules & CSV validator
│   ├── physics/                         # Trapezoidal/triangular KinematicsEngine
│   ├── generator/                       # Seeded deterministic RequestGenerator & 4 traffic profiles
│   ├── simulator/                       # Discrete-event SimulationEngine, ElevatorCar, Metrics & BenchmarkRunner
│   ├── algorithms/                      # Strategy Pattern: FCFS, SCAN, Smart DD & AlgorithmFactory
│   ├── esp32/                           # ESP32Protocol, ESP32RemoteAlgorithm & RunningESP32MockServer
│   └── web/                             # FastAPI backend + Canvas/SVG Web GUI & race UI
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
