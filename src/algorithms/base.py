"""Strategy Pattern ABC (AllocationAlgorithm) and shared ShadowElevator model."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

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
    SINGLE_PERSON_STEP,
    UNIT_STEP,
    ZERO_INT,
)
from src.models import (
    ElevatorConfig,
    ElevatorState,
    Request,
    Response,
    SimulationConfig,
)


@dataclass
class ShadowPassenger:
    """
    Allocator-side internal tracking record for a passenger assigned to a car.

    Input:
        request_id (str): Request identifier.
        src (int): Passenger origin floor.
        dst (int): Passenger destination floor.
        assign_time_s (float): Request arrival timestamp in seconds.
        boarded (bool): True once estimated/observed as onboard the cabin.
        weight_kg (float): Assumed passenger mass in kg.
    Output:
        ShadowPassenger: Mutable internal passenger tracking record.
    """

    request_id: str
    src: int
    dst: int
    assign_time_s: float
    boarded: bool = False
    weight_kg: float = DEFAULT_PASSENGER_WEIGHT_KG


class ShadowElevator:
    """
    Internal shadow state maintained by an AllocationAlgorithm for one elevator
    car, reconciled continuously from CONTRACT.md Section-8 ElevatorState snapshots.

    Input:
        config (ElevatorConfig): Static elevator specification.
    Output:
        ShadowElevator: Initialized shadow car at config.initial_floor (t=0).
    """

    def __init__(self, config: ElevatorConfig) -> None:
        """
        Initialize shadow elevator state matching t=0 resting contract conditions.

        Input:
            config (ElevatorConfig): Static elevator specification.
        Output:
            None.
        """
        self.config: ElevatorConfig = config
        self.current_floor: int = config.initial_floor
        self.last_update_time_s: float = INITIAL_SIMULATION_TIME_S
        self.direction: int = DIRECTION_IDLE
        self.stop_queue: list[int] = []
        self.onboard_persons: int = INITIAL_PASSENGER_COUNT
        self.onboard_load_kg: float = INITIAL_LOAD_KG
        self.departed_floor: bool = False
        self.active_passengers: list[ShadowPassenger] = []

    @property
    def elevator_id(self) -> str:
        """
        Return the unique string identifier of this shadow elevator.

        Input:
            None.
        Output:
            str: ElevatorConfig.id.
        """
        return self.config.id

    def has_capacity_for_additional(
        self,
        extra_persons: int = SINGLE_PERSON_STEP,
        extra_weight_kg: float = DEFAULT_PASSENGER_WEIGHT_KG,
    ) -> bool:
        """
        Check whether this car has projected headroom for an extra passenger
        considering both current onboard load and active assigned commitments.

        Input:
            extra_persons (int): Additional passenger count to test.
            extra_weight_kg (float): Additional mass in kg to test.
        Output:
            bool: True if both max_persons and max_weight_kg headroom remain.
        """
        committed_persons = max(self.onboard_persons, len(self.active_passengers))
        committed_weight = max(
            self.onboard_load_kg,
            committed_persons * DEFAULT_PASSENGER_WEIGHT_KG,
        )
        return (
            committed_persons + extra_persons <= self.config.max_persons
            and committed_weight + extra_weight_kg
            <= self.config.max_weight_kg + FLOAT_TOLERANCE
        )

    def register_assignment(self, request: Request) -> None:
        """
        Track a newly assigned passenger inside this shadow elevator.

        Input:
            request (Request): Newly assigned Request.
        Output:
            None.
        """
        self.active_passengers.append(
            ShadowPassenger(
                request_id=request.request_id,
                src=request.src,
                dst=request.dst,
                assign_time_s=request.time_s,
                boarded=False,
                weight_kg=DEFAULT_PASSENGER_WEIGHT_KG,
            )
        )

    def _reconcile_passengers(
        self,
        state: ElevatorState,
        just_arrived: bool,
    ) -> None:
        """
        Reconcile tracked active_passengers against an incoming ElevatorState
        without prematurely promoting waiters on arrival or dropping waiters
        assigned during DOOR_CLOSING.

        Input:
            state (ElevatorState): Latest integer-floor elevator telemetry.
            just_arrived (bool): True if state.floor changed since last update.
        Output:
            None: Updates self.active_passengers in place.
        """
        queued_set = set(self.stop_queue)
        grace_window_s = (
            self.config.door_open_s + self.config.door_close_s + FLOAT_TOLERANCE
        )
        surviving_boarded: list[ShadowPassenger] = []
        waiting_list: list[ShadowPassenger] = []
        for pax in self.active_passengers:
            if pax.boarded:
                if pax.dst == state.floor and pax.dst not in queued_set:
                    continue
                if pax.dst not in queued_set and self.onboard_persons == ZERO_INT:
                    continue
                surviving_boarded.append(pax)
            else:
                waiting_list.append(pax)

        reconciled: list[ShadowPassenger] = list(surviving_boarded)
        boarded_count = len(surviving_boarded)
        for pax in waiting_list:
            if pax.src == state.floor and pax.src not in queued_set:
                can_confirm_boarded = (
                    state.persons is None or boarded_count < self.onboard_persons
                )
                if pax.dst in queued_set and can_confirm_boarded:
                    pax.boarded = True
                    boarded_count += UNIT_STEP
                    reconciled.append(pax)
                elif just_arrived or state.time_s <= pax.assign_time_s + grace_window_s:
                    reconciled.append(pax)
                continue
            if not self.stop_queue and self.onboard_persons == ZERO_INT:
                if state.time_s <= pax.assign_time_s + grace_window_s:
                    reconciled.append(pax)
                continue
            reconciled.append(pax)
        self.active_passengers = reconciled

    def sync_from_state(self, state: ElevatorState) -> None:
        """
        Reconcile shadow state from a live CONTRACT.md ElevatorState snapshot.

        Input:
            state (ElevatorState): Latest integer-floor elevator telemetry.
        Output:
            None: Updates floor, queue, direction, sensor load, and active passengers.
        """
        prev_floor = self.current_floor
        prev_time = self.last_update_time_s
        prev_queue = list(self.stop_queue)
        prev_persons = self.onboard_persons

        self.current_floor = state.floor
        self.last_update_time_s = state.time_s
        self.stop_queue = list(state.queue)

        if state.persons is not None:
            self.onboard_persons = state.persons
        if state.load_kg is not None:
            self.onboard_load_kg = state.load_kg

        if self.stop_queue:
            next_stop = self.stop_queue[FIRST_INDEX]
            if next_stop > self.current_floor:
                self.direction = DIRECTION_UP
            elif next_stop < self.current_floor:
                self.direction = DIRECTION_DOWN
        else:
            self.direction = DIRECTION_IDLE

        if not self.stop_queue or self.stop_queue[FIRST_INDEX] == self.current_floor:
            self.departed_floor = False
        elif prev_floor != state.floor:
            arrived_at_head = bool(prev_queue) and prev_queue[FIRST_INDEX] == state.floor
            self.departed_floor = not arrived_at_head
        else:
            deferred_here = state.floor in self.stop_queue
            same_state_heartbeat = (
                state.time_s > prev_time + FLOAT_TOLERANCE
                and self.stop_queue == prev_queue
                and self.onboard_persons == prev_persons
            )
            self.departed_floor = deferred_here or same_state_heartbeat

        self._reconcile_passengers(state, just_arrived=prev_floor != state.floor)


class AllocationAlgorithm(ABC):
    """
    Abstract Strategy Pattern base class for all online elevator allocation
    algorithms (FCFS, SCAN, Smart Destination Dispatch, and ESP32 remote adapter).

    Input:
        None (Abstract Base Class).
    Output:
        AllocationAlgorithm: Concrete subclass implementing initialize/allocate/update_state.
    """

    def __init__(self) -> None:
        """
        Initialize shared configuration and shadow elevator storage.

        Input:
            None.
        Output:
            None.
        """
        self._config: Optional[SimulationConfig] = None
        self._shadows: dict[str, ShadowElevator] = {}

    @property
    @abstractmethod
    def name(self) -> str:
        """
        Return the canonical algorithm identifier (e.g., 'fcfs', 'scan', 'smart_dd').

        Input:
            None.
        Output:
            str: Algorithm name string.
        """

    def initialize(self, config: SimulationConfig) -> None:
        """
        Initialize internal shadow elevators from SimulationConfig at t=0.

        Input:
            config (SimulationConfig): Validated SimulationConfig.
        Output:
            None.
        """
        self._config = config
        self._shadows = {
            elev_cfg.id: ShadowElevator(elev_cfg)
            for elev_cfg in config.building.elevators
        }

    def update_state(self, state: ElevatorState) -> None:
        """
        Reconcile the matching ShadowElevator from a live ElevatorState snapshot.

        Input:
            state (ElevatorState): Latest dynamic elevator telemetry.
        Output:
            None.
        """
        shadow = self._shadows.get(state.elevator_id)
        if shadow is not None:
            shadow.sync_from_state(state)

    def close(self) -> None:
        """
        Release any external transport resources held by this allocator.

        Input:
            None.
        Output:
            None.
        """
        return None

    def _eligible_shadows(self, request: Request) -> list[ShadowElevator]:
        """
        Return all ShadowElevators that serve both request.src and request.dst,
        strictly enforcing CONTRACT.md Section 13 Rule #8.

        Input:
            request (Request): Incoming passenger request.
        Output:
            list[ShadowElevator]: Non-empty list of eligible shadow elevators.
        """
        if self._config is None:
            raise RuntimeError(
                f"Algorithm '{self.name}' must be initialized before allocate()."
            )
        eligible = [
            shadow
            for shadow in self._shadows.values()
            if shadow.config.serves_trip(request.src, request.dst)
        ]
        if not eligible:
            raise ValueError(
                f"No eligible elevator serves trip ({request.src} -> {request.dst})."
            )
        return eligible

    @abstractmethod
    def allocate(self, request: Request) -> Response:
        """
        Select an eligible elevator for an incoming online Request and return
        an irrevocable CONTRACT.md Response.

        Input:
            request (Request): Incoming passenger Destination Dispatch request.
        Output:
            Response: Irrevocable assignment containing request_id and elevator_id.
        """
