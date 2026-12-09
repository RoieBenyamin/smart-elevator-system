# Benchmark Results and Conclusions

Assignment 3, deliverable #12. Every number below is produced verbatim by the commands in Section 1 and can be reproduced deterministically.

## 1. Method

**Algorithms**
1. `fcfs`: First-Come, First-Served (ETA at the tail of a FIFO queue).
2. `scan`: One-way directional sweep with deduplicated hall-call pickup ETA.
3. `smart_dd`: Smart Destination Dispatch, Minimum Marginal Cost Insertion with exact LOOK kinematic rollout and `departed_floor` motion sync (see [OPTIMIZATION_PROBLEM.md](OPTIMIZATION_PROBLEM.md)).
4. `smart_dd_pure`: Ablation variant (`SmartDestinationDispatchAlgorithm(use_heuristic_adjustments=False)`). Same algorithm with hand-tuned heuristic adjustments disabled, so cost is purely the simulated marginal cost.

**Buildings** (all validated against Draft 2020-12 JSON Schema and all 8 Section-13 rules)
1. **Destination Dispatch Tower (4 Cars)**: 4 homogeneous cars, floors `0..20`, office.
2. **Ariel Tower**: [contracts/examples/example.config.json](../contracts/examples/example.config.json). `E1` serves `-2..20` (`0.8 floors/s`); `E2` serves only `0, 10..20` (`1.2 floors/s`). Most trips can only use `E1`.
3. **Skyline Express Tower (3 Zoned Cars)**: Low-rise local `E1`, high-rise express `E2`, and full-range service car `E3`, floors `-1..24`, mixed.

**Traffic**: profiles `morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`. Each run has 80 requests. Two load levels:
- **Moderate**: arrivals over 720 s (~6.7 requests/min). Default.
- **Peak**: arrivals over 240 s (20 requests/min). Ariel Tower is saturated at this load (see Section 4).

**Seeds**: 20 paired seeds (`1..20`). For each seed `s`, `BenchmarkRunner` passes `seed=s` to BOTH `RequestGenerator` and `SimulationConfig` (varying both arrivals and stochastic boarding draws across seeds while feeding identical requests to all 4 algorithms).

**Metrics**: measured **per passenger** (see Section 2):
- Total journey time = `DROPOFF - ASSIGN` (primary objective).
- Waiting time = `PICKUP - ASSIGN`.
- Ride time = `DROPOFF - PICKUP`.
- Tables report the mean over the 20 seeds of each run's average ± sample standard deviation across seeds, plus **Wait, Ride, Median (P50), P95, and Max** total journey times for BOTH load levels.

```bash
python main.py benchmark                 # moderate load (720 s), 20 seeds
python main.py benchmark --duration 240  # peak load (240 s), 20 seeds
```

## 2. How a Full-Car Retry Is Counted

When the assigned car arrives full, the passenger sends a new request with a new `request_id` (`CONTRACT.md` Section 9), e.g., `R7_retry1`. Computing metrics per `request_id` straight from `output.csv` would restart the clock at every retry and understate the true wait of algorithms that cause overflows.

We therefore anchor every retry to the passenger's original request:
- `ASSIGN` is the timestamp of the original call.
- `PICKUP` and `DROPOFF` are those of the leg that actually carried the passenger.

With this definition `total = waiting + ride` holds for every passenger and for every table average. Without retries it is identical to the per-`request_id` calculation from `output.csv`. The CLI, Web GUI leaderboard, and benchmark all use this same definition (`MetricsCollector.request_metrics`).

## 3. Results at Moderate Load (Default, 720 s)

Mean total journey time in seconds (mean ± std over 20 seeds). The Δ columns are Smart DD's change relative to each baseline: **negative means Smart DD is faster**. "Wins" counts seeds where Smart DD achieved a strictly lower average than the baseline on the same requests.

| Building | Profile | FCFS | SCAN | Smart DD | Smart DD (no heuristics) | Δ vs FCFS | Δ vs SCAN | Wins vs FCFS | Wins vs SCAN | Retries (FCFS/SCAN/DD) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 41.1 ± 3.3 | 43.4 ± 2.9 | 37.9 ± 2.7 | **37.8 ± 2.6** | -7.8% | -12.7% | 19/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 48.1 ± 4.2 | 44.3 ± 3.9 | **39.3 ± 2.3** | 39.7 ± 2.5 | -18.3% | -11.3% | 20/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `mixed` | 31.8 ± 1.9 | 32.6 ± 1.6 | 29.2 ± 1.8 | **29.1 ± 1.6** | -8.4% | -10.6% | 19/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 39.4 ± 3.5 | 38.9 ± 2.5 | **34.7 ± 2.3** | 34.8 ± 2.2 | -11.9% | -10.7% | 20/20 | 19/20 | 0/0/0 |
| Ariel Tower | `morning_up_peak` | 101.8 ± 10.9 | 109.8 ± 11.0 | **95.5 ± 9.0** | 96.6 ± 10.4 | -6.3% | -13.0% | 16/20 | 19/20 | 70/123/36 |
| Ariel Tower | `evening_down_peak` | 103.6 ± 12.2 | 108.7 ± 14.2 | **98.9 ± 9.8** | 99.2 ± 9.9 | -4.5% | -9.0% | 15/20 | 17/20 | 77/131/74 |
| Ariel Tower | `mixed` | **115.2 ± 12.8** | 119.5 ± 12.4 | 115.8 ± 12.4 | 115.9 ± 11.6 | +0.5% | -3.1% | 2/20 | 16/20 | 2/1/4 |
| Ariel Tower | `stress_test` | 92.0 ± 8.0 | 100.0 ± 10.3 | 89.2 ± 8.9 | **88.9 ± 9.4** | -3.1% | -10.8% | 13/20 | 20/20 | 0/0/0 |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 56.4 ± 4.2 | 56.2 ± 4.7 | **52.9 ± 3.6** | 53.0 ± 3.9 | -6.2% | -5.8% | 17/20 | 13/20 | 0/0/0 |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 61.9 ± 5.8 | 59.0 ± 5.0 | 56.3 ± 4.7 | **56.1 ± 4.6** | -9.1% | -4.6% | 20/20 | 17/20 | 0/0/0 |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 50.8 ± 4.0 | 52.1 ± 4.9 | **49.3 ± 4.2** | 49.3 ± 4.2 | -3.0% | -5.4% | 14/20 | 16/20 | 0/0/0 |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 53.6 ± 3.7 | 53.4 ± 4.0 | **49.7 ± 3.5** | 49.8 ± 3.5 | -7.2% | -6.9% | 20/20 | 19/20 | 0/0/0 |
| **Overall Macro-Average (12 scenarios)** | all | 66.3 | 68.1 | 62.4 | 62.5 | -5.9% | -8.4% | 195/240 | 216/240 | 149/255/114 |

Waiting, ride, median (P50), P95, and max total time in seconds at moderate load (means over 20 seeds):

| Building | Profile | Wait (FCFS / SCAN / DD) | Ride (FCFS / SCAN / DD) | Median total (FCFS / SCAN / DD) | P95 total (FCFS / SCAN / DD) | Max total (FCFS / SCAN / DD) |
|---|---|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 13.9 / 14.1 / 14.9 | 27.2 / 29.3 / 23.0 | 38.8 / 38.2 / 36.8 | 74.0 / 91.9 / 64.3 | 90.2 / 124.6 / 80.4 |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 20.2 / 17.2 / 17.5 | 27.8 / 27.1 / 21.8 | 45.2 / 39.4 / 37.3 | 85.6 / 85.3 / 68.7 | 101.6 / 116.1 / 90.8 |
| Destination Dispatch Tower (4 Cars) | `mixed` | 12.8 / 12.5 / 12.0 | 19.0 / 20.1 / 17.1 | 28.7 / 29.1 / 27.2 | 58.3 / 63.1 / 49.6 | 73.4 / 92.6 / 68.4 |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 15.2 / 14.1 / 13.9 | 24.2 / 24.8 / 20.9 | 35.4 / 34.4 / 31.7 | 71.9 / 76.3 / 60.5 | 93.2 / 105.6 / 76.4 |
| Ariel Tower | `morning_up_peak` | 51.2 / 56.5 / 47.2 | 50.6 / 53.3 / 48.3 | 88.0 / 93.3 / 84.1 | 214.5 / 241.7 / 202.0 | 263.4 / 306.3 / 261.2 |
| Ariel Tower | `evening_down_peak` | 45.6 / 47.4 / 42.6 | 58.1 / 61.3 / 56.3 | 91.1 / 91.8 / 86.2 | 217.4 / 237.2 / 206.5 | 265.8 / 297.9 / 265.1 |
| Ariel Tower | `mixed` | 55.7 / 58.1 / 56.2 | 59.5 / 61.4 / 59.5 | 96.4 / 100.3 / 96.7 | 250.8 / 259.9 / 252.6 | 298.1 / 315.2 / 307.7 |
| Ariel Tower | `stress_test` | 44.2 / 47.1 / 43.5 | 47.8 / 52.9 / 45.7 | 82.1 / 86.6 / 78.8 | 186.9 / 210.4 / 179.8 | 226.7 / 262.3 / 220.9 |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 24.4 / 21.3 / 23.0 | 32.0 / 34.8 / 29.9 | 51.4 / 49.2 / 49.6 | 107.2 / 117.1 / 96.9 | 139.3 / 171.0 / 129.3 |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 26.6 / 22.7 / 23.7 | 35.3 / 36.2 / 32.5 | 58.2 / 53.0 / 50.7 | 112.5 / 115.5 / 105.4 | 137.3 / 151.5 / 137.9 |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 23.1 / 22.7 / 23.1 | 27.7 / 29.4 / 26.2 | 45.2 / 43.2 / 43.4 | 101.8 / 116.8 / 97.9 | 128.3 / 153.9 / 125.9 |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 24.3 / 22.3 / 22.7 | 29.3 / 31.1 / 27.1 | 48.8 / 46.5 / 45.2 | 102.1 / 112.2 / 96.1 | 123.3 / 152.3 / 118.8 |

```mermaid
xychart-beta
    title "Destination Dispatch Tower, moderate load: mean total time (s), lower is better"
    x-axis ["Morning", "Evening", "Mixed", "Stress"]
    y-axis "Mean total journey time (s)" 0 --> 55
    bar [41.1, 48.1, 31.8, 39.4]
    bar [43.4, 44.3, 32.6, 38.9]
    bar [37.9, 39.3, 29.2, 34.7]
```

*Bars per group, left to right: FCFS, SCAN, Smart DD.*

## 4. Results at Peak Load (`--duration 240`)

| Building | Profile | FCFS | SCAN | Smart DD | Smart DD (no heuristics) | Δ vs FCFS | Δ vs SCAN | Wins vs FCFS | Wins vs SCAN | Retries (FCFS/SCAN/DD) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 83.2 ± 6.2 | 78.4 ± 6.2 | 67.3 ± 3.8 | **66.8 ± 4.2** | -19.0% | -14.2% | 20/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 95.5 ± 7.9 | 83.7 ± 6.7 | 69.3 ± 5.1 | **69.1 ± 4.1** | -27.4% | -17.2% | 20/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `mixed` | 87.7 ± 6.3 | 78.8 ± 6.1 | **63.4 ± 5.0** | 63.7 ± 4.8 | -27.7% | -19.5% | 20/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 79.5 ± 6.4 | 72.2 ± 6.1 | **57.7 ± 4.0** | 58.0 ± 3.6 | -27.5% | -20.2% | 20/20 | 20/20 | 0/0/0 |
| Ariel Tower | `morning_up_peak` | 183.4 ± 13.5 | 187.0 ± 14.8 | **175.0 ± 13.4** | 175.0 ± 13.5 | -4.6% | -6.4% | 15/20 | 18/20 | 720/818/600 |
| Ariel Tower | `evening_down_peak` | **196.8 ± 20.6** | 208.8 ± 25.9 | 198.5 ± 18.6 | 197.7 ± 18.8 | +0.9% | -4.9% | 9/20 | 14/20 | 789/915/778 |
| Ariel Tower | `mixed` | **210.9 ± 25.7** | 221.0 ± 27.3 | 211.5 ± 27.0 | 211.4 ± 27.3 | +0.3% | -4.3% | 3/20 | 11/20 | 421/501/443 |
| Ariel Tower | `stress_test` | 160.5 ± 17.0 | 164.5 ± 20.8 | **157.1 ± 18.5** | 157.4 ± 18.4 | -2.1% | -4.5% | 7/20 | 17/20 | 221/227/204 |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 104.5 ± 6.9 | 103.1 ± 7.2 | **96.2 ± 5.5** | 96.2 ± 5.5 | -8.0% | -6.7% | 18/20 | 16/20 | 60/69/6 |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 116.1 ± 8.5 | 113.6 ± 8.3 | 104.7 ± 10.2 | **104.1 ± 9.8** | -9.8% | -7.8% | 17/20 | 17/20 | 105/105/52 |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 104.6 ± 6.9 | 106.8 ± 7.4 | 99.3 ± 7.6 | **99.1 ± 7.8** | -5.1% | -7.0% | 15/20 | 19/20 | 0/8/1 |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 96.4 ± 5.2 | 93.5 ± 5.4 | 85.8 ± 5.3 | **85.8 ± 5.3** | -10.9% | -8.2% | 20/20 | 20/20 | 0/0/0 |
| **Overall Macro-Average (12 scenarios)** | all | 126.6 | 125.9 | 115.5 | 115.4 | -8.8% | -8.3% | 184/240 | 212/240 | 2316/2643/2084 |

Waiting, ride, median (P50), P95, and max total time in seconds at peak load (means over 20 seeds):

| Building | Profile | Wait (FCFS / SCAN / DD) | Ride (FCFS / SCAN / DD) | Median total (FCFS / SCAN / DD) | P95 total (FCFS / SCAN / DD) | Max total (FCFS / SCAN / DD) |
|---|---|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 31.0 / 22.5 / 29.3 | 52.2 / 56.0 / 38.0 | 81.4 / 73.7 / 66.8 | 152.1 / 151.0 / 119.5 | 180.6 / 186.5 / 145.3 |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 42.6 / 31.2 / 31.6 | 52.9 / 52.5 / 37.7 | 95.2 / 81.4 / 67.6 | 158.7 / 153.3 / 123.1 | 174.0 / 182.7 / 148.4 |
| Destination Dispatch Tower (4 Cars) | `mixed` | 42.6 / 32.9 / 30.8 | 45.1 / 45.8 / 32.6 | 89.5 / 71.6 / 59.9 | 146.5 / 162.6 / 115.6 | 173.9 / 214.3 / 153.2 |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 36.3 / 28.4 / 26.0 | 43.1 / 43.9 / 31.7 | 77.4 / 68.0 / 56.6 | 138.9 / 139.7 / 99.3 | 161.7 / 181.8 / 132.2 |
| Ariel Tower | `morning_up_peak` | 117.0 / 119.5 / 109.3 | 66.4 / 67.5 / 65.6 | 153.9 / 153.8 / 150.9 | 382.8 / 395.6 / 363.8 | 444.1 / 456.9 / 428.1 |
| Ariel Tower | `evening_down_peak` | 109.1 / 120.9 / 111.3 | 87.7 / 87.9 / 87.2 | 175.3 / 174.8 / 176.3 | 390.9 / 428.6 / 396.4 | 441.6 / 477.5 / 447.7 |
| Ariel Tower | `mixed` | 124.6 / 132.1 / 124.9 | 86.3 / 88.9 / 86.7 | 171.2 / 180.8 / 172.9 | 453.0 / 469.9 / 449.6 | 539.7 / 563.4 / 541.1 |
| Ariel Tower | `stress_test` | 87.0 / 88.5 / 84.5 | 73.5 / 76.0 / 72.6 | 139.4 / 140.9 / 134.5 | 332.9 / 345.6 / 329.9 | 408.8 / 420.3 / 408.7 |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 48.4 / 46.1 / 45.1 | 56.1 / 57.0 / 51.1 | 105.4 / 99.9 / 97.0 | 179.5 / 192.2 / 172.9 | 216.6 / 236.4 / 207.4 |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 52.8 / 49.0 / 47.3 | 63.3 / 64.7 / 57.4 | 118.2 / 113.5 / 102.5 | 192.2 / 199.3 / 191.9 | 225.4 / 237.9 / 228.9 |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 49.0 / 49.5 / 47.2 | 55.6 / 57.3 / 52.1 | 101.3 / 99.3 / 93.4 | 197.3 / 226.2 / 195.3 | 237.5 / 281.6 / 248.8 |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 45.1 / 41.9 / 40.4 | 51.3 / 51.6 / 45.4 | 95.1 / 87.8 / 82.1 | 169.6 / 183.1 / 156.5 | 208.7 / 232.1 / 202.1 |

At peak load Ariel Tower is **saturated**: across 80 passengers × 20 seeds (1,600 passengers), FCFS triggers 720–789 full-car retries in `morning_up_peak` / `evening_down_peak`, so queues grow continuously regardless of policy. Those Ariel peak rows measure `E1`'s physical throughput ceiling rather than allocation optimality.

## 5. Findings

1. **Smart DD delivers the largest gains when multiple cars compete for trips.** In the 4-car Destination Dispatch Tower it outperforms FCFS by **7.8–18.3%** at moderate load (winning `78/80` seeds) and **19.0–27.7%** at peak load (winning **`80/80` seeds** against BOTH FCFS and SCAN). Most of the improvement comes from dramatically shorter ride times (e.g., peak `morning_up_peak`: `38.0 s` ride vs `52.2 s` FCFS and `56.0 s` SCAN) and lower tail latency (P95 `119.5 s` vs `152.1 s`, Max `145.3 s` vs `180.6 s`), because grouping shared/nearby destinations eliminates unnecessary intermediate stops.
2. **Zoned building (Skyline Express Tower): consistent gains & far fewer retries.** Smart DD reduces mean total time by **3.0–9.1%** at moderate load (`71/80` seed wins vs FCFS) and **5.1–10.9%** at peak load (`70/80` vs FCFS), while cutting `morning_up_peak` peak-load full-car retries from `60` (FCFS) and `69` (SCAN) down to **`6`**.
3. **Ariel Tower: gains in directional peaks, parity in mixed bottleneck.** Because `E2` skips floors `1..9`, most trips are forced onto `E1`. Smart DD still reduces moderate `morning_up_peak` total time by `-6.3%` (`16/20` wins) and cuts retries from `70` (FCFS) / `123` (SCAN) to `36`, while in `mixed` traffic FCFS is marginally faster (`+0.5%`, well inside the `±12.4 s` seed spread). Against SCAN, Smart DD wins consistently (`72/80` moderate seeds).
4. **Pure marginal-cost simulation does the heavy lifting (ablation).** `smart_dd_pure` (heuristics disabled) matches full `smart_dd` within `1.1 s` across all 24 scenarios (overall `62.5 s` vs `62.4 s` moderate; `115.4 s` vs `115.5 s` peak). Destination grouping emerges organically from the LOOK rollout cost itself: adding a passenger to a car already stopping at `src` or `dst` avoids extra acceleration, deceleration, and door cycles.
5. **Real-time allocation latency (Python & ESP32-C6 hardware).** Measured in Python across the 3 presets (80 requests, peak load, 5 seeds; 1,396 allocations): median `0.19–0.24 ms`, P95 `0.34–0.53 ms`, max `2.4 ms`. Measured directly on a physical **ESP32-C6** (160 MHz RISC-V, 4-car Destination Dispatch Tower, 45 requests, timed via `micros()`): median **`0.82 ms`** (`822 µs`), mean **`0.76 ± 0.21 ms`**, P95 **`0.99 ms`**, max **`1.03 ms`** (`1,034 µs`) — see Section 5.1.

### 5.1 Hardware-in-the-Loop Verification (Physical ESP32-C6)

The standalone C++ firmware ([firmware/](../firmware/)) was compiled with PlatformIO (`espressif32 @ 9.0.0`, Arduino ESP32 `4.0.0`, `ArduinoJson @ 7.4.3`), flashed onto a physical **ESP32-C6** board (`esp32-c6-devkitm-1`, RISC-V 160 MHz, 320 KB RAM, 4 MB Flash), and driven end-to-end by the PC simulator over a 2.4 GHz WiFi HTTP/JSON link (`GET /health`, `POST /init`, `POST /allocate`, `POST /state`).

> **Build & Revision Note:** The physical ESP32-C6 live WiFi telemetry below was captured on commit `c09cb2e`. Subsequent audit refinements (`departed_floor` tracking, two-pass shadow reconciliation, `secrets.h` isolation, and strict `/init` input validation) were mirrored 1-to-1 into the C++ firmware and compiled cleanly with zero compiler warnings for both **`esp32c6`** (`RAM: 13.7%` / `44,940 B`, `Flash: 82.7%` / `1,084,119 B`) and **`esp32dev`** (`RAM: 15.4%` / `50,312 B`, `Flash: 76.3%` / `1,000,381 B`).

**1. Bit-Exact Output Parity (Ariel Tower, CLI over WiFi — Commit `c09cb2e`)**
Both Python (`--algorithm smart_dd`) and the physical ESP32-C6 (`--algorithm esp32 --esp32-url http://<ESP32_IP>`) ran on the exact same 45-request `morning_up_peak` stream (`contracts/examples/example.config.json`, `duration=180 s`, `seed=42`). Both outputs passed `ContractValidator` with zero errors and produced **byte-for-byte identical `output.csv` files**:

| Metric / Check | Python `smart_dd` | Physical ESP32-C6 (C++ / WiFi) | Match |
|---|---:|---:|:---:|
| Section-12 CSV rows (validated) | 140 | 140 | Exact |
| Completed passengers | 45 / 45 | 45 / 45 | Exact |
| Full-car overflow retries | 5 | 5 | Exact |
| Mean total journey time (`DROPOFF - ASSIGN`) | 118.25 s | 118.25 s | Exact |
| Mean waiting time (`PICKUP - ASSIGN`) | 60.14 s | 60.14 s | Exact |
| Mean ride time (`DROPOFF - PICKUP`) | 58.11 s | 58.11 s | Exact |
| P95 / Max total journey time | 215.89 s / 239.10 s | 215.89 s / 239.10 s | Exact |
| `output.csv` SHA-256 | `86390e62...66e12f5` | `86390e62...66e12f5` | **Byte-for-byte identical** |

**2. On-Chip Allocation Latency (Destination Dispatch Tower, 4 Cars, `micros()` Serial Telemetry)**
In a physical ESP32-C6 run on `Destination Dispatch Tower (4 Cars)` (45 requests `R1..R45` over ~160 s, all 4 cars `E1..E4` active), `allocator->allocate()` was timed directly on the chip via `micros()`:

| Requests (`n`) | Min | Mean ± Std | Median | P95 | Max |
|---:|---:|---:|---:|---:|---:|
| 45 | 250 µs (0.25 ms) | 756 ± 212 µs (0.76 ms) | 822 µs (0.82 ms) | 991 µs (0.99 ms) | 1,034 µs (1.03 ms) |

At `~0.76 ms` mean and `1.03 ms` peak per call, on-chip C++ allocation leaves >99.9% CPU headroom for real-time online scheduling.

## 6. Limitations of This Evaluation

- **Shared boarding-time random stream in event order.** Boarding times are drawn sequentially from `SimulationEngine`'s seeded RNG as events occur, so different algorithms can experience slightly different boarding draws for the same passenger. Pre-sampling boarding durations per passenger (common random numbers) would reduce paired variance even further.
- **Automated CI tests use the Python ESP32 mock.** Physical ESP32-C6 hardware parity and on-chip latency were verified manually over WiFi (Section 5.1), while `pytest` / GitHub Actions verify the HTTP/JSON protocol against `RunningESP32MockServer` because CI runners have no microcontroller attached. The C++ firmware uses 32-bit `float` rather than 64-bit `double` and caps active passengers per car at `64` (`MAX_ACTIVE_PASSENGERS`).
- **Synthetic traffic workloads.** Only the four synthetic generator profiles are benchmarked; real-world building traces are not included.
- **Simulator physical simplifications** (fixed 75 kg passengers, no door reopening, etc.) are detailed in [OPTIMIZATION_PROBLEM.md, Section 6](OPTIMIZATION_PROBLEM.md#6-modeling-assumptions-and-limitations).

## 7. Conclusions

The repository delivers all 12 assignment components plus full SRS documentation: the class JSON/CSV contract and validator, a seeded request generator, a discrete-event kinematic simulator, four allocation strategies behind one Strategy Pattern interface, an animated 60 FPS Web GUI with 3-way race mode, a WiFi HTTP/JSON bridge with standalone C++ ESP32 firmware, and a **94-test automated suite (94% line coverage of `src/`)**.

For the assignment's primary objective—minimizing passenger total journey time (`DROPOFF - ASSIGN`)—Minimum Marginal Cost Destination Dispatch outperforms both FCFS and SCAN decisively whenever multiple cars can serve overlapping trips (`-12.0%` moderate / `-25.4%` peak on the 4-car tower, winning `158/160` seeds against FCFS and `159/160` against SCAN), improves zoned high-rises while slashing full-car retries, and remains competitive even on single-car-bottlenecked Ariel Tower.

**Recommended Future Extensions**
- Common random numbers (per-passenger pre-sampled boarding draws) for tighter variance reduction.
- Host-compiled C++ unit tests in CI cross-checking `firmware/src/smart_dd.cpp` against Python `SmartDestinationDispatchAlgorithm`.
- Proactive idle-car lobby parking before anticipated peak periods.
- BLE GATT transport alongside WiFi HTTP reusing the decoupled `SmartDestinationDispatchAllocator`.
