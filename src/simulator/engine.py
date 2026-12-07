"""Discrete-event SimulationEngine implementing exact CONTRACT.md physics & rules."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional

from src.constants import (
    DEFAULT_PASSENGER_WEIGHT_KG,
    FLOAT_TOLERANCE,
    INITIAL_RETRY_ATTEMPT,
    INITIAL_SIMULATION_TIME_S,
    MAX_OVERFLOW_RETRIES,
    RETRY_REQUEST_ID_SUFFIX,
    SINGLE_PERSON_STEP,
    ZERO_FLOAT,
    ZERO_INT,
)
from src.models import (
    BoardingTimeConfig,
    ElevatorState,
    ElevatorStatus,
    OutputRow,
    Request,
    SimulationConfig,
    SimulationSummary,
)
from src.physics import KinematicsEngine
from src.simulator.elevator_car import (
    FIRST_QUEUE_INDEX,
    VERSION_STEP,
    AnimationSegment,
    ElevatorCar,
    PassengerRecord,
)
from src.simulator.event_queue import EventQueue, SimEvent, SimEventType
from src.simulator.metrics_collector import MetricsCollector
from src.simulator.protocols import ElevatorAllocatorProtocol
from src.validation import ContractValidationError, ContractValidator


@dataclass(frozen=True)
class SimulationResult:
    """
    Complete artifact bundle returned by SimulationEngine.run().

    Input:
        output_rows (tuple[OutputRow, ...]): Contract-exact ASSIGN/PICKUP/DROPOFF rows.
        summary (SimulationSummary): Aggregated KPI summary and per-car metrics.
        trace_segments (tuple[AnimationSegment, ...]): Kinematic/door segments for 60 FPS GUI.
        state_history (tuple[ElevatorState, ...]): Integer-floor ElevatorState snapshots emitted.
        output_csv_text (str): Ready-to-save output.csv content.
    Output:
        SimulationResult: Immutable simulation output bundle.
    """

    output_rows: tuple[OutputRow, ...]
    summary: SimulationSummary
    trace_segments: tuple[AnimationSegment, ...]
    state_history: tuple[ElevatorState, ...]
    output_csv_text: str


class SimulationEngine:
    """
    Exact discrete-event elevator building simulator compliant with CONTRACT.md.
    Handles trapezoidal/triangular kinematics, door open/close cycles, seeded
    clamped-normal boarding/alighting times, person & weight capacity enforcement
    with deterministic Section-9 retries, and integer-floor ElevatorState sync.

    Input:
        config (SimulationConfig): Validated SimulationConfig.
        allocator (ElevatorAllocatorProtocol): Online allocation strategy or ESP32 adapter.
        validator (Optional[ContractValidator]): Optional reusable ContractValidator.
    Output:
        SimulationEngine: Ready-to-run simulation engine instance.
    """

    def __init__(
        self,
        config: SimulationConfig,
        allocator: ElevatorAllocatorProtocol,
        validator: Optional[ContractValidator] = None,
    ) -> None:
        """
        Bind building configuration, allocation algorithm, and strict validator.

        Input:
            config (SimulationConfig): Validated building & seed configuration.
            allocator (ElevatorAllocatorProtocol): Allocation strategy instance.
            validator (Optional[ContractValidator]): Optional reusable validator.
        Output:
            None.
        """
        self._config: SimulationConfig = config
        self._allocator: ElevatorAllocatorProtocol = allocator
        self._validator: ContractValidator = validator or ContractValidator()

    @staticmethod
    def _sample_boarding_duration(
        rng: random.Random,
        boarding_cfg: BoardingTimeConfig,
    ) -> float:
        """
        Draw one passenger boarding or alighting duration from Normal(mean, std)
        clamped below at min, strictly deterministic for a given RNG stream.

        Input:
            rng (random.Random): Isolated simulator RNG seeded by config.seed.
            boarding_cfg (BoardingTimeConfig): Elevator boarding distribution config.
        Output:
            float: Clamped non-negative boarding/alighting duration in seconds.
        """
        if boarding_cfg.std <= ZERO_FLOAT:
            return max(boarding_cfg.min, boarding_cfg.mean)
        drawn = rng.gauss(boarding_cfg.mean, boarding_cfg.std)
        return max(boarding_cfg.min, drawn)

    def run(self, requests: list[Request]) -> SimulationResult:
        """
        Execute a full deterministic discrete-event simulation for all requests.

        Input:
            requests (list[Request]): Chronological list of passenger Requests.
        Output:
            SimulationResult: Complete output rows, KPI summary, animation trace, and states.
        """
        # Isolated RNG strictly seeded by SimulationConfig.seed (Section 4)
        rng = random.Random(self._config.seed)
        event_queue = EventQueue()
        metrics = MetricsCollector(algorithm_name=self._allocator.name)
        trace_segments: list[AnimationSegment] = []
        state_history: list[ElevatorState] = []

        cars: dict[str, ElevatorCar] = {
            elev_cfg.id: ElevatorCar(elev_cfg)
            for elev_cfg in self._config.building.elevators
        }

        # Validate all incoming requests against Rule #6 before starting
        ordered_requests = sorted(
            requests, key=lambda req: (req.time_s, req.request_id)
        )
        used_request_ids: set[str] = set()
        for req in ordered_requests:
            self._validator.validate_request(req.to_dict(), self._config)
            if req.request_id in used_request_ids:
                raise ContractValidationError(
                    f"Duplicate request_id '{req.request_id}' in request stream.",
                    field_path="$.request_id",
                )
            used_request_ids.add(req.request_id)
            metrics.register_initial_request(req)
            event_queue.push(
                time_s=req.time_s,
                event_type=SimEventType.REQUEST_ARRIVAL,
                payload=PassengerRecord(
                    request=req,
                    root_request_id=req.request_id,
                    retry_count=ZERO_INT,
                    weight_kg=DEFAULT_PASSENGER_WEIGHT_KG,
                ),
            )

        self._allocator.initialize(self._config)
        sim_clock_s: float = INITIAL_SIMULATION_TIME_S

        while event_queue:
            event: SimEvent = event_queue.pop()
            sim_clock_s = max(sim_clock_s, event.time_s)

            if event.event_type == SimEventType.REQUEST_ARRIVAL:
                self._handle_request_arrival(
                    record=event.payload,
                    cars=cars,
                    event_queue=event_queue,
                    metrics=metrics,
                    rng=rng,
                    trace_segments=trace_segments,
                    state_history=state_history,
                )
            elif event.event_type == SimEventType.ELEVATOR_ARRIVAL:
                assert event.elevator_id is not None
                car = cars[event.elevator_id]
                if event.version != car.motion_version:
                    continue
                self._handle_elevator_arrival(
                    car=car,
                    time_s=event.time_s,
                    event_queue=event_queue,
                    trace_segments=trace_segments,
                    state_history=state_history,
                )
            elif event.event_type == SimEventType.DOOR_OPENED:
                assert event.elevator_id is not None
                car = cars[event.elevator_id]
                self._handle_door_opened(
                    car=car,
                    time_s=event.time_s,
                    event_queue=event_queue,
                    metrics=metrics,
                    rng=rng,
                    trace_segments=trace_segments,
                    state_history=state_history,
                    used_request_ids=used_request_ids,
                )
            elif event.event_type == SimEventType.DWELL_COMPLETE:
                assert event.elevator_id is not None
                car = cars[event.elevator_id]
                if event.version != car.dwell_version:
                    continue
                self._handle_dwell_complete(
                    car=car,
                    time_s=event.time_s,
                    event_queue=event_queue,
                    trace_segments=trace_segments,
                )
            elif event.event_type == SimEventType.DOOR_CLOSED:
                assert event.elevator_id is not None
                car = cars[event.elevator_id]
                self._handle_door_closed(
                    car=car,
                    time_s=event.time_s,
                    event_queue=event_queue,
                    trace_segments=trace_segments,
                    state_history=state_history,
                )

        elevator_metrics = tuple(
            cars[elev_cfg.id].to_metrics()
            for elev_cfg in self._config.building.elevators
        )
        summary = metrics.compute_summary(
            elevator_metrics=elevator_metrics,
            simulation_end_time_s=sim_clock_s,
        )
        return SimulationResult(
            output_rows=tuple(metrics.output_rows),
            summary=summary,
            trace_segments=tuple(trace_segments),
            state_history=tuple(state_history),
            output_csv_text=metrics.to_csv_string(),
        )

    def _emit_state(
        self,
        car: ElevatorCar,
        time_s: float,
        state_history: list[ElevatorState],
    ) -> None:
        """
        Publish an integer-floor ElevatorState snapshot to the allocator and history.

        Input:
            car (ElevatorCar): Elevator whose telemetry is being published.
            time_s (float): Snapshot timestamp in simulation seconds.
            state_history (list[ElevatorState]): Accumulator of emitted state snapshots.
        Output:
            None.
        """
        state = car.to_elevator_state(time_s)
        state_history.append(state)
        self._allocator.update_state(state)

    def _handle_request_arrival(
        self,
        record: PassengerRecord,
        cars: dict[str, ElevatorCar],
        event_queue: EventQueue,
        metrics: MetricsCollector,
        rng: random.Random,
        trace_segments: list[AnimationSegment],
        state_history: list[ElevatorState],
    ) -> None:
        """
        Query the allocator for an incoming Request, enforce Rule #8, log ASSIGN,
        and dispatch/update the assigned ElevatorCar.

        Input:
            record (PassengerRecord): Incoming passenger request record.
            cars (dict[str, ElevatorCar]): Map of elevator_id to ElevatorCar.
            event_queue (EventQueue): Active discrete-event priority queue.
            metrics (MetricsCollector): Active metrics recorder.
            rng (random.Random): Isolated seeded RNG for boarding draws.
            trace_segments (list[AnimationSegment]): Animation trace accumulator.
            state_history (list[ElevatorState]): Emitted ElevatorState history.
        Output:
            None.
        """
        request = record.request
        response = self._allocator.allocate(request)
        validated_resp = self._validator.validate_response(
            response.to_dict(),
            request=request,
            config=self._config,
        )
        metrics.record_assign(request, validated_resp.elevator_id)

        car = cars[validated_resp.elevator_id]
        time_s = request.time_s

        # Case 1: Doors are already open & boarding at passenger's origin floor
        if (
            car.status == ElevatorStatus.BOARDING_ALIGHTING
            and car.current_floor == request.src
            and car.can_board(SINGLE_PERSON_STEP, record.weight_kg)
        ):
            car.onboard.append(record)
            car.peak_persons = max(car.peak_persons, car.persons)
            metrics.record_pickup(request, car.elevator_id, time_s)
            extra_dwell = self._sample_boarding_duration(
                rng, car.config.boarding_time_s
            )
            prev_dwell_end = max(car.dwell_end_time_s, time_s)
            car.dwell_end_time_s = prev_dwell_end + extra_dwell
            car.dwell_version += VERSION_STEP
            if car.dwell_end_time_s > prev_dwell_end + FLOAT_TOLERANCE:
                trace_segments.append(
                    AnimationSegment(
                        elevator_id=car.elevator_id,
                        start_time_s=prev_dwell_end,
                        end_time_s=car.dwell_end_time_s,
                        start_floor=float(car.current_floor),
                        end_floor=float(car.current_floor),
                        initial_speed_floors_per_s=ZERO_FLOAT,
                        status=ElevatorStatus.BOARDING_ALIGHTING,
                        persons=car.persons,
                        load_kg=car.load_kg,
                        onboard_destinations=tuple(
                            p.request.dst for p in car.onboard
                        ),
                    )
                )
            event_queue.push(
                time_s=car.dwell_end_time_s,
                event_type=SimEventType.DWELL_COMPLETE,
                elevator_id=car.elevator_id,
                version=car.dwell_version,
            )
            car.rebuild_stop_queue(time_s, defer_current_floor=True)
            self._emit_state(car, time_s, state_history)
            return

        car.add_waiting_passenger(record)
        defer_here = (
            car.status
            in (
                ElevatorStatus.BOARDING_ALIGHTING,
                ElevatorStatus.DOOR_CLOSING,
            )
            and car.current_floor == request.src
        )
        car.rebuild_stop_queue(time_s, defer_current_floor=defer_here)

        if car.status == ElevatorStatus.IDLE:
            self._dispatch_idle_car(
                car=car,
                time_s=time_s,
                event_queue=event_queue,
                trace_segments=trace_segments,
            )
        elif car.status == ElevatorStatus.MOVING:
            # Check if LOOK inserted a safely reachable closer stop ahead
            if (
                car.stop_queue
                and car.stop_queue[FIRST_QUEUE_INDEX] != car.leg_target_floor
            ):
                new_target = car.stop_queue[FIRST_QUEUE_INDEX]
                sample = car.sample_at(time_s)
                if KinematicsEngine.can_stop_at_floor(
                    current_pos=sample.position_floor,
                    target_floor=new_target,
                    velocity=sample.velocity_floors_per_s,
                    acceleration=car.config.acceleration_floors_per_s2,
                ):
                    # Record partial motion segment up to diversion timestamp
                    if time_s > car.leg_start_time_s + FLOAT_TOLERANCE:
                        car.total_floors_traveled_f += abs(
                            sample.position_floor - car.leg_start_floor
                        )
                        trace_segments.append(
                            AnimationSegment(
                                elevator_id=car.elevator_id,
                                start_time_s=car.leg_start_time_s,
                                end_time_s=time_s,
                                start_floor=car.leg_start_floor,
                                end_floor=sample.position_floor,
                                initial_speed_floors_per_s=car.leg_initial_speed,
                                status=ElevatorStatus.MOVING,
                                persons=car.persons,
                                load_kg=car.load_kg,
                                onboard_destinations=tuple(
                                    p.request.dst for p in car.onboard
                                ),
                            )
                        )
                    arrival_t = car.start_leg(
                        time_s=time_s,
                        target_floor=new_target,
                        start_pos=sample.position_floor,
                        initial_speed=abs(sample.velocity_floors_per_s),
                    )
                    event_queue.push(
                        time_s=arrival_t,
                        event_type=SimEventType.ELEVATOR_ARRIVAL,
                        elevator_id=car.elevator_id,
                        version=car.motion_version,
                    )

        self._emit_state(car, time_s, state_history)

    def _dispatch_idle_car(
        self,
        car: ElevatorCar,
        time_s: float,
        event_queue: EventQueue,
        trace_segments: list[AnimationSegment],
    ) -> None:
        """
        Transition an IDLE elevator either directly into DOOR_OPENING (if the next
        stop is its current floor) or into MOVING toward stop_queue[0].

        Input:
            car (ElevatorCar): Idle elevator with a non-empty stop_queue.
            time_s (float): Dispatch timestamp in simulation seconds.
            event_queue (EventQueue): Discrete-event priority queue.
            trace_segments (list[AnimationSegment]): Animation trace accumulator.
        Output:
            None.
        """
        if not car.stop_queue:
            car.status = ElevatorStatus.IDLE
            return

        next_floor = car.stop_queue[FIRST_QUEUE_INDEX]
        if next_floor == car.current_floor:
            car.stop_queue.pop(FIRST_QUEUE_INDEX)
            self._begin_door_opening(
                car=car,
                time_s=time_s,
                event_queue=event_queue,
                trace_segments=trace_segments,
            )
            return

        arrival_t = car.start_leg(time_s=time_s, target_floor=next_floor)
        event_queue.push(
            time_s=arrival_t,
            event_type=SimEventType.ELEVATOR_ARRIVAL,
            elevator_id=car.elevator_id,
            version=car.motion_version,
        )

    def _begin_door_opening(
        self,
        car: ElevatorCar,
        time_s: float,
        event_queue: EventQueue,
        trace_segments: list[AnimationSegment],
    ) -> None:
        """
        Start opening elevator doors at car.current_floor and schedule DOOR_OPENED.

        Input:
            car (ElevatorCar): Stationary car initiating door opening.
            time_s (float): Door-open start timestamp.
            event_queue (EventQueue): Discrete-event priority queue.
            trace_segments (list[AnimationSegment]): Animation trace accumulator.
        Output:
            None.
        """
        car.status = ElevatorStatus.DOOR_OPENING
        door_open_done_t = time_s + car.config.door_open_s
        trace_segments.append(
            AnimationSegment(
                elevator_id=car.elevator_id,
                start_time_s=time_s,
                end_time_s=door_open_done_t,
                start_floor=float(car.current_floor),
                end_floor=float(car.current_floor),
                initial_speed_floors_per_s=ZERO_FLOAT,
                status=ElevatorStatus.DOOR_OPENING,
                persons=car.persons,
                load_kg=car.load_kg,
                onboard_destinations=tuple(p.request.dst for p in car.onboard),
            )
        )
        event_queue.push(
            time_s=door_open_done_t,
            event_type=SimEventType.DOOR_OPENED,
            elevator_id=car.elevator_id,
        )

    def _handle_elevator_arrival(
        self,
        car: ElevatorCar,
        time_s: float,
        event_queue: EventQueue,
        trace_segments: list[AnimationSegment],
        state_history: list[ElevatorState],
    ) -> None:
        """
        Finalize motion leg arrival at target_floor and initiate door opening.

        Input:
            car (ElevatorCar): Arriving elevator car.
            time_s (float): Exact arrival timestamp.
            event_queue (EventQueue): Discrete-event priority queue.
            trace_segments (list[AnimationSegment]): Animation trace accumulator.
            state_history (list[ElevatorState]): Emitted state snapshot list.
        Output:
            None.
        """
        trace_segments.append(car.finish_leg_arrival())
        self._begin_door_opening(
            car=car,
            time_s=time_s,
            event_queue=event_queue,
            trace_segments=trace_segments,
        )
        self._emit_state(car, time_s, state_history)

    def _build_retry_request_id(
        self,
        root_request_id: str,
        retry_attempt: int,
        used_request_ids: set[str],
    ) -> str:
        """
        Create a deterministic, collision-free Section-9 retry request_id
        (e.g., 'R1_retry1').

        Input:
            root_request_id (str): Original request_id before retries.
            retry_attempt (int): 1-based retry attempt counter.
            used_request_ids (set[str]): Registry of all previously allocated IDs.
        Output:
            str: Guaranteed unique deterministic retry request_id.
        """
        attempt = retry_attempt
        candidate = f"{root_request_id}{RETRY_REQUEST_ID_SUFFIX}{attempt}"
        while candidate in used_request_ids:
            attempt += SINGLE_PERSON_STEP
            candidate = f"{root_request_id}{RETRY_REQUEST_ID_SUFFIX}{attempt}"
        used_request_ids.add(candidate)
        return candidate

    def _handle_door_opened(
        self,
        car: ElevatorCar,
        time_s: float,
        event_queue: EventQueue,
        metrics: MetricsCollector,
        rng: random.Random,
        trace_segments: list[AnimationSegment],
        state_history: list[ElevatorState],
        used_request_ids: set[str],
    ) -> None:
        """
        Execute alighting-before-boarding at door-open completion time_s, logging
        all DROPOFF and PICKUP events at exact timestamp time_s (Section 12) and
        emitting Section-9 full-car retry requests for unboarded passengers.

        Input:
            car (ElevatorCar): Elevator whose doors just finished opening.
            time_s (float): Exact door-open completion timestamp.
            event_queue (EventQueue): Discrete-event priority queue.
            metrics (MetricsCollector): Active metrics recorder.
            rng (random.Random): Isolated seeded RNG for boarding/alighting draws.
            trace_segments (list[AnimationSegment]): Animation trace accumulator.
            state_history (list[ElevatorState]): Emitted state snapshot list.
            used_request_ids (set[str]): Registry of used request IDs.
        Output:
            None.
        """
        car.status = ElevatorStatus.BOARDING_ALIGHTING
        car.total_stops += SINGLE_PERSON_STEP
        floor = car.current_floor
        dwell_duration_s: float = ZERO_FLOAT

        # 1. Alight passengers whose destination is this floor FIRST (frees capacity)
        remaining_onboard: list[PassengerRecord] = []
        alighting: list[PassengerRecord] = []
        for passenger in car.onboard:
            if passenger.request.dst == floor:
                alighting.append(passenger)
            else:
                remaining_onboard.append(passenger)
        car.onboard = remaining_onboard

        for passenger in alighting:
            car.served_passengers += SINGLE_PERSON_STEP
            metrics.record_dropoff(passenger.request, car.elevator_id, time_s)
            dwell_duration_s += self._sample_boarding_duration(
                rng, car.config.boarding_time_s
            )

        # 2. Board waiting passengers at this floor in (time_s, request_id) order
        waiting_here = car.waiting_by_floor.pop(floor, [])
        overflow_passengers: list[PassengerRecord] = []
        for passenger in waiting_here:
            if car.can_board(SINGLE_PERSON_STEP, passenger.weight_kg):
                car.onboard.append(passenger)
                car.peak_persons = max(car.peak_persons, car.persons)
                metrics.record_pickup(passenger.request, car.elevator_id, time_s)
                dwell_duration_s += self._sample_boarding_duration(
                    rng, car.config.boarding_time_s
                )
            else:
                overflow_passengers.append(passenger)

        # 3. Section 9: Emit deterministic retry Request for every unboarded passenger
        for overflow in overflow_passengers:
            next_attempt = overflow.retry_count + INITIAL_RETRY_ATTEMPT
            if next_attempt > MAX_OVERFLOW_RETRIES:
                raise RuntimeError(
                    f"Max overflow retries ({MAX_OVERFLOW_RETRIES}) exceeded for "
                    f"request '{overflow.root_request_id}' at floor {floor}."
                )
            retry_id = self._build_retry_request_id(
                root_request_id=overflow.root_request_id,
                retry_attempt=next_attempt,
                used_request_ids=used_request_ids,
            )
            retry_request = Request(
                request_id=retry_id,
                time_s=time_s,
                src=overflow.request.src,
                dst=overflow.request.dst,
            )
            metrics.record_overflow_retry(overflow.root_request_id, retry_id)
            event_queue.push(
                time_s=time_s,
                event_type=SimEventType.REQUEST_ARRIVAL,
                payload=PassengerRecord(
                    request=retry_request,
                    root_request_id=overflow.root_request_id,
                    retry_count=next_attempt,
                    weight_kg=overflow.weight_kg,
                ),
            )

        car.dwell_end_time_s = time_s + dwell_duration_s
        car.dwell_version += VERSION_STEP
        trace_segments.append(
            AnimationSegment(
                elevator_id=car.elevator_id,
                start_time_s=time_s,
                end_time_s=car.dwell_end_time_s,
                start_floor=float(floor),
                end_floor=float(floor),
                initial_speed_floors_per_s=ZERO_FLOAT,
                status=ElevatorStatus.BOARDING_ALIGHTING,
                persons=car.persons,
                load_kg=car.load_kg,
                onboard_destinations=tuple(p.request.dst for p in car.onboard),
            )
        )
        event_queue.push(
            time_s=car.dwell_end_time_s,
            event_type=SimEventType.DWELL_COMPLETE,
            elevator_id=car.elevator_id,
            version=car.dwell_version,
        )

        car.rebuild_stop_queue(time_s, defer_current_floor=True)
        self._emit_state(car, time_s, state_history)

    def _handle_dwell_complete(
        self,
        car: ElevatorCar,
        time_s: float,
        event_queue: EventQueue,
        trace_segments: list[AnimationSegment],
    ) -> None:
        """
        Finish boarding/alighting dwell and begin closing doors (door_close_s).

        Input:
            car (ElevatorCar): Elevator finishing dwell period.
            time_s (float): Dwell completion timestamp.
            event_queue (EventQueue): Discrete-event priority queue.
            trace_segments (list[AnimationSegment]): Animation trace accumulator.
        Output:
            None.
        """
        car.status = ElevatorStatus.DOOR_CLOSING
        close_done_t = time_s + car.config.door_close_s
        trace_segments.append(
            AnimationSegment(
                elevator_id=car.elevator_id,
                start_time_s=time_s,
                end_time_s=close_done_t,
                start_floor=float(car.current_floor),
                end_floor=float(car.current_floor),
                initial_speed_floors_per_s=ZERO_FLOAT,
                status=ElevatorStatus.DOOR_CLOSING,
                persons=car.persons,
                load_kg=car.load_kg,
                onboard_destinations=tuple(p.request.dst for p in car.onboard),
            )
        )
        event_queue.push(
            time_s=close_done_t,
            event_type=SimEventType.DOOR_CLOSED,
            elevator_id=car.elevator_id,
        )

    def _handle_door_closed(
        self,
        car: ElevatorCar,
        time_s: float,
        event_queue: EventQueue,
        trace_segments: list[AnimationSegment],
        state_history: list[ElevatorState],
    ) -> None:
        """
        Complete door closing and either depart for the next stop or enter IDLE.

        Input:
            car (ElevatorCar): Elevator whose doors just finished closing.
            time_s (float): Door-close completion timestamp.
            event_queue (EventQueue): Discrete-event priority queue.
            trace_segments (list[AnimationSegment]): Animation trace accumulator.
            state_history (list[ElevatorState]): Emitted state snapshot list.
        Output:
            None.
        """
        # Defer current_floor only if onboard passengers must be dropped off first
        defer_here = bool(car.onboard) and not car.can_board()
        car.status = ElevatorStatus.IDLE
        car.rebuild_stop_queue(time_s, defer_current_floor=defer_here)
        if car.stop_queue:
            self._dispatch_idle_car(
                car=car,
                time_s=time_s,
                event_queue=event_queue,
                trace_segments=trace_segments,
            )
        self._emit_state(car, time_s, state_history)
