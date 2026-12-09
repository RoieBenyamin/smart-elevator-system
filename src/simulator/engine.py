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
    LAST_INDEX,
    MAX_OVERFLOW_RETRIES,
    RETRY_REQUEST_ID_SUFFIX,
    RETRY_SAFETY_MULTIPLIER,
    SINGLE_PERSON_STEP,
    UNIT_STEP,
    ZERO_FLOAT,
    ZERO_INT,
    ZERO_VELOCITY_FLOORS_PER_S,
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


@dataclass
class _SimulationContext:
    """
    Internal mutable runtime context bundling queues, cars, RNG, and telemetry
    for one SimulationEngine.run() execution.

    Input:
        rng (random.Random): Isolated seeded RNG stream.
        event_queue (EventQueue): Priority event queue.
        metrics (MetricsCollector): KPI & output.csv collector.
        cars (dict[str, ElevatorCar]): Map of elevator_id to ElevatorCar.
        trace_segments (list[AnimationSegment]): Playback animation segments.
        state_history (list[ElevatorState]): Emitted ElevatorState snapshots.
        used_request_ids (set[str]): Registry of allocated request IDs.
        max_full_car_retries (int): Scaled safety cap for valid full-car bursts.
    Output:
        _SimulationContext: Ephemeral per-run state container.
    """

    rng: random.Random
    event_queue: EventQueue
    metrics: MetricsCollector
    cars: dict[str, ElevatorCar]
    trace_segments: list[AnimationSegment]
    state_history: list[ElevatorState]
    used_request_ids: set[str]
    max_full_car_retries: int


def _append_car_segment(
    trace_segments: list[AnimationSegment],
    car: ElevatorCar,
    start_time_s: float,
    end_time_s: float,
    start_floor: float,
    end_floor: float,
    status: ElevatorStatus,
    initial_speed: float = ZERO_VELOCITY_FLOORS_PER_S,
    final_speed: float = ZERO_VELOCITY_FLOORS_PER_S,
) -> None:
    """
    Append one AnimationSegment snapshot for car to trace_segments.

    Input:
        trace_segments (list[AnimationSegment]): Trace accumulator list.
        car (ElevatorCar): Source elevator car for cabin load & destinations.
        start_time_s (float): Segment start timestamp in seconds.
        end_time_s (float): Segment end timestamp in seconds.
        start_floor (float): Floor coordinate at segment start.
        end_floor (float): Floor coordinate at segment end.
        status (ElevatorStatus): Operational state during this segment.
        initial_speed (float): Initial speed magnitude in floors/s.
        final_speed (float): Final speed magnitude in floors/s.
    Output:
        None.
    """
    trace_segments.append(
        AnimationSegment(
            elevator_id=car.elevator_id,
            start_time_s=start_time_s,
            end_time_s=end_time_s,
            start_floor=start_floor,
            end_floor=end_floor,
            initial_speed_floors_per_s=initial_speed,
            final_speed_floors_per_s=final_speed,
            status=status,
            persons=car.persons,
            load_kg=car.load_kg,
            onboard_destinations=tuple(p.request.dst for p in car.onboard),
        )
    )


def _require_elevator_car(
    event: SimEvent,
    cars: dict[str, ElevatorCar],
) -> ElevatorCar:
    """
    Resolve the ElevatorCar referenced by a car-scoped SimEvent without relying on assert.

    Input:
        event (SimEvent): Discrete simulation event requiring elevator_id.
        cars (dict[str, ElevatorCar]): Active elevator car lookup map.
    Output:
        ElevatorCar: Target elevator car instance.
    """
    if event.elevator_id is None or event.elevator_id not in cars:
        raise RuntimeError(
            f"SimEvent {event.event_type.name} missing valid elevator_id: {event.elevator_id!r}."
        )
    return cars[event.elevator_id]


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

    def _prepare_context(self, requests: list[Request]) -> _SimulationContext:
        """
        Validate incoming requests, seed the isolated RNG, initialize cars, and
        enqueue all initial REQUEST_ARRIVAL events.

        Input:
            requests (list[Request]): Incoming passenger request list.
        Output:
            _SimulationContext: Populated runtime context ready for event execution.
        """
        ordered = sorted(requests, key=lambda req: (req.time_s, req.request_id))
        ctx = _SimulationContext(
            rng=random.Random(self._config.seed),
            event_queue=EventQueue(),
            metrics=MetricsCollector(algorithm_name=self._allocator.name),
            cars={
                elev_cfg.id: ElevatorCar(elev_cfg)
                for elev_cfg in self._config.building.elevators
            },
            trace_segments=[],
            state_history=[],
            used_request_ids=set(),
            max_full_car_retries=max(
                MAX_OVERFLOW_RETRIES,
                len(ordered) * RETRY_SAFETY_MULTIPLIER,
            ),
        )
        for req in ordered:
            self._validator.validate_request(req.to_dict(), self._config)
            if req.request_id in ctx.used_request_ids:
                raise ContractValidationError(
                    f"Duplicate request_id '{req.request_id}' in request stream.",
                    field_path="$.request_id",
                )
            ctx.used_request_ids.add(req.request_id)
            ctx.metrics.register_initial_request(req)
            ctx.event_queue.push(
                time_s=req.time_s,
                event_type=SimEventType.REQUEST_ARRIVAL,
                payload=PassengerRecord(
                    request=req,
                    root_request_id=req.request_id,
                    retry_count=ZERO_INT,
                    weight_kg=DEFAULT_PASSENGER_WEIGHT_KG,
                ),
            )
        return ctx

    def _dispatch_event(self, event: SimEvent, ctx: _SimulationContext) -> None:
        """
        Dispatch one popped SimEvent to its corresponding state-machine handler.

        Input:
            event (SimEvent): Next chronological event from the min-heap.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        if event.event_type == SimEventType.REQUEST_ARRIVAL:
            self._handle_request_arrival(event.payload, ctx)
            return
        car = _require_elevator_car(event, ctx.cars)
        if event.event_type == SimEventType.ELEVATOR_ARRIVAL:
            if event.version == car.motion_version:
                self._handle_elevator_arrival(car, event.time_s, ctx)
        elif event.event_type == SimEventType.DOOR_OPENED:
            self._handle_door_opened(car, event.time_s, ctx)
        elif event.event_type == SimEventType.DWELL_COMPLETE:
            if event.version == car.dwell_version:
                self._handle_dwell_complete(car, event.time_s, ctx)
        elif event.event_type == SimEventType.DOOR_CLOSED:
            self._handle_door_closed(car, event.time_s, ctx)

    def run(self, requests: list[Request]) -> SimulationResult:
        """
        Execute a full deterministic discrete-event simulation for all requests.

        Input:
            requests (list[Request]): Chronological list of passenger Requests.
        Output:
            SimulationResult: Complete output rows, KPI summary, animation trace, and states.
        """
        ctx = self._prepare_context(requests)
        self._allocator.initialize(self._config)
        sim_clock_s: float = INITIAL_SIMULATION_TIME_S

        while ctx.event_queue:
            event: SimEvent = ctx.event_queue.pop()
            sim_clock_s = max(sim_clock_s, event.time_s)
            self._dispatch_event(event, ctx)

        elevator_metrics = tuple(
            ctx.cars[elev_cfg.id].to_metrics()
            for elev_cfg in self._config.building.elevators
        )
        summary = ctx.metrics.compute_summary(
            elevator_metrics=elevator_metrics,
            simulation_end_time_s=sim_clock_s,
        )
        return SimulationResult(
            output_rows=tuple(ctx.metrics.output_rows),
            summary=summary,
            trace_segments=tuple(ctx.trace_segments),
            state_history=tuple(ctx.state_history),
            output_csv_text=ctx.metrics.to_csv_string(),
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

    def _emit_moving_car_states(
        self,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Push fresh Section-8 integer last-passed-floor ElevatorState snapshots for
        any moving cars before querying the online allocator.

        Input:
            time_s (float): Current request arrival timestamp in seconds.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        for elev_cfg in self._config.building.elevators:
            moving_car = ctx.cars[elev_cfg.id]
            if moving_car.status == ElevatorStatus.MOVING:
                self._emit_state(moving_car, time_s, ctx.state_history)

    @staticmethod
    def _split_active_dwell_segment(
        trace_segments: list[AnimationSegment],
        elevator_id: str,
        time_s: float,
    ) -> Optional[float]:
        """
        Truncate the trailing active BOARDING_ALIGHTING segment at time_s so
        late-boarding load changes render immediately on the timeline.

        Input:
            trace_segments (list[AnimationSegment]): Mutable simulation trace list.
            elevator_id (str): Elevator ID whose dwell segment is checked.
            time_s (float): Late-boarding arrival timestamp.
        Output:
            Optional[float]: time_s if split occurred, otherwise None.
        """
        if not trace_segments:
            return None
        last_seg = trace_segments[LAST_INDEX]
        if (
            last_seg.elevator_id != elevator_id
            or last_seg.status != ElevatorStatus.BOARDING_ALIGHTING
            or not (last_seg.start_time_s <= time_s < last_seg.end_time_s)
        ):
            return None
        trace_segments[LAST_INDEX] = AnimationSegment(
            elevator_id=last_seg.elevator_id,
            start_time_s=last_seg.start_time_s,
            end_time_s=time_s,
            start_floor=last_seg.start_floor,
            end_floor=last_seg.end_floor,
            initial_speed_floors_per_s=ZERO_FLOAT,
            status=last_seg.status,
            persons=last_seg.persons,
            load_kg=last_seg.load_kg,
            onboard_destinations=last_seg.onboard_destinations,
        )
        return time_s

    def _board_during_open_dwell(
        self,
        car: ElevatorCar,
        record: PassengerRecord,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Admit a late-arriving passenger immediately while doors are open at src
        and extend the active dwell segment cleanly.

        Input:
            car (ElevatorCar): Elevator currently in BOARDING_ALIGHTING at record.request.src.
            record (PassengerRecord): Incoming passenger record.
            time_s (float): Request arrival timestamp in seconds.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        car.onboard.append(record)
        car.peak_persons = max(car.peak_persons, car.persons)
        ctx.metrics.record_pickup(record.request, car.elevator_id, time_s)
        extra_dwell = self._sample_boarding_duration(ctx.rng, car.config.boarding_time_s)
        prev_dwell_end = max(car.dwell_end_time_s, time_s)
        car.dwell_end_time_s = prev_dwell_end + extra_dwell
        car.dwell_version += VERSION_STEP

        split_t = self._split_active_dwell_segment(ctx.trace_segments, car.elevator_id, time_s)
        if split_t is not None:
            prev_dwell_end = split_t
        if car.dwell_end_time_s > prev_dwell_end + FLOAT_TOLERANCE:
            _append_car_segment(
                ctx.trace_segments, car, prev_dwell_end, car.dwell_end_time_s,
                float(car.current_floor), float(car.current_floor),
                ElevatorStatus.BOARDING_ALIGHTING,
            )
        ctx.event_queue.push(
            time_s=car.dwell_end_time_s,
            event_type=SimEventType.DWELL_COMPLETE,
            elevator_id=car.elevator_id,
            version=car.dwell_version,
        )
        car.rebuild_stop_queue(time_s, defer_current_floor=True)
        self._emit_state(car, time_s, ctx.state_history)

    def _try_divert_moving_car(
        self,
        car: ElevatorCar,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Safely divert a moving elevator mid-flight if LOOK inserted a closer
        reachable stop ahead of its current leg_target_floor.

        Input:
            car (ElevatorCar): Moving elevator car with rebuilt stop_queue.
            time_s (float): Current timestamp in seconds.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        if (
            not car.stop_queue
            or car.stop_queue[FIRST_QUEUE_INDEX] == car.leg_target_floor
        ):
            return
        new_target = car.stop_queue[FIRST_QUEUE_INDEX]
        sample = car.sample_at(time_s)
        if not KinematicsEngine.can_stop_at_floor(
            current_pos=sample.position_floor,
            target_floor=new_target,
            velocity=sample.velocity_floors_per_s,
            acceleration=car.config.acceleration_floors_per_s2,
        ):
            return
        if time_s > car.leg_start_time_s + FLOAT_TOLERANCE:
            car.total_floors_traveled_f += abs(
                sample.position_floor - car.leg_start_floor
            )
            _append_car_segment(
                ctx.trace_segments,
                car,
                start_time_s=car.leg_start_time_s,
                end_time_s=time_s,
                start_floor=car.leg_start_floor,
                end_floor=sample.position_floor,
                status=ElevatorStatus.MOVING,
                initial_speed=car.leg_initial_speed,
                final_speed=abs(sample.velocity_floors_per_s),
            )
        arrival_t = car.start_leg(
            time_s=time_s,
            target_floor=new_target,
            start_pos=sample.position_floor,
            initial_speed=abs(sample.velocity_floors_per_s),
        )
        ctx.event_queue.push(
            time_s=arrival_t,
            event_type=SimEventType.ELEVATOR_ARRIVAL,
            elevator_id=car.elevator_id,
            version=car.motion_version,
        )

    def _handle_request_arrival(
        self,
        record: PassengerRecord,
        ctx: _SimulationContext,
    ) -> None:
        """
        Sync moving cars, query the allocator for an incoming Request, enforce
        Rule #8, log ASSIGN, and dispatch or divert the assigned ElevatorCar.

        Input:
            record (PassengerRecord): Incoming passenger request record.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        request = record.request
        time_s = request.time_s
        self._emit_moving_car_states(time_s, ctx)

        response = self._allocator.allocate(request)
        validated_resp = self._validator.validate_response(
            response.to_dict(), request=request, config=self._config
        )
        ctx.metrics.record_assign(request, validated_resp.elevator_id)
        car = ctx.cars[validated_resp.elevator_id]

        if (
            car.status == ElevatorStatus.BOARDING_ALIGHTING
            and car.current_floor == request.src
            and car.can_board(SINGLE_PERSON_STEP, record.weight_kg)
        ):
            self._board_during_open_dwell(car, record, time_s, ctx)
            return

        car.add_waiting_passenger(record)
        defer_here = (
            car.status
            in (ElevatorStatus.BOARDING_ALIGHTING, ElevatorStatus.DOOR_CLOSING)
            and car.current_floor == request.src
        )
        car.rebuild_stop_queue(time_s, defer_current_floor=defer_here)
        if car.status == ElevatorStatus.IDLE:
            self._dispatch_idle_car(car, time_s, ctx)
        elif car.status == ElevatorStatus.MOVING:
            self._try_divert_moving_car(car, time_s, ctx)

        self._emit_state(car, time_s, ctx.state_history)

    def _dispatch_idle_car(
        self,
        car: ElevatorCar,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Transition an IDLE elevator either into DOOR_OPENING (if the next stop
        is its current floor) or into MOVING toward stop_queue[0].

        Input:
            car (ElevatorCar): Idle elevator with a non-empty stop_queue.
            time_s (float): Dispatch timestamp in simulation seconds.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        if not car.stop_queue:
            car.status = ElevatorStatus.IDLE
            return
        next_floor = car.stop_queue[FIRST_QUEUE_INDEX]
        if next_floor == car.current_floor:
            car.stop_queue.pop(FIRST_QUEUE_INDEX)
            self._begin_door_opening(car, time_s, ctx)
            return
        arrival_t = car.start_leg(time_s=time_s, target_floor=next_floor)
        ctx.event_queue.push(
            time_s=arrival_t,
            event_type=SimEventType.ELEVATOR_ARRIVAL,
            elevator_id=car.elevator_id,
            version=car.motion_version,
        )

    def _begin_door_opening(
        self,
        car: ElevatorCar,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Start opening elevator doors at car.current_floor and schedule DOOR_OPENED.

        Input:
            car (ElevatorCar): Stationary car initiating door opening.
            time_s (float): Door-open start timestamp.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        car.status = ElevatorStatus.DOOR_OPENING
        door_open_done_t = time_s + car.config.door_open_s
        _append_car_segment(
            ctx.trace_segments,
            car,
            start_time_s=time_s,
            end_time_s=door_open_done_t,
            start_floor=float(car.current_floor),
            end_floor=float(car.current_floor),
            status=ElevatorStatus.DOOR_OPENING,
        )
        ctx.event_queue.push(
            time_s=door_open_done_t,
            event_type=SimEventType.DOOR_OPENED,
            elevator_id=car.elevator_id,
        )

    def _handle_elevator_arrival(
        self,
        car: ElevatorCar,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Finalize motion leg arrival at target_floor and initiate door opening.

        Input:
            car (ElevatorCar): Arriving elevator car.
            time_s (float): Exact arrival timestamp.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        ctx.trace_segments.append(car.finish_leg_arrival())
        self._begin_door_opening(car, time_s, ctx)
        self._emit_state(car, time_s, ctx.state_history)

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
            attempt += UNIT_STEP
            candidate = f"{root_request_id}{RETRY_REQUEST_ID_SUFFIX}{attempt}"
        used_request_ids.add(candidate)
        return candidate

    def _enqueue_overflow_retries(
        self,
        car: ElevatorCar,
        overflow_passengers: list[PassengerRecord],
        floor: int,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Emit deterministic Section-9 retry requests for passengers unable to board.

        Input:
            car (ElevatorCar): Car that could not admit the overflow passengers.
            overflow_passengers (list[PassengerRecord]): Unboarded waiting passengers.
            floor (int): Current stop floor.
            time_s (float): Door-open completion timestamp.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None: Raises RuntimeError if retry safety guard is exceeded.
        """
        # An empty car rejecting a passenger indicates impossible weight capacity;
        # enforce the strict base MAX_OVERFLOW_RETRIES cap immediately.
        retry_cap = (
            MAX_OVERFLOW_RETRIES
            if car.persons == ZERO_INT
            else ctx.max_full_car_retries
        )
        for overflow in overflow_passengers:
            next_attempt = overflow.retry_count + INITIAL_RETRY_ATTEMPT
            if next_attempt > retry_cap:
                raise RuntimeError(
                    f"Max overflow retries ({retry_cap}) exceeded for "
                    f"request '{overflow.root_request_id}' at floor {floor}."
                )
            retry_id = self._build_retry_request_id(
                overflow.root_request_id, next_attempt, ctx.used_request_ids
            )
            retry_req = Request(
                request_id=retry_id,
                time_s=time_s,
                src=overflow.request.src,
                dst=overflow.request.dst,
            )
            ctx.metrics.record_overflow_retry(overflow.root_request_id, retry_id)
            ctx.event_queue.push(
                time_s=time_s,
                event_type=SimEventType.REQUEST_ARRIVAL,
                payload=PassengerRecord(
                    request=retry_req,
                    root_request_id=overflow.root_request_id,
                    retry_count=next_attempt,
                    weight_kg=overflow.weight_kg,
                ),
            )

    def _handle_door_opened(
        self,
        car: ElevatorCar,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Execute alighting-before-boarding at door-open completion time_s, logging
        all DROPOFF and PICKUP events at exact timestamp time_s (Section 12) and
        emitting Section-9 full-car retry requests for unboarded passengers.

        Input:
            car (ElevatorCar): Elevator whose doors just finished opening.
            time_s (float): Exact door-open completion timestamp.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        car.status = ElevatorStatus.BOARDING_ALIGHTING
        car.total_stops += UNIT_STEP
        floor = car.current_floor
        dwell_duration_s: float = ZERO_FLOAT

        alighting = [p for p in car.onboard if p.request.dst == floor]
        car.onboard = [p for p in car.onboard if p.request.dst != floor]
        for passenger in alighting:
            car.served_passengers += SINGLE_PERSON_STEP
            ctx.metrics.record_dropoff(passenger.request, car.elevator_id, time_s)
            dwell_duration_s += self._sample_boarding_duration(ctx.rng, car.config.boarding_time_s)

        overflow_passengers: list[PassengerRecord] = []
        for passenger in car.waiting_by_floor.pop(floor, []):
            if car.can_board(SINGLE_PERSON_STEP, passenger.weight_kg):
                car.onboard.append(passenger)
                car.peak_persons = max(car.peak_persons, car.persons)
                ctx.metrics.record_pickup(passenger.request, car.elevator_id, time_s)
                dwell_duration_s += self._sample_boarding_duration(ctx.rng, car.config.boarding_time_s)
            else:
                overflow_passengers.append(passenger)

        self._enqueue_overflow_retries(car, overflow_passengers, floor, time_s, ctx)
        car.dwell_end_time_s = time_s + dwell_duration_s
        car.dwell_version += VERSION_STEP
        _append_car_segment(
            ctx.trace_segments, car, time_s, car.dwell_end_time_s,
            float(floor), float(floor), ElevatorStatus.BOARDING_ALIGHTING,
        )
        ctx.event_queue.push(
            time_s=car.dwell_end_time_s,
            event_type=SimEventType.DWELL_COMPLETE,
            elevator_id=car.elevator_id,
            version=car.dwell_version,
        )
        car.rebuild_stop_queue(time_s, defer_current_floor=True)
        self._emit_state(car, time_s, ctx.state_history)

    def _handle_dwell_complete(
        self,
        car: ElevatorCar,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Finish boarding/alighting dwell and begin closing doors (door_close_s).

        Input:
            car (ElevatorCar): Elevator finishing dwell period.
            time_s (float): Dwell completion timestamp.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        car.status = ElevatorStatus.DOOR_CLOSING
        close_done_t = time_s + car.config.door_close_s
        _append_car_segment(
            ctx.trace_segments,
            car,
            start_time_s=time_s,
            end_time_s=close_done_t,
            start_floor=float(car.current_floor),
            end_floor=float(car.current_floor),
            status=ElevatorStatus.DOOR_CLOSING,
        )
        ctx.event_queue.push(
            time_s=close_done_t,
            event_type=SimEventType.DOOR_CLOSED,
            elevator_id=car.elevator_id,
        )

    def _handle_door_closed(
        self,
        car: ElevatorCar,
        time_s: float,
        ctx: _SimulationContext,
    ) -> None:
        """
        Complete door closing and either depart for the next stop or enter IDLE.

        Input:
            car (ElevatorCar): Elevator whose doors just finished closing.
            time_s (float): Door-close completion timestamp.
            ctx (_SimulationContext): Active per-run simulation context.
        Output:
            None.
        """
        defer_here = bool(car.onboard) and not car.can_board()
        car.status = ElevatorStatus.IDLE
        car.rebuild_stop_queue(time_s, defer_current_floor=defer_here)
        if car.stop_queue:
            self._dispatch_idle_car(car, time_s, ctx)
        self._emit_state(car, time_s, ctx.state_history)
