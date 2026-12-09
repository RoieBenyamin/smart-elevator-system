# Formal Optimization Problem Definition

## 1. Problem Overview

The **Smart Elevator Allocation Problem (SEAP)** is a real-time (**online**), multi-agent **Destination Dispatch** scheduling problem. Unlike legacy elevator banks where passengers only press an "Up" or "Down" hall button, a Destination Dispatch kiosk captures each passenger's exact target floor `dst` at the instant they call an elevator from `src`.

Because both `src` and `dst` are known immediately upon request arrival, the central allocator (running either in the PC simulator or remotely on an ESP32 microcontroller over WiFi) can assign passengers heading to the **same or adjacent floors** to the same elevator car, which reduces intermediate stops, door cycles, and passenger journey time.

This specification follows [contracts/CONTRACT.md](../contracts/CONTRACT.md) and Assignment 3 (`I2SE_Exe3.docx`). Simplifications are listed in [section 6](#6-modeling-assumptions-and-limitations).

---

## 2. System State & Input Parameters

### 2.1 Building & Elevator Fleet (`SimulationConfig`)

Let a building configuration $\mathcal{B} = (F, E, M, \text{seed})$ consist of:
- **Building Floor Set**: $F \subset \mathbb{Z}$, finite and non-empty, specified either as a contiguous integer range $\{f_{\min}, \dots, f_{\max}\}$ with $f_{\max} \ge f_{\min}$, or as an explicit unique integer array. Negative integers denote basement floors and `0` denotes the ground floor.
- **Elevator Fleet**: $E = \{e_1, e_2, \dots, e_m\}$ ($m \ge 1$) with unique string identifiers `id`. Each elevator $e \in E$ has static parameters:
  - Serviceable floor subset: $F_e \subseteq F$, $|F_e| \ge 1$
  - Initial resting floor at $t = 0$: $f_{e,0} \in F_e$ (stationary, doors closed)
  - Passenger capacity limit: $C_e^{\text{persons}} \in \mathbb{Z}_{\ge 1}$ (`max_persons`)
  - Weight capacity limit: $C_e^{\text{kg}} \in \mathbb{R}_{>0}$ (`max_weight_kg`)
  - Door opening and closing durations: $t_e^{\text{open}} \ge 0$, $t_e^{\text{close}} \ge 0$ (`door_open_s`, `door_close_s`)
  - Kinematic limits: maximum speed $v_e^{\max} > 0$ (`max_speed_floors_per_s`) and symmetric constant acceleration/deceleration $a_e > 0$ (`acceleration_floors_per_s2`)
  - Stochastic per-passenger boarding/alighting duration:
    $$B_e \sim \max\!\left(b_e^{\min},\; \mathcal{N}(\mu_e, \sigma_e^2)\right), \quad \mu_e > 0,\; \sigma_e \ge 0,\; 0 \le b_e^{\min} \le \mu_e$$
    drawn deterministically from a dedicated RNG seeded by `seed`.
- **Optional Building Metadata** ($M$): `building_type` $\in \{\text{office}, \text{residential}, \text{hotel}, \text{hospital}, \text{mixed}\}$, `lobby_floor` $\in F$, `occupants` $\ge 0$, `timezone`, and `notes`.

### 2.2 Online Request Stream (`Request` / `requests.csv`)

A chronological stream of single-passenger requests $R = (r_1, r_2, \dots, r_n)$ arrives dynamically over simulation time $t \ge 0$. Each request $r_i = (\text{id}_i, t_i^{\text{assign}}, s_i, d_i)$ satisfies:
1. $t_i^{\text{assign}} \ge 0$ and requests are ordered by $(t_i^{\text{assign}}, \text{id}_i)$ ascending.
2. $s_i \in F$, $d_i \in F$, and $s_i \neq d_i$.
3. The eligible elevator set is non-empty (Contract Section 13, Rule #6):
   $$E(r_i) = \{\, e \in E \mid s_i \in F_e \;\land\; d_i \in F_e \,\} \neq \emptyset$$

### 2.3 Online Information Constraint

The allocator operates strictly **online**: at timestamp $t_i^{\text{assign}}$, the decision function $\pi$ observes only:
- Static building configuration $\mathcal{B}$,
- Past requests $\{r_1, \dots, r_i\}$ (including any ad-hoc calls injected live via `SimulationEngine.inject_request()` in the Web GUI) and prior assignments,
- Live sensor feedback snapshots `ElevatorState` received up to $t_i^{\text{assign}}$:
  $$S_e(t) = \bigl(\text{elevator\_id},\; t,\; f_e(t) \in \mathbb{Z},\; Q_e(t),\; p_e(t),\; w_e(t)\bigr)$$
  where $f_e(t)$ is strictly an integer (last passed floor while moving), $Q_e(t)$ is the ordered stop queue, $p_e(t)$ is onboard passenger count, and $w_e(t)$ is measured cabin load in kg.

Future requests $\{r_j \mid j > i\}$ are completely unknown to $\pi$. In live Web GUI mode (`/ws/simulate`, `/ws/race`), `SimulationEngine.step_until(t)` physically holds each scheduled request in the event queue until the live simulation clock reaches $t_i^{\text{assign}}$, guaranteeing true real-time online execution both locally and over WiFi to the ESP32-S3.

---

## 3. Kinematic & Operational Dynamics

### 3.1 Linear Kinematics (`CONTRACT.md` Section 7)

For a trip of floor distance $\Delta = |f_{\text{end}} - f_{\text{start}}| > 0$ starting and ending at zero velocity, elevator $e$ accelerates at $+a_e$ up to $v_e^{\max}$, cruises at $v_e^{\max}$ if distance permits, and decelerates symmetrically at $-a_e$:

- **Critical transition distance**:
  $$d_{\text{crit}}(e) = \frac{(v_e^{\max})^2}{a_e}$$
- **Travel time**:
  $$T_{\text{move}}(e, \Delta) = \begin{cases} 0 & \text{if } \Delta = 0 \\[6pt] \dfrac{\Delta}{v_e^{\max}} + \dfrac{v_e^{\max}}{a_e} & \text{if } \Delta \ge d_{\text{crit}}(e) \quad \text{(Trapezoidal profile)} \\[10pt] 2\sqrt{\dfrac{\Delta}{a_e}} & \text{if } 0 < \Delta < d_{\text{crit}}(e) \quad \text{(Triangular profile)} \end{cases}$$
- **Mid-flight minimum braking distance**: If elevator $e$ is currently travelling at speed $v \in (0, v_e^{\max}]$, it can only divert to an upcoming floor $f$ if the remaining distance satisfies:
  $$|f - x_e(t)| \ge d_{\text{brake}}(e, v) = \frac{v^2}{2 a_e}$$

### 3.2 Stop Service, Dwell Time & Output Timestamps (Section 12)

When elevator $e$ arrives at a scheduled stop floor $f$ at $t_{\text{arr}}$:
1. **Door Opening**: Doors open over $[t_{\text{arr}},\; t_{\text{open\_done}}]$ where $t_{\text{open\_done}} = t_{\text{arr}} + t_e^{\text{open}}$.
2. **Event Timestamping**: Per `CONTRACT.md` Section 12, every passenger alighting (`DROPOFF`) or boarding (`PICKUP`) during this stop is logged in `output.csv` at the door-open completion timestamp $t_{\text{open\_done}}$, so all rows sharing `(elevator_id, floor, time_s)` identify a single physical stop.
3. **Alighting-Before-Boarding & Capacity Check**:
   - Onboard passengers whose destination is $f$ exit first, each consuming an independent draw from $B_e$ and freeing cabin capacity.
   - Waiting passengers assigned to $e$ at floor $f$ attempt to board in chronological order $(t_i^{\text{assign}}, \text{id}_i)$. Passenger $r_i$ (with standard engineering mass $w_{\text{pax}} = 75.0\text{ kg}$) can board if and only if:
     $$p_e + 1 \le C_e^{\text{persons}} \quad \land \quad w_e + w_{\text{pax}} \le C_e^{\text{kg}}$$
   - Each boarding passenger consumes an independent draw from $B_e$.
4. **Door Closing**: After all alighting and boarding complete at $t_{\text{dwell\_done}}$, doors close over $[t_{\text{dwell\_done}},\; t_{\text{dwell\_done}} + t_e^{\text{close}}]$, after which the car departs to the next stop in $Q_e$.

### 3.3 Full-Elevator Overflow Re-Request Policy (`CONTRACT.md` Section 9)

If elevator $e$ arrives at $s_i$ and remains unable to admit passenger $r_i$ after alighting completes:
- The passenger immediately emits a fresh request $r_i'$ at $t_{\text{open\_done}}$ with deterministic retry identifier `<base_id>_retry<k>` (e.g. `R1_retry1`) up to a configured safety guard `MAX_OVERFLOW_RETRIES`.
- The allocator receives $r_i'$ as a new online request. Nothing guarantees that the chosen car will have room when it arrives; the passenger then retries again.

---

## 4. Decision Variables, Objective Function & Constraints

### 4.1 Decision Variables

For each arriving request $r_i$, the online allocator outputs an irrevocable assignment:
$$x_i = e(r_i) \in E(r_i)$$
encoded strictly as `Response = {"request_id": r_i.request_id, "elevator_id": e.id}`.

### 4.2 Objective Function (`CONTRACT.md` Section 12)

All times are measured **per passenger**. If the passenger's first car arrived full, they made one or more retry requests (Section 9) with new `request_id`s. For such a passenger, $t_i^{\text{assign}}$ is the time of the **original** call, and $t_i^{\text{pickup}}, t_i^{\text{dropoff}}$ are those of the leg that actually carried them. Without retries this is exactly the per-`request_id` calculation from `output.csv`; with retries it does not restart the clock, so an algorithm cannot look better by causing retries.
- **Waiting Time (`PICKUP - ASSIGN`)**: $W_i = t_i^{\text{pickup}} - t_i^{\text{assign}}$
- **Ride Time (`DROPOFF - PICKUP`)**: $U_i = t_i^{\text{dropoff}} - t_i^{\text{pickup}}$
- **Total Journey Time (`DROPOFF - ASSIGN`, Primary Objective)**:
  $$J_i = W_i + U_i = t_i^{\text{dropoff}} - t_i^{\text{assign}}$$

The objective is to minimize the **mean total journey time** over all passengers:
$$\min_{\pi} \; \bar{J}(\pi) = \frac{1}{|R|} \sum_{i=1}^{|R|} \left( t_i^{\text{dropoff}}(\pi) - t_i^{\text{assign}} \right)$$

- **Secondary KPIs** reported alongside $\bar{J}$: mean, median (P50), P95, and maximum of waiting time $W_i$, ride time $U_i$, and total journey time $J_i$ (with $\bar{J} = \bar{W} + \bar{U}$), plus the number of full-car overflow retries.

### 4.3 Hard Constraints

| # | Constraint | Mathematical Formulation | Contract Reference |
|---|---|---|---|
| C1 | Unique elevator IDs | $\forall e_a \neq e_b \in E:\; e_a.\text{id} \neq e_b.\text{id}$ | Section 13, Rule #1 |
| C2 | Floor subset containment | $\forall e \in E:\; F_e \subseteq F$ | Section 13, Rule #2 |
| C3 | Valid initial floor | $\forall e \in E:\; f_{e,0} \in F_e$ | Section 13, Rule #3 |
| C4 | Non-inverted floor range | $f_{\max} \ge f_{\min}$ | Section 13, Rule #4 |
| C5 | Valid boarding minimum | $\forall e \in E:\; 0 \le b_e^{\min} \le \mu_e$ | Section 13, Rule #5 |
| C6 | Servable non-trivial request | $s_i \neq d_i \;\land\; E(r_i) \neq \emptyset$ | Section 13, Rule #6 |
| C7 | Valid lobby floor | `lobby_floor` $\in F$ (when present) | Section 13, Rule #7 |
| C8 | Eligible assignment | $x_i \in E(r_i) \iff s_i \in F_{x_i} \land d_i \in F_{x_i}$ | Section 13, Rule #8 |
| C9 | Capacity & weight limits | $\forall e, t:\; p_e(t) \le C_e^{\text{persons}} \land w_e(t) \le C_e^{\text{kg}}$ | Section 7 & 9 |
| C10 | Causality & irrevocability | $t_i^{\text{assign}} \le t_i^{\text{pickup}} < t_i^{\text{dropoff}}$; assignment $x_i$ cannot be revoked | Section 10 & 12 |

---

## 5. Online Solution Strategy: Minimum Marginal Cost Destination Dispatch

### 5.1 Why Baseline Algorithms Underperform
- **FCFS (First-Come, First-Served)**: Dispatches elevators purely by earliest completion of existing FIFO order. Cars zig-zag across floors and stop at nearly every floor during peak hours.
- **SCAN (Elevator Sweep)**: Sweeps monotonically up and down, reducing directional reversals, but ignores destination clustering—two passengers bound for floor 12 may ride in different cars while each car stops at floors 4, 6, 8, 10, 12.

### 5.2 Smart Destination Dispatch (Minimum Marginal Cost Insertion)

Our primary algorithm (`SmartDestinationDispatchAlgorithm`) evaluates every eligible elevator $e \in E(r_i)$ by simulating the kinematic, door and expected boarding/alighting timeline of inserting $(s_i, d_i)$ into elevator $e$'s directional stop sequence $Q_e$:

1. **Candidates**: every $e \in E(r_i)$ is evaluated. Cars whose simulated route would leave a passenger unable to board receive the large overflow penalty $\Phi_{\text{overflow}}$ below, so they are chosen only if every eligible car would overflow.
2. **Route**: the car's route with $r_i$ added is built by the LOOK rule (serve all stops in the current direction, then reverse), with $s_i$ visited before $d_i$.
3. **Marginal Cost Evaluation**: Let $P_e^{\text{active}}$ be the set of all currently onboard and waiting passengers already committed to elevator $e$. Compute:
   $$\text{Cost}(e, r_i) = \underbrace{\bigl(\hat{t}_i^{\text{dropoff}}(e) - t_i^{\text{assign}}\bigr)}_{\text{New passenger total journey time}} \;+\; \underbrace{\sum_{p \in P_e^{\text{active}}} \max\Bigl(0,\; \hat{t}_p^{\text{dropoff, after}}(e) - \hat{t}_p^{\text{dropoff, before}}(e)\Bigr)}_{\text{Marginal delay imposed on existing passengers}} \;+\; \underbrace{\Phi_{\text{overflow}}(e, r_i)}_{\text{Capacity overflow penalty}} \;+\; \underbrace{\phi_{\text{heuristic}}(e, r_i)}_{\text{Small hand-tuned adjustments}}$$
   where $\hat{t}$ comes from simulating the car's LOOK route with `KinematicsEngine`, $t_e^{\text{open}} + t_e^{\text{close}}$ per stop and $\mu_e$ per boarding or alighting passenger. $\Phi_{\text{overflow}}$ adds 10,000 s for every projected boarding that would not fit, which effectively excludes cars that would arrive full. $\phi_{\text{heuristic}}$ is a sum of small constants: $-1.5$ s if the car already has a passenger going to $d_i$ ($-0.75$ s for an adjacent floor), $+0.25$ s per floor only this car serves (to keep specialised cars free), and $+0.5$ s for taking an idle car away from the lobby (×0.25 outside office buildings).
4. **Destination Grouping**: If elevator $e$ already plans to stop at $s_i$ and/or $d_i$, inserting $r_i$ adds no extra acceleration, deceleration or door cycle, only $\mu_e$ of boarding/alighting time. The simulated marginal cost is therefore lower for such a car, which is what groups passengers with shared origins and destinations. The ablation in [RESULTS.md](RESULTS.md) shows that this term does the work: removing $\phi_{\text{heuristic}}$ changes the average total time by less than 1 s at moderate load.
5. **Closed-Loop Sensor Sync**: Whenever the simulator or real elevator hardware publishes an `ElevatorState` message (`floor`, `queue`, `persons`, `load_kg`), the allocator reconciles its internal shadow model to absorb stochastic boarding variance or real-world delays.

### 5.3 Computational Cost

For $m$ eligible elevators, each with $P$ active passengers and a route of $L$ stops:
- For every eligible elevator the algorithm runs **2 LOOK rollouts** (the route without $r_i$ and with $r_i$ inserted), each $O(L \cdot P)$.
- Total per request: $O(m \cdot L \cdot P)$.
- Measured in Python on the 3 preset buildings (80 requests at peak load, 5 seeds, 1,396 allocations): median 0.19–0.24 ms per request, P95 0.34–0.53 ms, maximum 2.4 ms. On embedded **ESP32-S3** hardware (dual-core Xtensa LX7 240 MHz, 320 KB RAM, `firmware/src/smart_dd.cpp`), each `allocate()` executes in sub-millisecond time timed directly via `micros()`, well below typical inter-request intervals (seconds) and easily supporting true live real-time WiFi dispatch (see [RESULTS.md](RESULTS.md), Section 5.1).

---

## 6. Modeling Assumptions and Limitations

The simulator and the algorithm make the following simplifications. They apply equally to all algorithms, so the comparison stays fair, but absolute times would differ in a real building.

**Simulator**
1. **Fixed passenger weight.** Every passenger weighs 75 kg (`DEFAULT_PASSENGER_WEIGHT_KG`). The contract has `load_kg` but no per-passenger weight, so the weight limit and the person limit are checked with this assumed value.
2. **Event times follow the contract.** All `PICKUP` and `DROPOFF` rows of one stop carry the time the doors finished opening, even though passengers actually move one after another. The individual boarding and alighting times are added up to give the dwell time before the doors close.
3. **Arriving while the doors are open.** A passenger who calls the car while its doors are open at their floor boards at once, and `PICKUP` = call time (waiting time 0).
4. **No door reopening.** If the doors are already closing, the car does not reopen. The car leaves and the passenger waits for it to come back.
5. **Diversion while moving.** A moving car takes a new, closer stop only if it can still brake in time ($d_{\text{brake}} = v^2 / 2a$). Otherwise the stop is served later.
6. **Full car.** A passenger who cannot board sends a new request immediately (Section 9). It may be assigned to the same car again. An empty car that still cannot admit a single passenger (impossible weight limit) aborts after `MAX_OVERFLOW_RETRIES = 20`; for genuine heavy bursts on small non-empty cars, the safety guard scales dynamically (`max(MAX_OVERFLOW_RETRIES, N * RETRY_SAFETY_MULTIPLIER)`) so legitimate congestion never terminates prematurely.
7. **Idle cars stay put.** A car with no work stays at its last floor; there is no repositioning (e.g. to the lobby).
8. **Not modeled:** passengers giving up, cancelled calls, door obstruction, out-of-service cars, energy consumption.
9. **Boarding-time randomness.** Boarding times come from one random stream drawn in event order, so different algorithms can see different boarding times for the same passenger (see [RESULTS.md](RESULTS.md), section 6).

**Allocator (Smart DD shadow model)**
1. Before each `allocate()` call, the simulator emits fresh Section-8 integer `last_passed_floor` `ElevatorState` snapshots for moving cars. The shadow model tracks `departed_floor` so a moving or door-closing car does not falsely assume it can re-serve a floor it just passed, while starting rollouts from `max(request.time_s, last_update_time_s)` at rest (ignoring instantaneous speed and partial door progress).
2. Boarding and alighting use `boarding_time_s.mean`. Because the simulator clamps the normal distribution at `min`, the true average is slightly higher, so the rollout is slightly optimistic.
3. `ElevatorState` contains no passenger identities, so the shadow model infers who has boarded or left from the stop queue and the reported person count. In unusual sequences (e.g. a full car followed by a retry) this inference can be wrong until the next report corrects it.
4. The heuristic adjustments (grouping bonus, zone weight, lobby bias) are hand-tuned constants. The ablation in [RESULTS.md](RESULTS.md) shows that removing them changes the average by less than 1 s at moderate load.
