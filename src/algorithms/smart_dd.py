"""Primary Algorithm: Smart Destination Dispatch (Minimum Marginal Cost Insertion)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Optional

from src.algorithms.base import (
    AllocationAlgorithm,
    ShadowElevator,
    ShadowPassenger,
)
from src.constants import (
    ADJACENT_DESTINATION_BONUS_S,
    ADJACENT_FLOOR_SPAN,
    ALGO_SMART_DD,
    ALGO_SMART_DD_PURE,
    BUILDING_TYPE_OFFICE,
    CAPACITY_OVERFLOW_PENALTY_S,
    DEFAULT_PASSENGER_WEIGHT_KG,
    DIRECTION_DOWN,
    DIRECTION_IDLE,
    DIRECTION_UP,
    FIRST_INDEX,
    FLOAT_TOLERANCE,
    IDLE_LOBBY_BIAS_S,
    INFINITE_COST,
    MARGINAL_DELAY_WEIGHT,
    MAX_ROLLOUT_ITERATIONS,
    NON_OFFICE_LOBBY_BIAS_FACTOR,
    SHARED_DESTINATION_BONUS_S,
    SINGLE_PERSON_STEP,
    UNIT_STEP,
    ZERO_FLOAT,
    ZERO_INT,
    ZONE_EXCLUSIVITY_WEIGHT_S,
)
from src.models import ElevatorConfig, Request, Response, SimulationConfig
from src.physics import KinematicsEngine

MIN_MULTI_CANDIDATE_COUNT: Final[int] = 2


@dataclass(frozen=True)
class RolloutOutcome:
    """
    Simulated kinematic timeline output for an elevator serving a set of passengers.

    Input:
        dropoff_times (dict[str, float]): Map of request_id -> estimated DROPOFF time_s.
        overflow_count (int): Number of capacity-overflow incidents encountered in rollout.
        end_time_s (float): Timestamp when all stops finish and doors close.
        stop_sequence (tuple[int, ...]): Ordered sequence of visited stops.
    Output:
        RolloutOutcome: Immutable rollout simulation result.
    """

    dropoff_times: dict[str, float]
    overflow_count: int
    end_time_s: float
    stop_sequence: tuple[int, ...]


@dataclass(frozen=True)
class InsertionEvaluation:
    """
    Complete marginal-cost evaluation of assigning a Request to one candidate elevator.

    Input:
        elevator_id (str): Evaluated elevator identifier.
        total_cost (float): Composite objective minimized across eligible cars.
        new_passenger_journey_s (float): Estimated DROPOFF - ASSIGN for the new request.
        existing_marginal_delay_s (float): Sum of added dropoff delays for active passengers.
        overflow_count (int): Projected capacity overflow count along the candidate route.
        candidate_stops (tuple[int, ...]): Planned directional stop sequence after insertion.
    Output:
        InsertionEvaluation: Immutable candidate evaluation record.
    """

    elevator_id: str
    total_cost: float
    new_passenger_journey_s: float
    existing_marginal_delay_s: float
    overflow_count: int
    candidate_stops: tuple[int, ...]


@dataclass
class _RolloutState:
    """
    Internal mutable cursor maintained across LOOK rollout iterations.

    Input:
        cur_floor (int): Current integer car floor.
        cur_time (float): Current simulated clock timestamp in seconds.
        direction (int): Active LOOK sweep direction.
        onboard (list[ShadowPassenger]): Currently onboard tracked passengers.
        waiting (list[ShadowPassenger]): Currently waiting tracked passengers.
        extra_persons (int): Untracked sensor-reported onboard passenger count.
        extra_weight (float): Untracked sensor-reported onboard weight in kg.
        untracked_stops (set[int]): Queued sensor stops attributable to untracked riders.
        dropoff_times (dict[str, float]): Recorded estimated dropoff timestamps.
        visited_stops (list[int]): Ordered sequence of stops visited.
        overflow_count (int): Count of projected capacity-overflow incidents.
    Output:
        _RolloutState: Mutable internal rollout workspace.
    """

    cur_floor: int
    cur_time: float
    direction: int
    onboard: list[ShadowPassenger]
    waiting: list[ShadowPassenger]
    extra_persons: int
    extra_weight: float
    untracked_stops: set[int]
    dropoff_times: dict[str, float]
    visited_stops: list[int]
    overflow_count: int = ZERO_INT


def _clone_passenger(pax: ShadowPassenger, boarded: bool) -> ShadowPassenger:
    """
    Create an isolated mutable copy of a ShadowPassenger for rollout simulation.

    Input:
        pax (ShadowPassenger): Source passenger tracking record.
        boarded (bool): Boarded state to assign to the clone.
    Output:
        ShadowPassenger: Independent ShadowPassenger copy.
    """
    return ShadowPassenger(
        request_id=pax.request_id,
        src=pax.src,
        dst=pax.dst,
        assign_time_s=pax.assign_time_s,
        boarded=boarded,
        weight_kg=pax.weight_kg,
    )


def _service_rollout_stop(state: _RolloutState, cfg: ElevatorConfig) -> int:
    """
    Execute alighting, untracked-rider release, and capacity-checked boarding
    at state.cur_floor inside one LOOK rollout stop.

    Input:
        state (_RolloutState): Active rollout cursor positioned at next_stop.
        cfg (ElevatorConfig): Static elevator specification.
    Output:
        int: Total boarding and alighting actions executed at this stop.
    """
    alighting = [p for p in state.onboard if p.dst == state.cur_floor]
    waiting_here = [p for p in state.waiting if p.src == state.cur_floor]
    if not alighting and waiting_here and state.cur_floor not in state.untracked_stops:
        earliest_call = min(p.assign_time_s for p in waiting_here)
        if state.cur_time < earliest_call:
            state.cur_time = earliest_call

    state.visited_stops.append(state.cur_floor)
    t_open = state.cur_time + cfg.door_open_s
    dwell_actions: int = ZERO_INT

    if alighting:
        state.onboard = [p for p in state.onboard if p.dst != state.cur_floor]
        for pax in alighting:
            state.dropoff_times[pax.request_id] = t_open
        dwell_actions += len(alighting)

    if state.cur_floor in state.untracked_stops:
        state.untracked_stops.discard(state.cur_floor)
        if not state.untracked_stops and state.extra_persons > ZERO_INT:
            dwell_actions += state.extra_persons
            state.extra_persons = ZERO_INT
            state.extra_weight = ZERO_FLOAT

    still_waiting: list[ShadowPassenger] = []
    for pax in state.waiting:
        if pax.src != state.cur_floor or pax.assign_time_s > t_open + FLOAT_TOLERANCE:
            still_waiting.append(pax)
            continue
        proj_persons = len(state.onboard) + state.extra_persons + SINGLE_PERSON_STEP
        proj_weight = (
            sum(p.weight_kg for p in state.onboard) + state.extra_weight + pax.weight_kg
        )
        if (
            proj_persons <= cfg.max_persons
            and proj_weight <= cfg.max_weight_kg + FLOAT_TOLERANCE
        ):
            pax.boarded = True
            state.onboard.append(pax)
            dwell_actions += SINGLE_PERSON_STEP
        else:
            state.overflow_count += UNIT_STEP
            still_waiting.append(pax)

    state.waiting = still_waiting
    state.cur_time = (
        t_open + (dwell_actions * cfg.boarding_time_s.mean) + cfg.door_close_s
    )
    return dwell_actions


class SmartDestinationDispatchAlgorithm(AllocationAlgorithm):
    """
    Primary online Destination Dispatch allocation algorithm using exact
    Minimum Marginal Cost Insertion.

    Input:
        use_heuristic_adjustments (bool): If False, uses pure simulated marginal
            cost (ablation variant smart_dd_pure).
    Output:
        SmartDestinationDispatchAlgorithm: Online Destination Dispatch strategy instance.
    """

    def __init__(self, use_heuristic_adjustments: bool = True) -> None:
        """
        Initialize SmartDestinationDispatchAlgorithm with empty exclusivity cache.

        Input:
            use_heuristic_adjustments (bool): Enable the heuristic cost adjustments.
        Output:
            None.
        """
        super().__init__()
        self._use_heuristic_adjustments: bool = use_heuristic_adjustments
        self._exclusive_floor_counts: dict[str, int] = {}
        self._lobby_floor: Optional[int] = None
        self._building_type: Optional[str] = None

    @property
    def name(self) -> str:
        """
        Return the canonical algorithm identifier for Smart Destination Dispatch.

        Input:
            None.
        Output:
            str: 'smart_dd', or 'smart_dd_pure' when heuristics are disabled.
        """
        return ALGO_SMART_DD if self._use_heuristic_adjustments else ALGO_SMART_DD_PURE

    def initialize(self, config: SimulationConfig) -> None:
        """
        Initialize shadow elevators, precompute exclusive-floor coverage counts
        for zoned buildings, and extract BuildingMetadata hints.

        Input:
            config (SimulationConfig): Validated building & elevator configuration.
        Output:
            None.
        """
        super().initialize(config)
        metadata = config.building.metadata
        self._lobby_floor = metadata.lobby_floor if metadata is not None else None
        self._building_type = metadata.building_type if metadata is not None else None

        floor_server_count: dict[int, int] = {}
        for elev_cfg in config.building.elevators:
            for floor in elev_cfg.floors.sorted_floors():
                floor_server_count[floor] = (
                    floor_server_count.get(floor, ZERO_INT) + UNIT_STEP
                )

        self._exclusive_floor_counts = {
            elev_cfg.id: sum(
                UNIT_STEP
                for fl in elev_cfg.floors.sorted_floors()
                if floor_server_count.get(fl, ZERO_INT) == UNIT_STEP
            )
            for elev_cfg in config.building.elevators
        }

    @staticmethod
    def _has_departed_current_floor(shadow: ShadowElevator) -> bool:
        """
        Return True when the shadow elevator is moving past or has deferred
        current_floor, so step 0 of LOOK rollout must advance strictly ahead.

        Input:
            shadow (ShadowElevator): Candidate elevator shadow state.
        Output:
            bool: True if current_floor is already behind the elevator's travel.
        """
        return shadow.departed_floor

    @staticmethod
    def _collect_required_stops(state: _RolloutState, cfg: ElevatorConfig) -> set[int]:
        """
        Collect active destination/pickup/untracked stops and exclude current_floor
        if the cabin is full with no alighting passengers there.

        Input:
            state (_RolloutState): Active rollout cursor.
            cfg (ElevatorConfig): Static elevator specification.
        Output:
            set[int]: Candidate stop floors for the next LOOK step.
        """
        required_stops: set[int] = {p.dst for p in state.onboard} | {
            p.src for p in state.waiting
        }
        if state.extra_persons > ZERO_INT:
            required_stops |= state.untracked_stops

        curr_persons = len(state.onboard) + state.extra_persons
        curr_weight = sum(p.weight_kg for p in state.onboard) + state.extra_weight
        cabin_full = (
            curr_persons + SINGLE_PERSON_STEP > cfg.max_persons
            or curr_weight + DEFAULT_PASSENGER_WEIGHT_KG
            > cfg.max_weight_kg + FLOAT_TOLERANCE
        )
        has_drop_here = (
            any(p.dst == state.cur_floor for p in state.onboard)
            or state.cur_floor in state.untracked_stops
        )
        if (
            cabin_full
            and state.cur_floor in required_stops
            and len(required_stops) > UNIT_STEP
            and not has_drop_here
        ):
            required_stops.remove(state.cur_floor)
        return required_stops

    @staticmethod
    def _choose_next_look_stop(
        cur_floor: int,
        direction: int,
        required_stops: set[int],
        strict_ahead: bool = False,
    ) -> tuple[int, int]:
        """
        Select the next stop floor and updated sweep direction using the exact
        LOOK directional elevator controller policy.

        Input:
            cur_floor (int): Current elevator floor integer.
            direction (int): Current sweep direction (+1 up, -1 down, 0 idle).
            required_stops (set[int]): Non-empty set of floors requiring service.
            strict_ahead (bool): If True, cur_floor is behind a departed car.
        Output:
            tuple[int, int]: (next_stop_floor, updated_direction).
        """
        active_dir = direction
        if active_dir == DIRECTION_IDLE:
            nearest = min(
                required_stops,
                key=lambda fl: (abs(fl - cur_floor), -fl),
            )
            active_dir = DIRECTION_DOWN if nearest < cur_floor else DIRECTION_UP

        if active_dir == DIRECTION_UP:
            ahead = [
                fl
                for fl in required_stops
                if (fl > cur_floor if strict_ahead else fl >= cur_floor)
            ]
            return (min(ahead), DIRECTION_UP) if ahead else (max(required_stops), DIRECTION_DOWN)

        ahead = [
            fl
            for fl in required_stops
            if (fl < cur_floor if strict_ahead else fl <= cur_floor)
        ]
        return (max(ahead), DIRECTION_DOWN) if ahead else (min(required_stops), DIRECTION_UP)

    @classmethod
    def _build_rollout_state(
        cls,
        shadow: ShadowElevator,
        passengers: list[ShadowPassenger],
        request_time_s: float,
    ) -> _RolloutState:
        """
        Construct the initial rollout state honoring current integer floor,
        request arrival clock, tracked passengers, and untracked sensor load.

        Input:
            shadow (ShadowElevator): Candidate elevator shadow state.
            passengers (list[ShadowPassenger]): Active + optional candidate passengers.
            request_time_s (float): Arrival timestamp of the current online Request.
        Output:
            _RolloutState: Initialized rollout cursor.
        """
        onboard = [_clone_passenger(p, boarded=True) for p in passengers if p.boarded]
        waiting = [_clone_passenger(p, boarded=False) for p in passengers if not p.boarded]
        extra_persons = max(ZERO_INT, shadow.onboard_persons - len(onboard))
        extra_weight = max(
            ZERO_FLOAT,
            shadow.onboard_load_kg - sum(p.weight_kg for p in onboard),
        )
        untracked_stops = set(shadow.stop_queue) if extra_persons > ZERO_INT else set()
        return _RolloutState(
            cur_floor=shadow.current_floor,
            cur_time=max(request_time_s, shadow.last_update_time_s),
            direction=shadow.direction,
            onboard=onboard,
            waiting=waiting,
            extra_persons=extra_persons,
            extra_weight=extra_weight,
            untracked_stops=untracked_stops,
            dropoff_times={},
            visited_stops=[],
        )

    @classmethod
    def _simulate_rollout(
        cls,
        shadow: ShadowElevator,
        passengers: list[ShadowPassenger],
        request_time_s: float,
    ) -> RolloutOutcome:
        """
        Simulate serving all passengers in directional LOOK order using exact
        trapezoidal/triangular kinematics, door cycles, expected boarding times,
        and person/weight capacity limits.

        Input:
            shadow (ShadowElevator): Candidate elevator shadow state.
            passengers (list[ShadowPassenger]): Active + optional candidate passengers.
            request_time_s (float): Arrival timestamp of the current online Request.
        Output:
            RolloutOutcome: Estimated dropoff times, overflow count, and stop sequence.
        """
        cfg = shadow.config
        state = cls._build_rollout_state(shadow, passengers, request_time_s)
        must_advance_first = cls._has_departed_current_floor(shadow)
        iterations: int = ZERO_INT

        while (state.onboard or state.waiting) and iterations < MAX_ROLLOUT_ITERATIONS:
            iterations += UNIT_STEP
            required_stops = cls._collect_required_stops(state, cfg)
            next_stop, state.direction = cls._choose_next_look_stop(
                state.cur_floor,
                state.direction,
                required_stops,
                strict_ahead=(iterations == UNIT_STEP and must_advance_first),
            )
            if next_stop != state.cur_floor:
                state.cur_time += KinematicsEngine.travel_time(
                    distance_floors=float(abs(next_stop - state.cur_floor)),
                    max_speed=cfg.max_speed_floors_per_s,
                    acceleration=cfg.acceleration_floors_per_s2,
                )
                state.cur_floor = next_stop

            dwell_actions = _service_rollout_stop(state, cfg)
            if (
                dwell_actions == ZERO_INT
                and not state.onboard
                and not state.untracked_stops
                and state.overflow_count > ZERO_INT
            ):
                break

        return RolloutOutcome(
            dropoff_times=state.dropoff_times,
            overflow_count=state.overflow_count,
            end_time_s=state.cur_time,
            stop_sequence=tuple(state.visited_stops),
        )

    def _compute_metadata_and_synergy_adjustment(
        self,
        shadow: ShadowElevator,
        request: Request,
        eligible_count: int,
    ) -> float:
        """
        Compute destination-grouping synergy, exclusive-zone preservation, and
        BuildingMetadata idle-lobby positioning adjustments.

        Input:
            shadow (ShadowElevator): Candidate elevator shadow state.
            request (Request): Incoming passenger request.
            eligible_count (int): Total number of eligible elevators for this trip.
        Output:
            float: Signed cost adjustment in seconds (negative = bonus, positive = penalty).
        """
        adjustment: float = ZERO_FLOAT
        existing_dests = {p.dst for p in shadow.active_passengers}
        if request.dst in existing_dests:
            adjustment -= SHARED_DESTINATION_BONUS_S
        elif any(abs(dest - request.dst) <= ADJACENT_FLOOR_SPAN for dest in existing_dests):
            adjustment -= ADJACENT_DESTINATION_BONUS_S

        if eligible_count >= MIN_MULTI_CANDIDATE_COUNT:
            exclusive = self._exclusive_floor_counts.get(shadow.elevator_id, ZERO_INT)
            adjustment += exclusive * ZONE_EXCLUSIVITY_WEIGHT_S

        if (
            self._lobby_floor is not None
            and request.src != self._lobby_floor
            and not shadow.active_passengers
            and shadow.current_floor == self._lobby_floor
            and eligible_count >= MIN_MULTI_CANDIDATE_COUNT
        ):
            bias_s = (
                IDLE_LOBBY_BIAS_S
                if self._building_type == BUILDING_TYPE_OFFICE
                else IDLE_LOBBY_BIAS_S * NON_OFFICE_LOBBY_BIAS_FACTOR
            )
            adjustment += bias_s
        return adjustment

    def evaluate_candidate(
        self,
        shadow: ShadowElevator,
        request: Request,
        eligible_count: int,
    ) -> InsertionEvaluation:
        """
        Compute exact marginal-cost insertion score for assigning request to shadow.

        Input:
            shadow (ShadowElevator): Eligible candidate elevator shadow state.
            request (Request): Incoming online passenger Request.
            eligible_count (int): Number of eligible cars competing for this request.
        Output:
            InsertionEvaluation: Detailed cost breakdown and planned stop sequence.
        """
        baseline = self._simulate_rollout(shadow, shadow.active_passengers, request.time_s)
        new_pax = ShadowPassenger(
            request_id=request.request_id,
            src=request.src,
            dst=request.dst,
            assign_time_s=request.time_s,
            boarded=False,
            weight_kg=DEFAULT_PASSENGER_WEIGHT_KG,
        )
        candidate = self._simulate_rollout(
            shadow, shadow.active_passengers + [new_pax], request.time_s
        )
        new_journey_s = (
            max(ZERO_FLOAT, candidate.dropoff_times[request.request_id] - request.time_s)
            if request.request_id in candidate.dropoff_times
            else CAPACITY_OVERFLOW_PENALTY_S
        )
        existing_delay_s = sum(
            (
                max(ZERO_FLOAT, candidate.dropoff_times[p.request_id] - baseline.dropoff_times[p.request_id])
                for p in shadow.active_passengers
                if p.request_id in baseline.dropoff_times and p.request_id in candidate.dropoff_times
            ),
            ZERO_FLOAT,
        )
        synergy_s = (
            self._compute_metadata_and_synergy_adjustment(shadow, request, eligible_count)
            if self._use_heuristic_adjustments
            else ZERO_FLOAT
        )
        total_cost = (
            new_journey_s
            + (MARGINAL_DELAY_WEIGHT * existing_delay_s)
            + (candidate.overflow_count * CAPACITY_OVERFLOW_PENALTY_S)
            + synergy_s
        )
        return InsertionEvaluation(
            elevator_id=shadow.elevator_id,
            total_cost=total_cost,
            new_passenger_journey_s=new_journey_s,
            existing_marginal_delay_s=existing_delay_s,
            overflow_count=candidate.overflow_count,
            candidate_stops=candidate.stop_sequence,
        )

    def allocate(self, request: Request) -> Response:
        """
        Evaluate every eligible elevator using Minimum Marginal Cost Insertion
        and irrevocably assign the elevator minimizing total system journey time.

        Input:
            request (Request): Incoming passenger Destination Dispatch request.
        Output:
            Response: Contract-valid Response assigning the optimal eligible elevator.
        """
        eligible = sorted(
            self._eligible_shadows(request),
            key=lambda item: item.elevator_id,
        )
        eligible_count = len(eligible)
        best_shadow: ShadowElevator = eligible[FIRST_INDEX]
        best_eval: Optional[InsertionEvaluation] = None
        best_cost: float = INFINITE_COST

        for shadow in eligible:
            evaluation = self.evaluate_candidate(shadow, request, eligible_count)
            if evaluation.total_cost < best_cost - FLOAT_TOLERANCE:
                best_cost = evaluation.total_cost
                best_shadow = shadow
                best_eval = evaluation

        best_shadow.register_assignment(request)
        if best_eval is not None and best_eval.candidate_stops:
            best_shadow.stop_queue = list(best_eval.candidate_stops)
            first_stop = best_shadow.stop_queue[FIRST_INDEX]
            if first_stop > best_shadow.current_floor:
                best_shadow.direction = DIRECTION_UP
            elif first_stop < best_shadow.current_floor:
                best_shadow.direction = DIRECTION_DOWN

        return Response(
            request_id=request.request_id,
            elevator_id=best_shadow.elevator_id,
        )
