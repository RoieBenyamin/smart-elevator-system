"""Runtime ElevatorCar state machine, LOOK stop controller, and animation trace."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final, Optional

from src.constants import (
    DEFAULT_PASSENGER_WEIGHT_KG,
    DIRECTION_DOWN,
    DIRECTION_IDLE,
    DIRECTION_UP,
    FIRST_INDEX,
    FLOAT_TOLERANCE,
    INITIAL_LOAD_KG,
    INITIAL_PASSENGER_COUNT,
    INITIAL_SIMULATION_TIME_S,
    MAX_UNIT_FRACTION,
    MIN_UNIT_FRACTION,
    SINGLE_PERSON_STEP,
    UNIT_STEP,
    ZERO_DISTANCE_FLOORS,
    ZERO_FLOAT,
    ZERO_INT,
    ZERO_VELOCITY_FLOORS_PER_S,
)
from src.models import (
    ElevatorConfig,
    ElevatorMetrics,
    ElevatorState,
    ElevatorStatus,
    Request,
)
from src.physics import KinematicsEngine, MotionSample

FIRST_QUEUE_INDEX: Final[int] = FIRST_INDEX
VERSION_STEP: Final[int] = UNIT_STEP


@dataclass(frozen=True)
class PassengerRecord:
    """
    Active passenger request tracked inside an ElevatorCar (waiting or onboard).

    Input:
        request (Request): Contract Request representing this passenger trip.
        root_request_id (str): Original request_id prior to any Section-9 retries.
        retry_count (int): Number of Section-9 full-car retries already incurred.
        weight_kg (float): Passenger mass in kg (defaults to DEFAULT_PASSENGER_WEIGHT_KG).
    Output:
        PassengerRecord: Immutable passenger tracking record.
    """

    request: Request
    root_request_id: str
    retry_count: int = ZERO_INT
    weight_kg: float = DEFAULT_PASSENGER_WEIGHT_KG


@dataclass(frozen=True)
class AnimationSegment:
    """
    Kinematic and door-state segment emitted for smooth 60 FPS Web GUI playback.

    Input:
        elevator_id (str): Elevator identifier.
        start_time_s (float): Segment start timestamp in seconds.
        end_time_s (float): Segment end timestamp in seconds.
        start_floor (float): Continuous floor position at segment start.
        end_floor (float): Continuous floor position at segment end.
        initial_speed_floors_per_s (float): Initial speed magnitude at segment start.
        final_speed_floors_per_s (float): Final speed magnitude at segment end (non-zero on mid-flight diversion).
        status (ElevatorStatus): Operational state during this segment.
        persons (int): Onboard passenger count during this segment.
        load_kg (float): Onboard cabin weight in kg during this segment.
        onboard_destinations (tuple[int, ...]): Destinations of onboard passengers.
    Output:
        AnimationSegment: Immutable playback trace segment.
    """

    elevator_id: str
    start_time_s: float
    end_time_s: float
    start_floor: float
    end_floor: float
    initial_speed_floors_per_s: float
    status: ElevatorStatus
    persons: int
    load_kg: float
    onboard_destinations: tuple[int, ...] = ()
    final_speed_floors_per_s: float = ZERO_VELOCITY_FLOORS_PER_S

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize this AnimationSegment into a JSON-compatible dictionary for Web GUI.

        Input:
            None.
        Output:
            dict[str, Any]: Dictionary describing the kinematic/door animation segment.
        """
        return {
            "elevator_id": self.elevator_id,
            "start_time_s": self.start_time_s,
            "end_time_s": self.end_time_s,
            "start_floor": self.start_floor,
            "end_floor": self.end_floor,
            "initial_speed_floors_per_s": self.initial_speed_floors_per_s,
            "final_speed_floors_per_s": self.final_speed_floors_per_s,
            "status": self.status.value,
            "persons": self.persons,
            "load_kg": self.load_kg,
            "onboard_destinations": list(self.onboard_destinations),
        }


class ElevatorCar:
    """
    Simulated physical elevator car managing motion kinematics, door cycles,
    passenger boarding/alighting capacity, LOOK directional stop scheduling, and
    contract-compliant integer-floor ElevatorState reporting.

    Input:
        config (ElevatorConfig): Static elevator specification from SimulationConfig.
    Output:
        ElevatorCar: Initialized stationary car at config.initial_floor (t=0).
    """

    def __init__(self, config: ElevatorConfig) -> None:
        """
        Initialize the elevator car at initial_floor with closed doors and empty cabin.

        Input:
            config (ElevatorConfig): Static elevator configuration.
        Output:
            None.
        """
        self.config: ElevatorConfig = config
        self.status: ElevatorStatus = ElevatorStatus.IDLE
        self.current_floor: int = config.initial_floor
        self.direction: int = DIRECTION_IDLE
        self.stop_queue: list[int] = []

        self.onboard: list[PassengerRecord] = []
        self.waiting_by_floor: dict[int, list[PassengerRecord]] = {}

        # Active motion leg state (used only while status == MOVING)
        self.leg_start_time_s: float = INITIAL_SIMULATION_TIME_S
        self.leg_end_time_s: float = INITIAL_SIMULATION_TIME_S
        self.leg_start_floor: float = float(config.initial_floor)
        self.leg_target_floor: int = config.initial_floor
        self.leg_initial_speed: float = ZERO_VELOCITY_FLOORS_PER_S

        # Active dwell & door-phase tracking (used for live snapshots)
        self.dwell_end_time_s: float = INITIAL_SIMULATION_TIME_S
        self.door_phase_start_time_s: float = INITIAL_SIMULATION_TIME_S
        self.door_phase_end_time_s: float = INITIAL_SIMULATION_TIME_S

        # O(1) stale event cancellation tokens
        self.motion_version: int = ZERO_INT
        self.dwell_version: int = ZERO_INT

        # Utilization telemetry
        self.served_passengers: int = INITIAL_PASSENGER_COUNT
        self.total_stops: int = ZERO_INT
        self.total_floors_traveled_f: float = ZERO_DISTANCE_FLOORS
        self.peak_persons: int = INITIAL_PASSENGER_COUNT

    @property
    def elevator_id(self) -> str:
        """
        Return the unique string ID of this elevator car.

        Input:
            None.
        Output:
            str: ElevatorConfig.id.
        """
        return self.config.id

    @property
    def persons(self) -> int:
        """
        Return the current number of onboard passengers.

        Input:
            None.
        Output:
            int: Current onboard passenger count.
        """
        return len(self.onboard)

    @property
    def load_kg(self) -> float:
        """
        Return the current cumulative cabin load in kilograms.

        Input:
            None.
        Output:
            float: Sum of onboard passenger weights in kg.
        """
        return sum(
            (record.weight_kg for record in self.onboard), INITIAL_LOAD_KG
        )

    def can_board(
        self,
        extra_persons: int = SINGLE_PERSON_STEP,
        extra_weight_kg: float = DEFAULT_PASSENGER_WEIGHT_KG,
    ) -> bool:
        """
        Check whether the cabin can admit additional passenger(s) without
        exceeding either max_persons or max_weight_kg.

        Input:
            extra_persons (int): Number of additional passengers attempting to board.
            extra_weight_kg (float): Combined mass of additional passengers in kg.
        Output:
            bool: True if both person and weight limits remain satisfied.
        """
        return (
            self.persons + extra_persons <= self.config.max_persons
            and self.load_kg + extra_weight_kg
            <= self.config.max_weight_kg + FLOAT_TOLERANCE
        )

    def door_open_ratio_at(self, time_s: float) -> float:
        """
        Compute the normalized sliding-door openness ratio in [0.0, 1.0] at time_s.

        Input:
            time_s (float): Current simulation timestamp in seconds.
        Output:
            float: 0.0 (closed) to 1.0 (fully open).
        """
        if self.status == ElevatorStatus.BOARDING_ALIGHTING:
            return MAX_UNIT_FRACTION
        if self.status not in (
            ElevatorStatus.DOOR_OPENING,
            ElevatorStatus.DOOR_CLOSING,
        ):
            return MIN_UNIT_FRACTION
        span = self.door_phase_end_time_s - self.door_phase_start_time_s
        if span <= FLOAT_TOLERANCE:
            return (
                MAX_UNIT_FRACTION
                if self.status == ElevatorStatus.DOOR_OPENING
                else MIN_UNIT_FRACTION
            )
        frac = max(
            MIN_UNIT_FRACTION,
            min(MAX_UNIT_FRACTION, (time_s - self.door_phase_start_time_s) / span),
        )
        return (
            frac
            if self.status == ElevatorStatus.DOOR_OPENING
            else max(ZERO_FLOAT, MAX_UNIT_FRACTION - frac)
        )

    def sample_at(self, time_s: float) -> MotionSample:
        """
        Sample instantaneous position, velocity, and strict integer last-passed
        floor of this car at timestamp time_s.

        Input:
            time_s (float): Current simulation timestamp in seconds.
        Output:
            MotionSample: Exact kinematic sample (stationary if not MOVING).
        """
        if self.status != ElevatorStatus.MOVING:
            return MotionSample(
                position_floor=float(self.current_floor),
                velocity_floors_per_s=ZERO_VELOCITY_FLOORS_PER_S,
                last_passed_floor=self.current_floor,
            )
        elapsed = max(INITIAL_SIMULATION_TIME_S, time_s - self.leg_start_time_s)
        return KinematicsEngine.sample_motion(
            start_floor=self.leg_start_floor,
            end_floor=float(self.leg_target_floor),
            elapsed_s=elapsed,
            max_speed=self.config.max_speed_floors_per_s,
            acceleration=self.config.acceleration_floors_per_s2,
            initial_speed=self.leg_initial_speed,
        )

    def add_waiting_passenger(self, record: PassengerRecord) -> None:
        """
        Register an assigned passenger waiting for pickup at record.request.src.

        Input:
            record (PassengerRecord): Passenger record assigned to this elevator.
        Output:
            None.
        """
        floor = record.request.src
        self.waiting_by_floor.setdefault(floor, []).append(record)
        self.waiting_by_floor[floor].sort(
            key=lambda item: (item.request.time_s, item.request.request_id)
        )

    def has_pending_work(self) -> bool:
        """
        Check whether this elevator still has onboard or waiting passengers.

        Input:
            None.
        Output:
            bool: True if any passenger is onboard or waiting for pickup.
        """
        return bool(self.onboard) or any(
            bool(queue) for queue in self.waiting_by_floor.values()
        )

    def _is_reachable_ahead(
        self,
        floor: int,
        pos: float,
        vel: float,
        going_up: bool,
    ) -> bool:
        """
        Check whether a stop floor lies ahead in the sweep direction and is
        safely reachable within current braking distance when moving.

        Input:
            floor (int): Candidate integer stop floor.
            pos (float): Current continuous floor position.
            vel (float): Current signed velocity in floors/s.
            going_up (bool): True for upward sweep, False for downward sweep.
        Output:
            bool: True if floor can be served in the current directional pass.
        """
        in_dir = (
            floor >= pos - FLOAT_TOLERANCE
            if going_up
            else floor <= pos + FLOAT_TOLERANCE
        )
        if not in_dir:
            return False
        if self.status != ElevatorStatus.MOVING:
            return True
        return KinematicsEngine.can_stop_at_floor(
            pos, floor, vel, self.config.acceleration_floors_per_s2
        )

    def _order_directional_stops(
        self,
        active_set: set[int],
        pos: float,
        vel: float,
    ) -> list[int]:
        """
        Sort active stop floors according to the LOOK sweep algorithm and flip
        self.direction when no stops remain ahead.

        Input:
            active_set (set[int]): Required stops excluding any deferred current floor.
            pos (float): Current continuous floor position.
            vel (float): Current signed velocity in floors/s.
        Output:
            list[int]: Ordered LOOK stop sequence.
        """
        if self.direction == DIRECTION_IDLE:
            nearest = min(active_set, key=lambda fl: (abs(fl - pos), -fl))
            self.direction = (
                DIRECTION_DOWN if nearest < pos - FLOAT_TOLERANCE else DIRECTION_UP
            )
        going_up = self.direction == DIRECTION_UP
        ahead = sorted(
            (fl for fl in active_set if self._is_reachable_ahead(fl, pos, vel, going_up)),
            reverse=not going_up,
        )
        ahead_set = set(ahead)
        behind = sorted(
            (fl for fl in active_set if fl not in ahead_set),
            reverse=going_up,
        )
        if not ahead and behind:
            self.direction = DIRECTION_DOWN if going_up else DIRECTION_UP
        return ahead + behind

    def rebuild_stop_queue(
        self,
        time_s: float,
        defer_current_floor: bool = False,
    ) -> None:
        """
        Rebuild the directional LOOK stop_queue from all active onboard dropoffs
        and waiting passenger pickups, respecting mid-flight braking physics.

        Input:
            time_s (float): Current simulation timestamp in seconds.
            defer_current_floor (bool): If True, defer current_floor until after
                at least one other stop (used when car is full during current door cycle).
        Output:
            None: Updates self.stop_queue and self.direction in place.
        """
        required_floors: set[int] = {p.request.dst for p in self.onboard}
        for floor, waiting_list in self.waiting_by_floor.items():
            if waiting_list:
                required_floors.add(floor)
        if not required_floors:
            self.stop_queue = []
            if self.status == ElevatorStatus.IDLE:
                self.direction = DIRECTION_IDLE
            return

        sample = self.sample_at(time_s)
        deferred: list[int] = []
        active_set = set(required_floors)
        if (
            defer_current_floor
            and self.current_floor in active_set
            and len(active_set) > UNIT_STEP
        ):
            active_set.remove(self.current_floor)
            deferred.append(self.current_floor)

        ordered = self._order_directional_stops(
            active_set, sample.position_floor, sample.velocity_floors_per_s
        )
        self.stop_queue = ordered + deferred

    def start_leg(
        self,
        time_s: float,
        target_floor: int,
        start_pos: Optional[float] = None,
        initial_speed: float = ZERO_VELOCITY_FLOORS_PER_S,
    ) -> float:
        """
        Begin (or smoothly divert) a physical motion leg toward target_floor.

        Input:
            time_s (float): Departure or diversion timestamp in seconds.
            target_floor (int): Destination integer floor for this leg.
            start_pos (Optional[float]): Continuous start position (defaults to current_floor).
            initial_speed (float): Initial speed magnitude along motion direction (>= 0).
        Output:
            float: Exact arrival timestamp in simulation seconds.
        """
        origin = float(self.current_floor) if start_pos is None else start_pos
        distance = abs(float(target_floor) - origin)
        duration = KinematicsEngine.travel_time_from_velocity(
            distance_floors=distance,
            initial_speed=initial_speed,
            max_speed=self.config.max_speed_floors_per_s,
            acceleration=self.config.acceleration_floors_per_s2,
        )

        self.status = ElevatorStatus.MOVING
        self.leg_start_time_s = time_s
        self.leg_end_time_s = time_s + duration
        self.leg_start_floor = origin
        self.leg_target_floor = target_floor
        self.leg_initial_speed = abs(initial_speed)
        if target_floor > origin + FLOAT_TOLERANCE:
            self.direction = DIRECTION_UP
        elif target_floor < origin - FLOAT_TOLERANCE:
            self.direction = DIRECTION_DOWN
        self.motion_version += VERSION_STEP
        return self.leg_end_time_s

    def finish_leg_arrival(self) -> AnimationSegment:
        """
        Complete the active motion leg at leg_target_floor and record its trace segment.

        Input:
            None.
        Output:
            AnimationSegment: Completed kinematic MOVING segment for GUI playback.
        """
        self.total_floors_traveled_f += abs(
            float(self.leg_target_floor) - self.leg_start_floor
        )
        segment = AnimationSegment(
            elevator_id=self.elevator_id,
            start_time_s=self.leg_start_time_s,
            end_time_s=self.leg_end_time_s,
            start_floor=self.leg_start_floor,
            end_floor=float(self.leg_target_floor),
            initial_speed_floors_per_s=self.leg_initial_speed,
            status=ElevatorStatus.MOVING,
            persons=self.persons,
            load_kg=self.load_kg,
            onboard_destinations=tuple(p.request.dst for p in self.onboard),
        )
        self.current_floor = self.leg_target_floor
        if (
            self.stop_queue
            and self.stop_queue[FIRST_QUEUE_INDEX] == self.current_floor
        ):
            self.stop_queue.pop(FIRST_QUEUE_INDEX)
        return segment

    def to_elevator_state(self, time_s: float) -> ElevatorState:
        """
        Export a CONTRACT.md Section-8 ElevatorState snapshot with strictly int floor.

        Input:
            time_s (float): Snapshot timestamp in simulation seconds.
        Output:
            ElevatorState: Contract-compliant ElevatorState with integer floor.
        """
        sample = self.sample_at(time_s)
        return ElevatorState(
            elevator_id=self.elevator_id,
            time_s=time_s,
            floor=int(sample.last_passed_floor),
            queue=tuple(self.stop_queue),
            persons=self.persons,
            load_kg=self.load_kg,
        )

    def to_metrics(self) -> ElevatorMetrics:
        """
        Build an immutable ElevatorMetrics summary for this car.

        Input:
            None.
        Output:
            ElevatorMetrics: Per-elevator utilization summary.
        """
        return ElevatorMetrics(
            elevator_id=self.elevator_id,
            served_passengers=self.served_passengers,
            total_stops=self.total_stops,
            total_floors_traveled=int(round(self.total_floors_traveled_f)),
            peak_persons=self.peak_persons,
        )
