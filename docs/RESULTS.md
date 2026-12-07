# Benchmark Results and Conclusions

Assignment 3, deliverable #12. Every number below is produced by the commands in section 1 and can be reproduced exactly.

## 1. Method

**Algorithms**
1. `fcfs`: First-Come, First-Served (ETA at the tail of a FIFO queue).
2. `scan`: one-way sweep with hall-call pickup ETA.
3. `smart_dd`: Smart Destination Dispatch, minimum marginal cost insertion (see [OPTIMIZATION_PROBLEM.md](OPTIMIZATION_PROBLEM.md)).
4. `smart_dd_pure`: ablation. The same algorithm with the heuristic adjustments switched off (destination grouping bonus, zone weight, idle-lobby bias), so the cost is the simulated marginal cost only.

**Buildings** (all validated against the contract schema and the Section-13 rules)
1. **Destination Dispatch Tower**: 4 identical cars, floors `0..20`, office.
2. **Ariel Tower**: `contracts/examples/example.config.json`. `E1` serves `-2..20` (0.8 floors/s); `E2` serves only `0, 10..20` (1.2 floors/s). Most trips can only use `E1`.
3. **Skyline Express Tower**: 3 zoned cars, floors `-1..24`.

**Traffic**: profiles `morning_up_peak`, `evening_down_peak`, `mixed`, `stress_test`. Each run has 80 requests. Two load levels:
- **Moderate**: arrivals over 720 s (about 6.7 requests per minute). This is the default.
- **Peak**: arrivals over 240 s (20 requests per minute). Ariel Tower is saturated at this load (see section 4).

**Seeds**: 20 seeds (`1..20`). All algorithms get the identical request stream for a given seed, so results are compared seed by seed (paired).

**Metric**: everything is measured **per passenger** (see section 2).
- Total journey time = `DROPOFF - ASSIGN` (primary objective).
- Waiting time = `PICKUP - ASSIGN`.
- Ride time = `DROPOFF - PICKUP`.
- Tables report the mean over the 20 seeds of each run's average, ± the sample standard deviation between seeds.

```bash
python main.py benchmark                 # moderate load (720 s), 20 seeds
python main.py benchmark --duration 240  # peak load
```

## 2. How a full-car retry is counted

When the assigned car arrives full, the passenger sends a new request with a new `request_id` (`CONTRACT.md` Section 9), for example `R7_retry1`. Computing the metrics per `request_id` straight from `output.csv` would start a new clock at every retry and lose the time the passenger already waited. That understates the cost of algorithms that cause many retries.

We therefore attach every retry to the passenger's original request:
- `ASSIGN` is the time of the original call.
- `PICKUP` and `DROPOFF` are those of the leg that actually carried the passenger.

With this definition total = waiting + ride holds for every passenger, so it also holds for the averages in the tables. Without retries it is identical to the per-`request_id` calculation from `output.csv`. The CLI, the Web GUI leaderboard and the benchmark all use this same definition (`MetricsCollector.request_metrics`).

## 3. Results at moderate load (default)

Mean total journey time in seconds. The Δ columns are the change in Smart DD's time relative to the baseline: **negative means Smart DD is faster**. "Wins" counts the seeds in which Smart DD had a lower average than the baseline on the same requests.

| Building | Profile | FCFS | SCAN | Smart DD | Smart DD (no heuristics) | Δ vs FCFS | Δ vs SCAN | Wins vs FCFS | Wins vs SCAN | Retries (FCFS/SCAN/DD) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 41.4 ± 3.4 | 47.7 ± 3.6 | **38.4 ± 2.4** | 38.6 ± 2.2 | -7.1% | -19.6% | 20/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 49.3 ± 4.0 | 47.0 ± 3.1 | **41.4 ± 3.7** | 41.9 ± 3.6 | -16.0% | -12.0% | 20/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `mixed` | 31.8 ± 1.3 | 35.7 ± 2.5 | 29.9 ± 2.0 | **29.6 ± 2.0** | -6.1% | -16.2% | 19/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 40.5 ± 4.3 | 43.6 ± 3.3 | 36.2 ± 3.0 | **36.0 ± 3.1** | -10.5% | -17.0% | 20/20 | 20/20 | 0/0/0 |
| Ariel Tower | `morning_up_peak` | 113.0 ± 15.6 | 119.1 ± 14.9 | **106.8 ± 15.1** | 107.1 ± 16.4 | -5.5% | -10.4% | 14/20 | 17/20 | 181/210/130 |
| Ariel Tower | `evening_down_peak` | 110.6 ± 14.7 | 118.2 ± 17.3 | **109.3 ± 17.0** | 110.2 ± 16.1 | -1.2% | -7.5% | 8/20 | 16/20 | 84/140/93 |
| Ariel Tower | `mixed` | **115.8 ± 12.4** | 120.1 ± 11.7 | 116.7 ± 13.0 | 116.6 ± 12.2 | +0.8% | -2.8% | 3/20 | 15/20 | 2/2/4 |
| Ariel Tower | `stress_test` | 92.0 ± 8.5 | 98.2 ± 8.8 | 90.2 ± 9.2 | **89.7 ± 9.3** | -2.0% | -8.1% | 12/20 | 17/20 | 0/1/0 |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 55.2 ± 4.8 | 57.8 ± 4.6 | 52.7 ± 4.3 | **52.7 ± 4.5** | -4.5% | -8.7% | 15/20 | 19/20 | 0/0/0 |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 60.7 ± 4.7 | 61.3 ± 4.4 | **56.6 ± 5.0** | 56.8 ± 4.7 | -6.8% | -7.6% | 18/20 | 17/20 | 0/1/0 |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 52.9 ± 5.4 | 56.1 ± 7.0 | 51.1 ± 4.5 | **51.0 ± 4.5** | -3.4% | -9.0% | 16/20 | 18/20 | 0/0/0 |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 53.1 ± 3.1 | 54.8 ± 3.7 | **50.7 ± 3.3** | 50.8 ± 3.6 | -4.6% | -7.5% | 18/20 | 18/20 | 0/0/0 |
| **Overall Macro-Average (12 scenarios)** | all | 68.0 | 71.6 | 65.0 | 65.1 | -4.4% | -9.3% | 183/240 | 217/240 | 267/354/227 |

Waiting, ride and P95 total time in seconds (means over seeds):

| Building | Profile | Wait (FCFS / SCAN / DD) | Ride (FCFS / SCAN / DD) | P95 total (FCFS / SCAN / DD) |
|---|---|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 14.7 / 18.2 / 15.9 | 26.7 / 29.5 / 22.5 | 74.5 / 97.1 / 66.3 |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 21.1 / 18.9 / 18.8 | 28.1 / 28.1 / 22.6 | 86.5 / 93.1 / 75.3 |
| Destination Dispatch Tower (4 Cars) | `mixed` | 12.9 / 15.6 / 12.8 | 18.9 / 20.1 / 17.2 | 56.3 / 72.4 / 52.9 |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 15.9 / 18.6 / 14.9 | 24.5 / 25.0 / 21.3 | 75.6 / 84.2 / 67.3 |
| Ariel Tower | `morning_up_peak` | 58.9 / 62.6 / 54.5 | 54.1 / 56.6 / 52.2 | 248.8 / 256.2 / 228.7 |
| Ariel Tower | `evening_down_peak` | 52.7 / 57.2 / 53.2 | 57.9 / 60.9 / 56.1 | 240.8 / 265.7 / 249.2 |
| Ariel Tower | `mixed` | 56.1 / 57.9 / 56.6 | 59.7 / 62.2 / 60.1 | 254.3 / 262.3 / 253.5 |
| Ariel Tower | `stress_test` | 44.2 / 46.6 / 43.6 | 47.8 / 51.6 / 46.6 | 184.1 / 203.9 / 182.7 |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 23.7 / 23.1 / 23.7 | 31.5 / 34.7 / 29.1 | 102.3 / 119.1 / 98.6 |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 26.1 / 24.5 / 25.0 | 34.6 / 36.8 / 31.5 | 113.0 / 127.6 / 108.6 |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 24.6 / 25.4 / 23.3 | 28.3 / 30.7 / 27.8 | 105.5 / 126.1 / 108.2 |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 24.0 / 24.4 / 23.1 | 29.1 / 30.4 / 27.6 | 98.2 / 114.5 / 98.2 |

```mermaid
xychart-beta
    title "Destination Dispatch Tower, moderate load: mean total time (s), lower is better"
    x-axis ["Morning", "Evening", "Mixed", "Stress"]
    y-axis "Mean total journey time (s)" 0 --> 60
    bar [41.4, 49.3, 31.8, 40.5]
    bar [47.7, 47.0, 35.7, 43.6]
    bar [38.4, 41.4, 29.9, 36.2]
```

*Bars per group, left to right: FCFS, SCAN, Smart DD.*

## 4. Results at peak load (`--duration 240`)

| Building | Profile | FCFS | SCAN | Smart DD | Smart DD (no heuristics) | Δ vs FCFS | Δ vs SCAN | Wins vs FCFS | Wins vs SCAN | Retries (FCFS/SCAN/DD) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Destination Dispatch Tower (4 Cars) | `morning_up_peak` | 83.5 ± 6.7 | 82.2 ± 5.9 | **70.0 ± 3.9** | 70.4 ± 3.5 | -16.1% | -14.8% | 20/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `evening_down_peak` | 96.5 ± 8.4 | 87.3 ± 8.2 | 71.0 ± 4.3 | **70.7 ± 4.6** | -26.3% | -18.6% | 20/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `mixed` | 89.8 ± 5.8 | 80.8 ± 7.3 | 66.7 ± 5.1 | **66.6 ± 4.6** | -25.8% | -17.5% | 20/20 | 20/20 | 0/0/0 |
| Destination Dispatch Tower (4 Cars) | `stress_test` | 78.9 ± 6.9 | 74.5 ± 7.0 | **60.1 ± 5.1** | 61.1 ± 4.9 | -23.9% | -19.4% | 20/20 | 20/20 | 0/0/0 |
| Ariel Tower | `morning_up_peak` | 195.4 ± 20.6 | 201.3 ± 23.9 | **187.6 ± 20.0** | 189.6 ± 20.2 | -4.0% | -6.8% | 12/20 | 17/20 | 984/1063/837 |
| Ariel Tower | `evening_down_peak` | 193.2 ± 31.5 | 202.3 ± 27.7 | **192.1 ± 29.7** | 193.3 ± 29.3 | -0.5% | -5.0% | 8/20 | 17/20 | 627/734/633 |
| Ariel Tower | `mixed` | **212.5 ± 24.4** | 222.6 ± 27.0 | 213.8 ± 27.7 | 215.6 ± 27.8 | +0.6% | -3.9% | 3/20 | 13/20 | 430/512/463 |
| Ariel Tower | `stress_test` | 161.2 ± 17.3 | 164.2 ± 20.2 | **159.0 ± 20.7** | 159.8 ± 20.9 | -1.4% | -3.2% | 7/20 | 14/20 | 219/236/216 |
| Skyline Express Tower (3 Zoned Cars) | `morning_up_peak` | 104.1 ± 6.6 | 102.7 ± 7.2 | **98.0 ± 8.2** | 98.4 ± 8.2 | -5.9% | -4.6% | 18/20 | 18/20 | 55/74/7 |
| Skyline Express Tower (3 Zoned Cars) | `evening_down_peak` | 116.2 ± 6.7 | 112.9 ± 8.2 | **103.7 ± 7.0** | 103.7 ± 7.0 | -10.8% | -8.1% | 20/20 | 17/20 | 100/133/45 |
| Skyline Express Tower (3 Zoned Cars) | `mixed` | 111.4 ± 8.7 | 113.3 ± 7.9 | **104.7 ± 7.4** | 104.9 ± 7.3 | -6.0% | -7.6% | 16/20 | 18/20 | 9/13/2 |
| Skyline Express Tower (3 Zoned Cars) | `stress_test` | 95.9 ± 5.1 | 93.5 ± 6.8 | **87.6 ± 5.3** | 87.7 ± 5.2 | -8.6% | -6.3% | 19/20 | 18/20 | 0/1/0 |
| **Overall Macro-Average (12 scenarios)** | all | 128.2 | 128.1 | 117.9 | 118.5 | -8.1% | -8.0% | 183/240 | 212/240 | 2424/2766/2203 |

At this load Ariel Tower is **saturated**: 80 passengers × 20 seeds = 1,600 passengers, and FCFS produces 984 full-car retries in `morning_up_peak`, so most passengers find a full car at least once. Queues grow throughout the run regardless of the allocation policy. The Ariel rows at peak load therefore measure the capacity of `E1` more than the quality of the algorithm, and should not be used to compare the algorithms.

## 5. Findings

1. **Smart DD helps most when it has a real choice of cars.** In the 4-car tower it beats both baselines in every seed of every profile, at both loads: 6–16% less total time than FCFS at moderate load and 16–26% at peak load. The gain comes mostly from ride time (e.g. 22.5 s vs 26.7 s and 29.5 s, morning, moderate), because passengers with nearby destinations share a car and the car makes fewer stops. Waiting time is similar to the baselines and sometimes slightly higher (morning: 15.9 s vs FCFS 14.7 s).
2. **Zoned building (Skyline): smaller but consistent gains.** 3–7% vs FCFS at moderate load, winning 15–18 of 20 seeds per profile. At peak load Smart DD also causes far fewer full-car retries (7 vs 55 and 74 in `morning_up_peak`).
3. **Ariel Tower: no reliable advantage over FCFS.** Most trips can only use `E1`, so for most requests there is nothing to choose. Against FCFS, Smart DD wins only 3–14 of 20 seeds per profile at moderate load, and in `mixed` FCFS is slightly better (+0.8%). The differences are much smaller than the seed-to-seed spread (± 12–17 s). Smart DD is consistently better than SCAN here (15–17 of 20 seeds).
4. **The heuristic adjustments add almost nothing.** The pure marginal-cost variant is within 1 s of full Smart DD in every moderate-load scenario and within 2 s at peak load (overall 65.1 s vs 65.0 s at moderate load), and in 6 of the 12 moderate scenarios it is slightly better. All these differences are far smaller than the seed-to-seed spread. The grouping effect is already captured by the simulated marginal cost: a car that already stops at `src` or `dst` gets no extra stop and therefore a lower cost. The extra bonuses (0.75–1.5 s) are small next to costs of 30–200 s. They are kept so the Python and C++ versions stay identical, but they should not be described as a source of the improvement.
5. **Allocation latency (Python).** Measured on the 3 presets (80 requests, peak load, 5 seeds; 1,396 allocations, ordinary laptop): median 0.19–0.24 ms per request, P95 0.34–0.53 ms, maximum 2.4 ms. The C++ firmware latency on an ESP32 has **not** been measured.

## 6. Limitations of this evaluation

- **Boarding times are drawn from one shared random stream in event order.** For the same seed, the same passenger can get a different boarding time under different algorithms. Part of the seed-to-seed difference is this noise, not the algorithm. Drawing a boarding time per passenger in advance (common random numbers) would make the comparison tighter.
- **The ESP32 has only been tested through the Python mock.** `RunningESP32MockServer` runs the Python `SmartDestinationDispatchAlgorithm` behind the same HTTP/JSON protocol. The loopback test therefore checks the protocol and the adapter, not the C++ code. The C++ firmware uses `float` instead of `double` and limits each car to 64 tracked passengers, so its decisions can differ from the Python version, especially in ties and under overload.
- Only the synthetic profiles of the request generator are used; there is no real building trace.
- Simulator assumptions (fixed passenger weight, door behavior and more) are listed in [OPTIMIZATION_PROBLEM.md, section 6](OPTIMIZATION_PROBLEM.md#6-modeling-assumptions-and-limitations).

## 7. Conclusions

The system implements all 12 parts of the assignment: the class contract and its validation, a request generator, a discrete-event simulator, three allocation algorithms behind one interface, a Web GUI, an HTTP bridge with ESP32 firmware, and an automated test suite (87 tests, 93% line coverage of `src/`).

On the question the assignment asks, minimizing total journey time, marginal-cost Destination Dispatch is clearly better than FCFS and SCAN when several cars can serve the same trips (4-car tower: better in every seed), modestly better in a zoned building, and no better than FCFS when a single car is the bottleneck (Ariel Tower). Most of the gain comes from shorter rides, not shorter waits.

**Possible next steps**
- Common random numbers for boarding times (see section 6).
- Unit tests for the C++ allocator compiled on the PC, checked against the Python results on the same scenarios.
- Moving idle cars toward floors where demand is expected (e.g. the lobby before the morning peak).
- A BLE transport for the firmware, using the same allocator class.
