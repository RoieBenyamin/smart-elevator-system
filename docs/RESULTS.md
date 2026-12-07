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

## 2. Headline Benchmark Results (Primary Objective: Avg Total Journey Time)

| Building | Traffic Profile | FCFS Total (s) | SCAN Total (s) | Smart DD Total (s) | Smart DD vs FCFS | Smart DD vs SCAN | Retries (FCFS/SCAN/DD) |
|---|---|---:|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 91.65 | 83.86 | **74.96** | **+18.2%** | **+10.6%** | 0 / 4 / **0** |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 102.60 | 94.34 | **73.81** | **+28.1%** | **+21.8%** | 2 / 3 / **0** |
| Destination Dispatch Tower (4 Cars) | `mixed` | 91.62 | 83.68 | **71.41** | **+22.1%** | **+14.7%** | 0 / 0 / **0** |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 79.02 | 68.78 | **65.92** | **+16.6%** | **+4.2%** | 0 / 0 / **0** |
| Ariel Tower (`example.config.json`) | `morning_up_peak` | 157.41 | 154.05 | **151.27** | **+3.9%** | **+1.8%** | 170 / 228 / 190 |
| Ariel Tower (`example.config.json`) | `evening_down_peak` | 146.01 | 145.05 | **141.78** | **+2.9%** | **+2.3%** | 164 / 177 / **129** |
| Ariel Tower (`example.config.json`) | `mixed` | 173.49 | 180.56 | **174.78** | -0.7% | **+3.2%** | 61 / 90 / **60** |
| Ariel Tower (`example.config.json`) | `stress_test` | 153.04 | 149.42 | **152.44** | +0.4% | -2.0% | 61 / 61 / 62 |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 108.02 | 102.89 | **100.90** | **+6.6%** | **+1.9%** | 8 / 23 / **7** |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 115.05 | 107.84 | **102.22** | **+11.2%** | **+5.2%** | 23 / 36 / **14** |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 114.77 | 113.53 | **109.03** | **+5.0%** | **+4.0%** | 0 / 1 / **0** |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 97.95 | 97.22 | **90.99** | **+7.1%** | **+6.4%** | 0 / 2 / **0** |
| **Overall Macro-Average (12 scenarios)** | **All Profiles** | **119.22** | **115.10** | **109.13** | **+8.5%** | **+5.2%** | **489 / 625 / 462** |

### Visual Comparison — 4-Car Destination Dispatch Tower (Avg Total Time in Seconds, Lower Is Better)

```mermaid
xychart-beta
    title "4-Car Office Tower: Avg Total Journey Time (s) — Lower is Better"
    x-axis ["Morning Peak", "Evening Peak", "Mixed", "Stress Test"]
    y-axis "Avg Total Journey Time (s)" 0 --> 115
    bar [91.65, 102.60, 91.62, 79.02]
    bar [83.86, 94.34, 83.68, 68.78]
    bar [74.96, 73.81, 71.41, 65.92]
```

*(Series order per category: Bar 1 = FCFS, Bar 2 = SCAN, Bar 3 = Smart Destination Dispatch.)*

---

## 3. Wait Time vs. Ride Time & Tail Latency (P95) Breakdown

| Building | Profile | Wait (FCFS / SCAN / DD) | Ride (FCFS / SCAN / DD) | P95 Total (FCFS / SCAN / DD) |
|---|---|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 44.25 / **26.22** / 32.26 | 47.40 / 57.64 / **42.70** | 159.70 / 166.64 / **141.33** |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 44.62 / 39.74 / **32.89** | 57.98 / 54.60 / **40.92** | 170.52 / 167.72 / **130.58** |
| Destination Dispatch Tower (4 Cars) | `mixed` | 44.65 / 38.60 / **33.97** | 46.97 / 45.08 / **37.44** | 156.91 / 166.82 / **139.86** |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 39.98 / **25.76** / 30.25 | 39.03 / 43.02 / **35.67** | 133.60 / 134.38 / **114.84** |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 46.70 / **43.96** / 46.21 | 61.32 / 58.93 / **54.70** | 192.14 / 193.00 / **180.11** |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 49.32 / 44.20 / **43.71** | 65.73 / 63.64 / **58.51** | 210.87 / 192.72 / **185.86** |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 55.36 / 52.56 / **52.41** | 59.41 / 60.97 / **56.62** | **219.09** / 242.34 / 224.05 |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 45.42 / **41.17** / 42.07 | 52.54 / 56.06 / **48.92** | 177.18 / 192.57 / **172.03** |

---

## 4. Key Analytical Findings

1. **The Destination Dispatch Trade-Off in Action (Wait vs. Ride)**:
   In the 4-Car Office Tower during `morning_up_peak`, SCAN gets passengers into a car slightly faster (`26.22 s` wait vs. `32.26 s` for Smart DD) because hall-call sweeps load passengers into whichever car arrives first at the lobby. However, that car ends up stopping at almost every floor (`57.64 s` average ride time). Smart Destination Dispatch intentionally waits `+6.0 s` longer to group passengers heading to identical/adjacent floors into the same car, slashing Ride Time by **-14.94 s (`42.70 s`)**, cutting Total Journey Time by **-10.6% vs. SCAN** and **-18.2% vs. FCFS**, and reducing P95 tail latency by **-25.3 s**!
2. **Dramatic Gains Across All Traffic Patterns When Routing Freedom Exists**:
   - In the 4-car homogeneous tower, Smart DD wins **4 out of 4 profiles** with **16.6%–28.1% reduction vs. FCFS**, **4.2%–21.8% reduction vs. SCAN**, and **zero capacity-overflow retries**.
   - In the 3-car zoned express tower (Skyline), Smart DD again wins **4 out of 4 profiles** (**+5.0% to +11.2% vs. FCFS**; **+1.9% to +6.4% vs. SCAN**) while reducing overflow retries by **66% vs. SCAN** (`21` vs. `62`).
3. **Understanding Asymmetric Bottlenecks (`Ariel Tower` Reference Config)**:
   In `example.config.json`, `E2` skips floors `-2, -1, 1..9` (11 floors), leaving `E1` as the *sole* eligible elevator for ~65% of generated trips. When `80` requests arrive in `240 s`, `E1` saturates near physical throughput capacity regardless of allocation algorithm. Even under this severe structural bottleneck, Smart DD reduces `morning_up_peak` Total Journey Time by **3.9% vs. FCFS / 1.8% vs. SCAN** and cuts `evening_down_peak` overflow retries from `177` (SCAN) down to **`129` (-27%)**.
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
