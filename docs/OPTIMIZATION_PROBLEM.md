# Formal Optimization Problem Definition

## 1. Problem Overview

The **Smart Elevator Allocation Problem (SEAP)** is a real-time (**online**), multi-agent **Destination Dispatch** scheduling problem. Unlike legacy elevator banks where passengers only press an "Up" or "Down" hall button, a Destination Dispatch kiosk captures each passenger's exact target floor `dst` at the instant they call an elevator from `src`.

Because both `src` and `dst` are known immediately upon request arrival, the central allocator (running either in the PC simulator or remotely on an ESP32 microcontroller over WiFi) can assign passengers heading to the **same or adjacent floors** to the same elevator car, dramatically reducing intermediate stops, door cycles, and overall passenger journey time.

This specification is 100% aligned with [contracts/CONTRACT.md](../contracts/CONTRACT.md) and Assignment 3 (`I2SE_Exe3.docx`).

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
- Past requests $\{r_1, \dots, r_i\}$ and prior assignments,
- Live sensor feedback snapshots `ElevatorState` received up to $t_i^{\text{assign}}$:
  $$S_e(t) = \bigl(\text{elevator\_id},\; t,\; f_e(t) \in \mathbb{Z},\; Q_e(t),\; p_e(t),\; w_e(t)\bigr)$$
  where $f_e(t)$ is strictly an integer (last passed floor while moving), $Q_e(t)$ is the ordered stop queue, $p_e(t)$ is onboard passenger count, and $w_e(t)$ is measured cabin load in kg.

Future requests $\{r_j \mid j > i\}$ are completely unknown to $\pi$.

---

## 3. Kinematic & Operational Dynamics

### 3.1 Exact Linear Kinematics (`CONTRACT.md` Section 7)

For a trip of floor distance $\Delta = |f_{\text{end}} - f_{\text{start}}| > 0$ starting and ending at zero velocity, elevator $e$ accelerates at $+a_e$ up to $v_e^{\max}$, cruises at $v_e^{\max}$ if distance permits, and decelerates symmetrically at $-a_e$:

- **Critical transition distance**:
  $$d_{\text{crit}}(e) = \frac{(v_e^{\max})^2}{a_e}$$
- **Travel time**:
  $$T_{\text{move}}(e, \Delta) = \begin{cases} 0 & \text{if } \Delta = 0 \\[6pt] \dfrac{\Delta}{v_e^{\max}} + \dfrac{v_e^{\max}}{a_e} & \text{if } \Delta \ge d_{\text{crit}}(e) \quad \text{(Trapezoidal profile)} \\[10pt] 2\sqrt{\dfrac{\Delta}{a_e}} & \text{if } 0 < \Delta < d_{\text{crit}}(e) \quad \text{(Triangular profile)} \end{cases}$$
- **Mid-flight minimum braking distance**: If elevator $e$ is currently travelling at speed $v \in (0, v_e^{\max}]$, it can only divert to an upcoming floor $f$ if the remaining distance satisfies:
  $$|f - x_e(t)| \ge d_{\text{brake}}(e, v) = \frac{v^2}{2 a_e}$$

### 3.2 Stop Service, Dwell Time & Exact Output Timestamps (Section 12)

When elevator $e$ arrives at a scheduled stop floor $f$ at $t_{\text{arr}}$:
1. **Door Opening**: Doors open over $[t_{\text{arr}},\; t_{\text{open\_done}}]$ where $t_{\text{open\_done}} = t_{\text{arr}} + t_e^{\text{open}}$.
2. **Event Timestamping**: Per `CONTRACT.md` Section 12, every passenger alighting (`DROPOFF`) or boarding (`PICKUP`) during this stop is logged in `output.csv` at the exact door-open completion timestamp $t_{\text{open\_done}}$, so all rows sharing `(elevator_id, floor, time_s)` identify a single physical stop.
3. **Alighting-Before-Boarding & Capacity Check**:
   - Onboard passengers whose destination is $f$ exit first, each consuming an independent draw from $B_e$ and freeing cabin capacity.
   - Waiting passengers assigned to $e$ at floor $f$ attempt to board in chronological order $(t_i^{\text{assign}}, \text{id}_i)$. Passenger $r_i$ (with standard engineering mass $w_{\text{pax}} = 75.0\text{ kg}$) can board if and only if:
     $$p_e + 1 \le C_e^{\text{persons}} \quad \land \quad w_e + w_{\text{pax}} \le C_e^{\text{kg}}$$
   - Each boarding passenger consumes an independent draw from $B_e$.
4. **Door Closing**: After all alighting and boarding complete at $t_{\text{dwell\_done}}$, doors close over $[t_{\text{dwell\_done}},\; t_{\text{dwell\_done}} + t_e^{\text{close}}]$, after which the car departs to the next stop in $Q_e$.

### 3.3 Full-Elevator Overflow Re-Request Policy (`CONTRACT.md` Section 9)

If elevator $e$ arrives at $s_i$ and remains unable to admit passenger $r_i$ after alighting completes:
- The passenger immediately emits a fresh request $r_i'$ at $t_{\text{open\_done}}$ with deterministic retry identifier `<base_id>_retry<k>` (e.g. `R1_retry1`) up to a configured safety guard `MAX_OVERFLOW_RETRIES`.
- The allocator receives $r_i'$ as a new online request and assigns an elevator with available capacity.

---

## 4. Decision Variables, Objective Function & Constraints

### 4.1 Decision Variables

For each arriving request $r_i$, the online allocator outputs an irrevocable assignment:
$$x_i = e(r_i) \in E(r_i)$$
encoded strictly as `Response = {"request_id": r_i.request_id, "elevator_id": e.id}`.

### 4.2 Objective Function (`CONTRACT.md` Section 12)

For every completed request $r_i$ with logged `output.csv` event timestamps (`ASSIGN`, `PICKUP`, `DROPOFF`) denoted $(t_i^{\text{assign}}, t_i^{\text{pickup}}, t_i^{\text{dropoff}})$:
- **Waiting Time (`PICKUP - ASSIGN`)**: $W_i = t_i^{\text{pickup}} - t_i^{\text{assign}}$
- **Ride Time (`DROPOFF - PICKUP`)**: $U_i = t_i^{\text{dropoff}} - t_i^{\text{pickup}}$
- **Total Journey Time (`DROPOFF - ASSIGN`, Primary Objective)**:
  $$J_i = W_i + U_i = t_i^{\text{dropoff}} - t_i^{\text{assign}}$$

The global optimization objective is to minimize the **mean Total Journey Time** across all requests:
$$\min_{\pi} \; \bar{J}(\pi) = \frac{1}{|R|} \sum_{i=1}^{|R|} \left( t_i^{\text{dropoff}}(\pi) - t_i^{\text{assign}} \right)$$

Secondary diagnostic KPIs tracked alongside $\bar{J}$:
- Mean Waiting Time ($\bar{W}$) and Mean Ride Time ($\bar{U}$)
- Tail latency: P95 and Max Total Journey Time ($\max_i J_i$)
- End-to-End Passenger Journey Time (measuring from the *original* request call time to final dropoff across any Section-9 full-car retries) and `overflow_requeue_count` so no algorithm can game $\bar{J}$ by triggering overflows.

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

Our primary algorithm (`SmartDestinationDispatchAlgorithm`) evaluates every eligible elevator $e \in E(r_i)$ by simulating the exact kinematic + door + expected boarding/alighting timeline of inserting $(s_i, d_i)$ into elevator $e$'s directional stop sequence $Q_e$:

1. **Candidate Filtering**: Restrict to $e \in E(r_i)$ whose simulated peak occupancy/weight along the candidate route respects both $C_e^{\text{persons}}$ and $C_e^{\text{kg}}$ (if all cars are currently saturated, gracefully fall back to the eligible car with earliest capacity clearance).
2. **Directional Route Insertion**: Insert $s_i$ and $d_i$ (with $s_i$ strictly preceding $d_i$) into $Q_e$'s directional sweep structure (preserving existing onboard dropoffs and committed pickups).
3. **Marginal Cost Evaluation**: Let $P_e^{\text{active}}$ be the set of all currently onboard and waiting passengers already committed to elevator $e$. Compute:
   $$\text{Cost}(e, r_i) = \underbrace{\bigl(\hat{t}_i^{\text{dropoff}}(e) - t_i^{\text{assign}}\bigr)}_{\text{New passenger total journey time}} \;+\; \underbrace{\sum_{p \in P_e^{\text{active}}} \Bigl(\hat{t}_p^{\text{dropoff, after}}(e) - \hat{t}_p^{\text{dropoff, before}}(e)\Bigr)}_{\text{Marginal delay imposed on existing passengers}} \;+\; \underbrace{\Phi_{\text{overflow}}(e, r_i)}_{\text{Capacity overflow penalty}} \;+\; \underbrace{\phi_{\text{synergy+meta}}(e, r_i)}_{\text{Destination grouping, zone exclusivity & lobby idle bias}}$$
   where $\hat{t}$ uses the exact trapezoidal/triangular `KinematicsEngine` plus $t_e^{\text{open}} + t_e^{\text{close}} + \mu_e$ per passenger, $\Phi_{\text{overflow}}$ heavily penalizes projected capacity/weight saturation, and $\phi_{\text{synergy+meta}}$ applies shared/adjacent destination grouping bonuses, zone-exclusivity preservation for generalist cars, and `BuildingMetadata` (`building_type`, `lobby_floor`) idle-lobby bias.
4. **Natural Destination Grouping**: If elevator $e$ already plans to stop at $s_i$ and/or $d_i$, inserting $r_i$ adds **zero extra deceleration/acceleration and zero extra door open/close cycles** (only $\mu_e$ boarding/alighting time), giving $e$ an immediate $\approx 8\text{–}15\text{ s}$ marginal cost advantage over cars making a fresh stop—automatically grouping passengers sharing origins and destinations!
5. **Closed-Loop Sensor Sync**: Whenever the simulator or real elevator hardware publishes an `ElevatorState` message (`floor`, `queue`, `persons`, `load_kg`), the allocator reconciles its internal shadow model to absorb stochastic boarding variance or real-world delays.

### 5.3 Real-Time & ESP32 Computational Complexity

For $m$ eligible elevators and average stop queue length $L$:
- For each eligible elevator, `SmartDestinationDispatchAlgorithm` executes exactly **2 directional LOOK rollouts** (baseline rollout without $r_i$, and candidate rollout with $r_i$ inserted), each taking $O(L \cdot |P_e^{\text{active}}|)$.
- Total per-request complexity is $O(m \cdot L \cdot P_{\max})$. For typical buildings ($m \le 12$, $L \le 25$), each allocation executes in **< 0.5 ms in Python** and **< 2 ms in C++ on an ESP32 (240 MHz)**, comfortably meeting hard real-time online constraints.
