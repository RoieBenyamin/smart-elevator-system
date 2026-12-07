# Empirical Benchmark Results & Conclusions (`docs/RESULTS.md`)

> **Assignment 3 — Deliverable #12 (Empirical Evaluation & Conclusions)**
> All results below are 100% deterministic and reproducible via a single CLI command (`python main.py benchmark`).

---

## 1. Experimental Methodology

To evaluate our primary online algorithm (**Smart Destination Dispatch — Minimum Marginal Cost Insertion**) fairly against classical baselines (**FCFS** and **SCAN**), we executed **180 complete discrete-event simulations** using identical `SimulationConfig` and `requests.csv` streams:

- **Algorithms Compared**:
  1. `fcfs` — First-Come, First-Served (FIFO queue tail ETA baseline).
  2. `scan` — One-Way Sweep (hall-call directional pickup ETA baseline).
  3. `smart_dd` — Smart Destination Dispatch (exact kinematic LOOK rollout + Minimum Marginal Cost Insertion + destination grouping + `BuildingMetadata` idle-lobby awareness).
- **Buildings Evaluated** (all validated against `CONTRACT.md` Schema + Section 13):
  1. **Destination Dispatch Tower (4 Cars, Floors `0..20`, Office)**: 4 homogeneous cars (`max_persons=16`, `v=1.0`, `a=0.4`) — isolates pure Destination Dispatch grouping gains.
  2. **Ariel Tower (`contracts/examples/example.config.json`, 2 Cars, Floors `-2..20`, Office)**: Official reference building with generalist `E1` (`-2..20`, `v=0.8`) and high-zone express `E2` (`[0, 10..20]`, `v=1.2`).
  3. **Skyline Express Tower (3 Zoned Cars, Floors `-1..24`, Mixed)**: Low-rise local `E1` (`-1..12`), high-rise express `E2` (`[0, 12..24]`), and full-range service car `E3` (`-1..24`).
- **Traffic Profiles**: `morning_up_peak`, `evening_down_peak`, `mixed`, and `stress_test`.
- **Workload & Seeds**: `80` requests over `240.0 s` averaged across **5 independent deterministic seeds** (`1, 7, 42, 100, 2026`).
- **Primary Objective (`CONTRACT.md` Section 12)**: Mean **Total Journey Time (`DROPOFF - ASSIGN`)**, decomposed into Waiting Time (`PICKUP - ASSIGN`), Ride Time (`DROPOFF - PICKUP`), 95th-percentile tail latency (`P95`), and Section-9 full-car overflow retries.

### Reproduce Every Number Locally
```bash
python main.py benchmark --count 80 --duration 240 --seeds 1,7,42,100,2026
```

---

## 2. Headline Benchmark Results (Primary Objective: Avg End-to-End Total Journey Time)

| Building | Traffic Profile | FCFS Total (s) | SCAN Total (s) | Smart DD Total (s) | Smart DD vs FCFS | Smart DD vs SCAN | Retries (FCFS/SCAN/DD) |
|---|---|---:|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 83.85 | 81.84 | **72.80** | **+13.2%** | **+11.0%** | 0 / 0 / **0** |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 99.21 | 94.86 | **71.52** | **+27.9%** | **+24.6%** | 0 / 0 / **0** |
| Destination Dispatch Tower (4 Cars) | `mixed` | 90.24 | 83.49 | **66.43** | **+26.4%** | **+20.4%** | 0 / 0 / **0** |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 75.53 | 68.71 | **59.80** | **+20.8%** | **+13.0%** | 0 / 0 / **0** |
| Ariel Tower (`example.config.json`) | `morning_up_peak` | 182.78 | 190.44 | **176.43** | **+3.5%** | **+7.4%** | 197 / 223 / **155** |
| Ariel Tower (`example.config.json`) | `evening_down_peak` | **177.27** | 186.57 | 179.51 | -1.3% | **+3.8%** | 133 / 171 / **131** |
| Ariel Tower (`example.config.json`) | `mixed` | 187.60 | 196.79 | **185.55** | **+1.1%** | **+5.7%** | 55 / 85 / 56 |
| Ariel Tower (`example.config.json`) | `stress_test` | 162.34 | 162.63 | **161.21** | **+0.7%** | **+0.9%** | 59 / 64 / **58** |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 105.93 | 104.86 | **101.58** | **+4.1%** | **+3.1%** | 20 / 20 / **5** |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 121.22 | 112.52 | **101.37** | **+16.4%** | **+9.9%** | 26 / 33 / **5** |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 112.88 | 112.36 | **109.77** | **+2.8%** | **+2.3%** | 0 / 0 / **0** |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 98.32 | 96.53 | **89.71** | **+8.8%** | **+7.1%** | 0 / 0 / **0** |
| **Overall Macro-Average (12 scenarios)** | **All Profiles** | **124.76** | **124.30** | **114.64** | **+8.1%** | **+7.8%** | **490 / 596 / 410** |

### Visual Comparison — 4-Car Destination Dispatch Tower (Avg Total Time in Seconds, Lower Is Better)

```mermaid
xychart-beta
    title "4-Car Office Tower: Avg Total Journey Time (s) — Lower is Better"
    x-axis ["Morning Peak", "Evening Peak", "Mixed", "Stress Test"]
    y-axis "Avg Total Journey Time (s)" 0 --> 110
    bar [83.85, 99.21, 90.24, 75.53]
    bar [81.84, 94.86, 83.49, 68.71]
    bar [72.80, 71.52, 66.43, 59.80]
```

*(Series order per category: Bar 1 = FCFS, Bar 2 = SCAN, Bar 3 = Smart Destination Dispatch.)*

---

## 3. Wait Time vs. Ride Time & Tail Latency (P95) Breakdown (All 12 Scenarios)

| Building | Profile | Wait (FCFS / SCAN / DD) | Ride (FCFS / SCAN / DD) | P95 Total (FCFS / SCAN / DD) |
|---|---|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 29.61 / **23.93** / 33.52 | 54.24 / 57.90 / **39.27** | 155.93 / 163.99 / **120.84** |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 46.23 / 40.23 / **33.26** | 52.98 / 54.63 / **38.26** | 164.40 / 166.65 / **123.38** |
| Destination Dispatch Tower (4 Cars) | `mixed` | 44.73 / 38.48 / **32.53** | 45.51 / 45.02 / **33.90** | 158.07 / 166.82 / **123.77** |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 33.71 / **25.94** / 28.36 | 41.81 / 42.78 / **31.43** | 132.62 / 134.14 / **105.67** |
| Ariel Tower (`example.config.json`) | `morning_up_peak` | 86.73 / **84.77** / 86.37 | **67.69** / 68.40 / 68.39 | 286.62 / **279.82** / 285.93 |
| Ariel Tower (`example.config.json`) | `evening_down_peak` | 66.06 / 65.31 / **63.20** | **78.67** / 79.48 / 79.55 | 285.75 / **281.22** / 295.46 |
| Ariel Tower (`example.config.json`) | `mixed` | 95.10 / 96.94 / **94.54** | 80.82 / 82.10 / **79.38** | 354.81 / 354.11 / **351.88** |
| Ariel Tower (`example.config.json`) | `stress_test` | 76.91 / 77.40 / **76.86** | 75.77 / **73.01** / 74.53 | 290.86 / **288.19** / 289.16 |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 46.33 / **45.47** / 46.02 | 58.74 / 58.18 / **55.23** | **183.06** / 198.74 / 186.46 |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 50.64 / 45.02 / **43.04** | 66.03 / 62.93 / **57.01** | 193.10 / 193.35 / **182.77** |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 54.44 / **51.99** / 52.56 | 58.44 / 60.37 / **57.21** | **213.35** / 226.88 / 225.84 |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 45.43 / **41.32** / 42.33 | 52.89 / 55.21 / **47.38** | 173.38 / 183.36 / **170.89** |

---

## 4. Key Analytical Findings

1. **The Destination Dispatch Trade-Off in Action (Wait vs. Ride)**:
   In the 4-Car Office Tower during `morning_up_peak`, SCAN gets passengers into a car slightly faster (`23.93 s` wait vs. `33.52 s` for Smart DD) because hall-call sweeps load passengers into whichever car arrives first at the lobby. However, that car ends up stopping at almost every floor (`57.90 s` average ride time). Smart Destination Dispatch intentionally waits slightly longer to group passengers heading to identical/adjacent floors into the same car, slashing Ride Time by **-18.63 s (`39.27 s`)**, cutting Total Journey Time by **-11.0% vs. SCAN** and **-13.2% vs. FCFS**, and reducing P95 tail latency by **-43.15 s**!
2. **Dramatic Gains Across All Traffic Patterns When Routing Freedom Exists**:
   - In the 4-car homogeneous tower, Smart DD wins **4 out of 4 profiles** with **13.2%–27.9% reduction vs. FCFS**, **11.0%–24.6% reduction vs. SCAN**, and **zero capacity-overflow retries**.
   - In the 3-car zoned express tower (Skyline), Smart DD again wins **4 out of 4 profiles** (**+2.8% to +16.4% vs. FCFS**; **+2.3% to +9.9% vs. SCAN**) while reducing overflow retries by **81% vs. SCAN** (`10` vs. `53`).
3. **Understanding Asymmetric Bottlenecks (`Ariel Tower` Reference Config)**:
   In `example.config.json`, `E2` skips floors `-2, -1, 1..9` (11 floors), leaving `E1` as the *sole* eligible elevator for ~65% of generated trips. When `80` requests arrive in `240 s`, `E1` saturates near physical throughput capacity regardless of allocation algorithm. Even under this severe structural bottleneck, Smart DD wins **3 out of 4 profiles**, reduces `morning_up_peak` Total Journey Time by **3.5% vs. FCFS / 7.4% vs. SCAN**, and cuts total Ariel Tower overflow retries from `543` (SCAN) down to **`400` (-26%)**.
4. **Hardware Parity (PC ↔ ESP32 WiFi)**:
   Running `SmartDestinationDispatchAlgorithm` remotely over WiFi HTTP/JSON (`ESP32RemoteAlgorithm` → `RunningESP32MockServer`) achieved **bit-for-bit identical `output.csv` and KPIs** to the in-process Python implementation, while our lightweight fixed-SRAM C++ `SmartDestinationDispatchAllocator` in `firmware/` replicates the exact same marginal-cost rollout on ESP32 microcontrollers in sub-millisecond per-request latency.

---

## 5. Assignment Conclusions & Future Extensions

We successfully designed, implemented, verified, and benchmarked a complete end-to-end Smart Elevator Allocation System satisfying all 12 Assignment 3 deliverables:
- **Strict Interoperability**: 100% compliance with `CONTRACT.md` Draft 2020-12 JSON Schema (`additionalProperties: false`), all 8 Section-13 semantic rules, exact `requests.csv` / `output.csv` formatting, integer `ElevatorState.floor`, and deterministic Section-9 retries.
- **Software Engineering & QA Discipline**: Modular SOLID OOP (`models`, `validation`, `physics`, `generator`, `simulator`, `algorithms`, `esp32`, `web`, `firmware`), zero magic numbers, mandatory `Input/Output` docstrings enforced via AST test, standalone [docs/TESTING.md](TESTING.md), and **84/84 passing automated tests** with 0 warnings.
- **Visual & Hardware Demonstrability**: Interactive 60 FPS HTML5 Canvas Web GUI with synchronized **FCFS vs. SCAN vs. Smart DD Algorithm Race** mode alongside plug-and-play ESP32 C++ firmware and local loopback testing.

### Recommended Future Extensions
- **Predictive Idle Repositioning**: Dispatch idle cars proactively toward statistically predicted demand floors (e.g., lobby pre-staging before 08:30 AM office arrival waves) using historical arrival-rate estimation.
- **BLE GATT Transport Option**: Add a Nordic UART BLE transport wrapper around the decoupled C++ `SmartDestinationDispatchAllocator` for WiFi-free field demonstrations.
- **Energy-Aware Multi-Objective Cost**: Incorporate motor regenerative braking / start-stop energy consumption alongside passenger journey time in the marginal-cost objective.
