# Smart Elevator Allocation System

End-to-End Smart Elevator Allocation System built for **Introduction to Software Engineering (OOP/OOD — Assignment 3, Ariel University)** by **Ilay** and **Roie**.

The project delivers the complete engineering lifecycle: Software Requirements Specification ([docs/SRS.md](docs/SRS.md)) with Use-Case Diagram, formal online optimization formulation, High-Level and Low-Level Design, strict class JSON/CSV contract validation, a deterministic seeded traffic generator, an exact linear-kinematics discrete-event simulator with incremental live stepping, pluggable online allocation algorithms (FCFS, SCAN, and Smart Destination Dispatch), a **true live real-time WebSocket Web GUI** (with mid-run Call Injection and 3-Way Live Algorithm Race), standalone C++ firmware for **ESP32-S3** over WiFi HTTP/JSON (plus local PC loopback mock), reproducible multi-seed benchmarks, and a **100-test** automated suite.

---

## 12-Point Assignment Deliverables Map

| # | Official Assignment Requirement (`I2SE_Exe3.docx`) | Delivered Artifact(s) |
|---|---|---|
| 1 | Clean, well-structured Git repository | Modular repository, Conventional Commits, feature branches, release tags, GitHub Actions CI ([.github/workflows/tests.yml](.github/workflows/tests.yml)) |
| 2 | Requirements (SRS + Use-Case Diagram) & formal optimization problem | [docs/SRS.md](docs/SRS.md), [docs/OPTIMIZATION_PROBLEM.md](docs/OPTIMIZATION_PROBLEM.md) |
| 3 | High-Level Design (Simulator + Web GUI + ESP32) | [docs/HLD.md](docs/HLD.md) (Mermaid component, sequence & WiFi topology diagrams) |
| 4 | Low-Level Design (classes, methods, parameters, diagrams) | [docs/LLD.md](docs/LLD.md) (3 Mermaid class diagrams & car finite-state machine synced 1-to-1 with code) |
| 5 | Real-time online Destination Dispatch algorithm vs. baselines | [src/algorithms/smart_dd.py](src/algorithms/smart_dd.py), [fcfs.py](src/algorithms/fcfs.py), [scan.py](src/algorithms/scan.py) |
| 6 | Class-agreed JSON simulation parameters & strict validation | [contracts/CONTRACT.md](contracts/CONTRACT.md), [elevator-contract.schema.json](contracts/elevator-contract.schema.json), [src/validation/contract_validator.py](src/validation/contract_validator.py) |
| 7 | Time-based `requests.csv` & deterministic auto-generator | [src/generator/request_generator.py](src/generator/request_generator.py) (`python main.py generate`) |
| 8 | Discrete-event live simulator + animated WebSocket GUI | [src/simulator/engine.py](src/simulator/engine.py), [src/web/live_session.py](src/web/live_session.py), [src/web/app.py](src/web/app.py), [src/web/static/](src/web/static/) (`python main.py web`) |
| 9 | Dedicated standalone Testing Strategy + full pytest suite | [docs/TESTING.md](docs/TESTING.md) + `tests/` (**100 tests, 92% line coverage** of `src/`) |
| 10 | `output.csv` (`ASSIGN`, `PICKUP`, `DROPOFF` at door-open) | [src/simulator/metrics_collector.py](src/simulator/metrics_collector.py) |
| 11 | Smart DD in C++ for **ESP32-S3** + live WiFi HTTP bridge & mock | [firmware/](firmware/), [firmware/README.md](firmware/README.md), [src/esp32/](src/esp32/) (`python main.py esp32-mock`) |
| 12 | Empirical benchmarks, comparative analysis & conclusions | [docs/RESULTS.md](docs/RESULTS.md), [src/simulator/benchmark.py](src/simulator/benchmark.py) (`python main.py benchmark`) |

---

## Results Summary

Mean total journey time per passenger (`DROPOFF - ASSIGN`, anchored to each passenger's original call including any full-car retries), 80 requests over 720 s (moderate load), averaged across 4 traffic profiles × 20 paired seeds. Negative change = Smart DD is faster.

| Building | FCFS (s) | SCAN (s) | Smart DD (s) | Δ vs FCFS | Δ vs SCAN | Seeds won vs FCFS |
|---|---:|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 cars) | 40.1 | 39.8 | **35.3** | -12.0% | -11.4% | 78/80 |
| Skyline Express Tower (3 zoned cars) | 55.7 | 55.2 | **52.1** | -6.5% | -5.7% | 71/80 |
| Ariel Tower (`example.config.json`) | 103.2 | 109.5 | **99.9** | -3.2% | -8.8% | 46/80 |

- **Multi-car Destination Dispatch advantage:** At peak load (`--duration 240`), Smart DD cuts total journey time by **19.0–27.7%** on the 4-car tower, winning **`80/80` seeds** against both FCFS and SCAN, driven primarily by shorter ride times (fewer intermediate stops).
- **Zoned high-rise:** Consistent gains (`-6.5%` moderate, `-5.1%` to `-10.9%` peak) while cutting peak `morning_up_peak` full-car retries from `60` (FCFS) / `69` (SCAN) down to `6`.
- **Single-car bottleneck (Ariel Tower):** Most trips can only use `E1`; Smart DD still improves directional peaks (`-6.3%` morning, `-4.5%` evening) and cuts morning retries almost in half (`36` vs `70`), while `mixed` traffic stays within `0.5%` of FCFS.
- **Ablation:** Disabling hand-tuned heuristics (`smart_dd_pure`) changes macro-averages by `<= 0.1 s` (`62.5 s` vs `62.4 s` moderate), proving the gain comes from the simulated marginal-cost LOOK rollout itself.
- **ESP32-S3 firmware & live WiFi integration:** Compiled cleanly via PlatformIO for **`esp32s3`** (`esp32-s3-devkitc-1`, 4 MB `dio` Flash, Native USB CDC: **RAM `14.7%`**, **Flash `75.2%`**, zero compiler warnings) and `esp32dev` fallback (`RAM: 15.4%`, `Flash: 76.5%`). Live WebSocket runs fire `POST /allocate` and `POST /state` strictly on the live simulation clock (surfacing live RTT in ms) so ESP32-S3 Serial Monitor logs (`IP` / `WIFI` / `TEST` + live allocs) match on-screen elevator motion in real time.

Full tables (moderate & peak loads, ± std, Wait/Ride/Median/P95/Max, ablation, ESP32-S3 build footprints, limitations): [docs/RESULTS.md](docs/RESULTS.md).

### Verification Scope & Limitations
- **Automated CI vs. Physical ESP32-S3 Hardware:** The C++ firmware in [firmware/](firmware/) compiles cleanly with zero warnings for **`esp32s3`** (`esp32-s3-devkitc-1`, see [docs/RESULTS.md, Section 5.1](docs/RESULTS.md#51-embedded-firmware--esp32-s3-hardware-integration)). Automated `pytest` / GitHub Actions verify the full HTTP/JSON + live WebSocket bridge against `RunningESP32MockServer`.
- Simulator modeling assumptions (fixed 75 kg passenger mass, no door reopening, etc.) are documented in [docs/OPTIMIZATION_PROBLEM.md, Section 6](docs/OPTIMIZATION_PROBLEM.md#6-modeling-assumptions-and-limitations).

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

> **Windows PowerShell Tip:** If script execution is restricted, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or invoke Python directly via `.\.venv\Scripts\python.exe` (e.g., `.\.venv\Scripts\python.exe main.py web`).

**Step 4 — Install dependencies inside the active environment:**
```bash
python -m pip install -r requirements.txt
```

---

All commands below assume the `.venv` virtual environment is active.

### Option 1: Live Real-Time Web GUI (Recommended)
```bash
python main.py web --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000** in your browser *(press `Ctrl+C` in the terminal to stop the server)*:
- **True Live Real-Time Single Simulation (`/ws/simulate`)**: Select from 3 validated presets (or upload custom `config.json` / `requests.csv`), pick an algorithm (`smart_dd`, `scan`, `fcfs`, or `esp32` for **ESP32-S3**), and click **Start Live Simulation**. Requests are allocated strictly when the live simulation clock reaches `request.time_s` (default **`1x` true real time**, switchable to `2x / 5x / 10x / 20x`, with `Pause / Resume / Stop`).
- **Live Call Injection**: Mid-simulation, choose `From Floor` → `To Floor` and click **Call Now** to inject a brand-new passenger live — immediately invoking `algorithm.allocate()` (including on physical **ESP32-S3** hardware over WiFi!) and appending live events to the Event Log and `output.csv`.
- **Live 3-Way Algorithm Race (`/ws/race`)**: Click **Start Live 3-Way Race** to watch **FCFS vs. SCAN vs. Smart Destination Dispatch** step in lockstep in real time side-by-side with a dynamically updating KPI leaderboard.
- **Contract CSV Export**: Download `CONTRACT.md`-compliant `requests.csv` and Section-12 `output.csv` directly once a live run completes or is stopped.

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
Valid `--algorithm` values: `smart_dd` *(default)*, `smart_dd_pure`, `scan`, `fcfs`, `esp32`.

**Step 3 — Run the multi-seed benchmark (3 buildings × 4 profiles × 20 seeds × 4 algorithms):**
```bash
python main.py benchmark
```
Defaults: `--count 80 --duration 720` (moderate load) and seeds `1..20`. Use `--duration 240` for peak load, `--seeds 1,2,3` for a quick run, and `--markdown-out output/benchmarks.md` to save the tables.

> **CLI Help Tip:** Run `python main.py --help` or `python main.py <command> --help` to inspect every flag and default value.

### Option 3: ESP32-S3 Integration (Local Mock & Physical Hardware)

Make sure `output/requests.csv` has been generated first (**Option 2, Step 1**), and ensure **both terminals have `.venv` activated**.

**Terminal 1 — Start the local ESP32 loopback HTTP server:**
```bash
python main.py esp32-mock --host 127.0.0.1 --port 8081
```

**Terminal 2 — Run the simulator delegating real-time allocations to the mock ESP32:**
```bash
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/esp32_output.csv --algorithm esp32 --esp32-url http://127.0.0.1:8081
```

- **Connect via Live Web GUI**: With Terminal 1 running (or a physical ESP32-S3 on WiFi), launch the Web GUI (`python main.py web`), select **ESP32-S3 Remote (WiFi HTTP)**, enter `http://127.0.0.1:8081` (or `http://<ESP32_IP>`), and click **Start Live Simulation** to see live allocations, Call Injection, and real-time RTT in ms.
- **Connect to Physical ESP32-S3 Hardware**: Copy `firmware/include/secrets.h.example` to gitignored `firmware/include/secrets.h`, flash `firmware/` onto your **ESP32-S3** (`pio run -e esp32s3 -t upload`), open `pio device monitor` (press `RST` or type `IP` / `WIFI` / `TEST`; see [firmware/README.md](firmware/README.md)), and pass `--esp32-url http://<ESP32_IP>` in CLI or the Web GUI.

### Option 4: Automated Test Suite

Run the full test suite (**100 tests, 0 failures, 0 warnings**):
```bash
python -m pytest -v
```

With line coverage (**92%** across `src/`):
```bash
python -m pytest --cov=src
```

Run targeted test layers by directory or pytest marker:
```bash
python -m pytest -v -m unit
python -m pytest -v -m contract
python -m pytest -v -m integration
python -m pytest -v -m e2e
```

---

## Project Architecture & Directory Structure

```text
smart-elevator-system/
├── .github/workflows/tests.yml          # CI: pytest + coverage on Python 3.11 / 3.12
├── .gitignore                           # Excludes .venv, __pycache__, .vscode, secrets.h, temp outputs
├── LICENSE                              # Project license
├── README.md                            # Project overview, runbook, benchmarks & documentation index
├── main.py                              # Unified CLI (generate, simulate, benchmark, web, esp32-mock)
├── pyproject.toml                       # PEP 621 project metadata & pytest configuration
├── requirements.txt                     # Runtime & test dependencies
├── contracts/
│   ├── CONTRACT.md                      # Canonical class JSON/CSV contract specification
│   ├── elevator-contract.schema.json    # Draft 2020-12 JSON Schema (additionalProperties: false)
│   └── examples/example.config.json     # Verified Ariel Tower reference config
├── docs/
│   ├── SRS.md                           # Software Requirements Specification & Mermaid Use-Case Diagram
│   ├── OPTIMIZATION_PROBLEM.md          # Formal online Destination Dispatch problem definition
│   ├── HLD.md                           # High-Level Design & live WebSocket / ESP32-S3 architecture diagrams
│   ├── LLD.md                           # Low-Level Design, class diagrams, live stepping API & car state machine
│   ├── TESTING.md                       # Standalone Testing Strategy & 100-test traceability matrix
│   └── RESULTS.md                       # 20-seed empirical benchmarks, ablation, ESP32-S3 footprints & conclusions
├── firmware/                            # ESP32-S3 (default) / ESP32 C++ PlatformIO & Arduino Smart DD firmware
│   ├── platformio.ini                   # ESP32-S3 4MB DIO + Native USB default build, esp32dev fallback & ArduinoJson
│   ├── README.md                        # Safe secrets.h WiFi setup, Native USB flashing, IP/WIFI/TEST & REST API
│   ├── include/                         # config.h, secrets.h.example, models.h, kinematics.h, smart_dd.h
│   └── src/                             # smart_dd.cpp, main.cpp (REST server, auto-reconnect WiFi, IP/WIFI/TEST)
├── src/
│   ├── constants.py                     # Centralized UPPER_SNAKE_CASE constants (zero magic numbers)
│   ├── models/                          # Domain dataclasses (building, events, floor_set, metrics, presets)
│   ├── validation/                      # Draft 2020-12 Schema + all 8 Section-13 rules & CSV validator
│   ├── physics/                         # Exact trapezoidal/triangular KinematicsEngine
│   ├── generator/                       # Seeded deterministic RequestGenerator & 4 traffic profiles
│   ├── simulator/                       # SimulationEngine (batch & live stepping), ElevatorCar, EventQueue, Benchmark
│   ├── algorithms/                      # Strategy Pattern: FCFS, SCAN, Smart DD, Pure DD & AlgorithmFactory
│   ├── esp32/                           # ESP32Protocol, ESP32RemoteAlgorithm (with RTT) & RunningESP32MockServer
│   └── web/                             # FastAPI REST + WebSocket live sessions (live_session.py) + 60 FPS Canvas SPA
└── tests/
    ├── conftest.py                      # Shared pytest fixtures (example config dict, paths)
    ├── unit/                            # Models, validation, kinematics, generator, allocators, docs, AST audit
    ├── integration/                     # Simulator, live stepping/injection, baselines, Smart DD, edge cases & stress
    └── e2e/                             # FastAPI REST + WebSocket live API, CLI benchmark & ESP32 HTTP loopback
```

---

## Documentation Index

- [contracts/CONTRACT.md](contracts/CONTRACT.md) — Shared class JSON & CSV contract specification
- [docs/SRS.md](docs/SRS.md) — Software Requirements Specification, FR/NFR catalog & Use-Case Diagram
- [docs/OPTIMIZATION_PROBLEM.md](docs/OPTIMIZATION_PROBLEM.md) — Formal online Destination Dispatch problem & kinematic dynamics
- [docs/HLD.md](docs/HLD.md) — High-Level Design (Live WebSocket Simulator, Web GUI & ESP32-S3 WiFi architecture)
- [docs/LLD.md](docs/LLD.md) — Low-Level Design (Class diagrams, live stepping API, WebSocket schemas & state machine)
- [docs/TESTING.md](docs/TESTING.md) — Standalone Testing Strategy & 100-test traceability matrix
- [docs/RESULTS.md](docs/RESULTS.md) — Multi-seed empirical benchmarks, ESP32-S3 build footprints & conclusions
- [firmware/README.md](firmware/README.md) — ESP32-S3 4MB/Native-USB firmware setup (`secrets.h`), flashing, `IP`/`WIFI`/`TEST`, REST API & troubleshooting
