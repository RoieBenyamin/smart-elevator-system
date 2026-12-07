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
    FLOAT_TOLERANCE,
    IDLE_LOBBY_BIAS_S,
    INFINITE_COST,
    MARGINAL_DELAY_WEIGHT,
    MAX_ROLLOUT_ITERATIONS,
    NON_OFFICE_LOBBY_BIAS_FACTOR,
    SHARED_DESTINATION_BONUS_S,
    SINGLE_PERSON_STEP,
    ZERO_FLOAT,
    ZERO_INT,
    ZONE_EXCLUSIVITY_WEIGHT_S,
)
from src.models import Request, Response, SimulationConfig
from src.physics import KinematicsEngine

FIRST_CANDIDATE_INDEX: Final[int] = 0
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


class SmartDestinationDispatchAlgorithm(AllocationAlgorithm):
    """
    Primary online Destination Dispatch allocation algorithm using exact
    Minimum Marginal Cost Insertion.

    For every eligible elevator (serving both src and dst), simulates exact
    trapezoidal/triangular kinematics, door open/close cycles, expected
    boarding/alighting times, and person/weight capacity along its directional
    LOOK stop sequence. Selects the elevator minimizing:
        (new passenger total journey time)
        + (sum of marginal dropoff delays imposed on all onboard & waiting passengers)
        + (capacity overflow penalty, destination grouping synergy & metadata idle bias).

    Input:
        use_heuristic_adjustments (bool): If False, the cost is the pure marginal
            cost (no grouping bonus, zone weight or lobby bias). Used for ablation.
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
        self._lobby_floor = (
            metadata.lobby_floor if metadata is not None else None
        )
        self._building_type = (
            metadata.building_type if metadata is not None else None
        )

        # Count how many elevators serve each building floor to detect exclusive zones
        floor_server_count: dict[int, int] = {}
        for elev_cfg in config.building.elevators:
            for floor in elev_cfg.floors.sorted_floors():
                floor_server_count[floor] = (
                    floor_server_count.get(floor, ZERO_INT) + SINGLE_PERSON_STEP
                )

        self._exclusive_floor_counts = {}
        for elev_cfg in config.building.elevators:
            exclusive = len(
                [
                    fl
                    for fl in elev_cfg.floors.sorted_floors()
                    if floor_server_count.get(fl, ZERO_INT) == SINGLE_PERSON_STEP
                ]
            )
            self._exclusive_floor_counts[elev_cfg.id] = exclusive

    @staticmethod
    def _choose_next_look_stop(
        cur_floor: int,
        direction: int,
        required_stops: set[int],
    ) -> tuple[int, int]:
        """
        Select the next stop floor and updated sweep direction using the exact
        LOOK directional elevator controller policy.

        Input:
            cur_floor (int): Current elevator floor integer.
            direction (int): Current sweep direction (+1 up, -1 down, 0 idle).
            required_stops (set[int]): Non-empty set of floors requiring service.
        Output:
            tuple[int, int]: (next_stop_floor, updated_direction).
        """
        active_dir = direction
        if active_dir == DIRECTION_IDLE:
            nearest = min(
                required_stops,
                key=lambda fl: (abs(fl - cur_floor), -fl),
            )
            if nearest > cur_floor:
                active_dir = DIRECTION_UP
            elif nearest < cur_floor:
                active_dir = DIRECTION_DOWN
            else:
                active_dir = DIRECTION_UP

        if active_dir == DIRECTION_UP:
            ahead = [fl for fl in required_stops if fl >= cur_floor]
            if ahead:
                return min(ahead), DIRECTION_UP
            return max(required_stops), DIRECTION_DOWN

        ahead = [fl for fl in required_stops if fl <= cur_floor]
        if ahead:
            return max(ahead), DIRECTION_DOWN
        return min(required_stops), DIRECTION_UP

    @classmethod
    def _simulate_rollout(
        cls,
        shadow: ShadowElevator,
        passengers: list[ShadowPassenger],
        request_time_s: float,
    ) -> RolloutOutcome:
        """
        Simulate serving all passengers in directional LOOK order using exact
        trapezoidal/triangular kinematics, door open/close times, expected
        boarding/alighting times, and person/weight capacity limits.

        Input:
            shadow (ShadowElevator): Candidate elevator shadow state.
            passengers (list[ShadowPassenger]): Active + optional candidate passengers.
            request_time_s (float): Arrival timestamp of the current online Request.
        Output:
            RolloutOutcome: Estimated dropoff times, overflow count, and stop sequence.
        """
        cfg = shadow.config
        cur_floor: int = shadow.current_floor
        cur_time: float = (
            shadow.last_update_time_s
            if shadow.stop_queue
            else max(request_time_s, shadow.last_update_time_s)
        )
        direction: int = shadow.direction

        onboard: list[ShadowPassenger] = [
            ShadowPassenger(
                request_id=p.request_id,
                src=p.src,
                dst=p.dst,
                assign_time_s=p.assign_time_s,
                boarded=True,
                weight_kg=p.weight_kg,
            )
            for p in passengers
            if p.boarded
        ]
        waiting: list[ShadowPassenger] = [
            ShadowPassenger(
                request_id=p.request_id,
                src=p.src,
                dst=p.dst,
                assign_time_s=p.assign_time_s,
                boarded=False,
                weight_kg=p.weight_kg,
            )
            for p in passengers
            if not p.boarded
        ]

        # Honor sensor-reported baseline occupancy if higher than tracked list
        extra_untracked_persons = max(
            ZERO_INT, shadow.onboard_persons - len(onboard)
        )
        extra_untracked_weight = max(
            ZERO_FLOAT,
            shadow.onboard_load_kg - sum(p.weight_kg for p in onboard),
        )

        dropoff_times: dict[str, float] = {}
        visited_stops: list[int] = []
        overflow_count: int = ZERO_INT
        iterations: int = ZERO_INT

        while (onboard or waiting) and iterations < MAX_ROLLOUT_ITERATIONS:
            iterations += SINGLE_PERSON_STEP
            required_stops: set[int] = {p.dst for p in onboard}
            for pax in waiting:
                required_stops.add(pax.src)

            # Avoid revisiting cur_floor immediately if cabin is full and can drop off first
            curr_persons = len(onboard) + extra_untracked_persons
            curr_weight = (
                sum(p.weight_kg for p in onboard) + extra_untracked_weight
            )
            cabin_full = (
                curr_persons + SINGLE_PERSON_STEP > cfg.max_persons
                or curr_weight + DEFAULT_PASSENGER_WEIGHT_KG
                > cfg.max_weight_kg + FLOAT_TOLERANCE
            )
            if (
                cabin_full
                and cur_floor in required_stops
                and len(required_stops) > SINGLE_PERSON_STEP
                and not any(p.dst == cur_floor for p in onboard)
            ):
                required_stops.remove(cur_floor)

            next_stop, direction = cls._choose_next_look_stop(
                cur_floor=cur_floor,
                direction=direction,
                required_stops=required_stops,
            )

            if next_stop != cur_floor:
                cur_time += KinematicsEngine.travel_time(
                    distance_floors=float(abs(next_stop - cur_floor)),
                    max_speed=cfg.max_speed_floors_per_s,
                    acceleration=cfg.acceleration_floors_per_s2,
                )
                cur_floor = next_stop

            # If only waiting passengers at next_stop and they haven't arrived yet
            alighting = [p for p in onboard if p.dst == cur_floor]
            waiting_here = [p for p in waiting if p.src == cur_floor]
            if not alighting and waiting_here:
                earliest_call = min(p.assign_time_s for p in waiting_here)
                if cur_time < earliest_call:
                    cur_time = earliest_call

            visited_stops.append(cur_floor)
            t_open = cur_time + cfg.door_open_s
            dwell_actions: int = ZERO_INT

            # 1. Alight onboard passengers targeting cur_floor
            if alighting:
                onboard = [p for p in onboard if p.dst != cur_floor]
                for pax in alighting:
                    dropoff_times[pax.request_id] = t_open
                dwell_actions += len(alighting)

            # Untracked sensor passengers are assumed to clear once onboard empties
            if not onboard and extra_untracked_persons > ZERO_INT:
                extra_untracked_persons = ZERO_INT
                extra_untracked_weight = ZERO_FLOAT

            # 2. Board waiting passengers at cur_floor respecting both limits
            still_waiting: list[ShadowPassenger] = []
            for pax in waiting:
                if pax.src != cur_floor or pax.assign_time_s > t_open + FLOAT_TOLERANCE:
                    still_waiting.append(pax)
                    continue

                projected_persons = (
                    len(onboard) + extra_untracked_persons + SINGLE_PERSON_STEP
                )
                projected_weight = (
                    sum(p.weight_kg for p in onboard)
                    + extra_untracked_weight
                    + pax.weight_kg
                )
                if (
                    projected_persons <= cfg.max_persons
                    and projected_weight <= cfg.max_weight_kg + FLOAT_TOLERANCE
                ):
                    pax.boarded = True
                    onboard.append(pax)
                    dwell_actions += SINGLE_PERSON_STEP
                else:
                    overflow_count += SINGLE_PERSON_STEP
                    still_waiting.append(pax)

            waiting = still_waiting
            cur_time = (
                t_open
                + (dwell_actions * cfg.boarding_time_s.mean)
                + cfg.door_close_s
            )

            # Guard against impossible weight configuration stalling rollout
            if dwell_actions == ZERO_INT and not onboard and overflow_count > ZERO_INT:
                break

        return RolloutOutcome(
            dropoff_times=dropoff_times,
            overflow_count=overflow_count,
            end_time_s=cur_time,
            stop_sequence=tuple(visited_stops),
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

        # Destination grouping synergy: reward cars already targeting same/adjacent dst
        existing_dests = {p.dst for p in shadow.active_passengers}
        if request.dst in existing_dests:
            adjustment -= SHARED_DESTINATION_BONUS_S
        elif any(
            abs(dest - request.dst) <= ADJACENT_FLOOR_SPAN
            for dest in existing_dests
        ):
            adjustment -= ADJACENT_DESTINATION_BONUS_S

        # Zoned building preservation: prefer specialized/express cars over generalists
        if eligible_count >= MIN_MULTI_CANDIDATE_COUNT:
            exclusive_floors = self._exclusive_floor_counts.get(
                shadow.elevator_id, ZERO_INT
            )
            adjustment += exclusive_floors * ZONE_EXCLUSIVITY_WEIGHT_S

        # BuildingMetadata idle-lobby preservation for office/lobby-centric buildings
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
        baseline = self._simulate_rollout(
            shadow=shadow,
            passengers=shadow.active_passengers,
            request_time_s=request.time_s,
        )

        new_pax = ShadowPassenger(
            request_id=request.request_id,
            src=request.src,
            dst=request.dst,
            assign_time_s=request.time_s,
            boarded=False,
            weight_kg=DEFAULT_PASSENGER_WEIGHT_KG,
        )
        candidate = self._simulate_rollout(
            shadow=shadow,
            passengers=shadow.active_passengers + [new_pax],
            request_time_s=request.time_s,
        )

        if request.request_id in candidate.dropoff_times:
            new_journey_s = max(
                ZERO_FLOAT,
                candidate.dropoff_times[request.request_id] - request.time_s,
            )
        else:
            new_journey_s = CAPACITY_OVERFLOW_PENALTY_S

        existing_delay_s: float = ZERO_FLOAT
        for pax in shadow.active_passengers:
            old_t = baseline.dropoff_times.get(pax.request_id)
            new_t = candidate.dropoff_times.get(pax.request_id)
            if old_t is not None and new_t is not None and new_t > old_t:
                existing_delay_s += new_t - old_t

        overflow_penalty_s = (
            candidate.overflow_count * CAPACITY_OVERFLOW_PENALTY_S
        )
        synergy_and_meta_s = (
            self._compute_metadata_and_synergy_adjustment(
                shadow=shadow,
                request=request,
                eligible_count=eligible_count,
            )
            if self._use_heuristic_adjustments
            else ZERO_FLOAT
        )

        total_cost = (
            new_journey_s
            + (MARGINAL_DELAY_WEIGHT * existing_delay_s)
            + overflow_penalty_s
            + synergy_and_meta_s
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

        best_shadow: ShadowElevator = eligible[FIRST_CANDIDATE_INDEX]
        best_eval: Optional[InsertionEvaluation] = None
        best_cost: float = INFINITE_COST

        for shadow in eligible:
            evaluation = self.evaluate_candidate(shadow, request, eligible_count)
            if evaluation.total_cost < best_cost:
                best_cost = evaluation.total_cost
                best_shadow = shadow
                best_eval = evaluation

        best_shadow.register_assignment(request)
        if best_eval is not None and best_eval.candidate_stops:
            best_shadow.stop_queue = list(best_eval.candidate_stops)
            first_stop = best_shadow.stop_queue[FIRST_CANDIDATE_INDEX]
            if first_stop > best_shadow.current_floor:
                best_shadow.direction = DIRECTION_UP
            elif first_stop < best_shadow.current_floor:
                best_shadow.direction = DIRECTION_DOWN

        return Response(
            request_id=request.request_id,
            elevator_id=best_shadow.elevator_id,
        )
