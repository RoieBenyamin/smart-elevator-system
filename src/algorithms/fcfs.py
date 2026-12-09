"""Baseline 1: First-Come, First-Served (FCFS) elevator allocation algorithm."""

from __future__ import annotations

from src.algorithms.base import AllocationAlgorithm, ShadowElevator
from src.constants import (
    ALGO_FCFS,
    FIRST_INDEX,
    FLOAT_TOLERANCE,
    INFINITE_COST,
    LAST_INDEX,
)
from src.models import Request, Response
from src.physics import KinematicsEngine


class FCFSAlgorithm(AllocationAlgorithm):
    """
    Baseline 1 (First-Come, First-Served) allocation strategy.
    Appends each arriving request's [src, dst] to the tail of every eligible
    elevator's FIFO stop sequence and assigns the car with the earliest
    estimated completion time (preferring cars with available capacity).

    Input:
        None.
    Output:
        FCFSAlgorithm: Strategy Pattern instance implementing FCFS allocation.
    """

    @property
    def name(self) -> str:
        """
        Return the canonical identifier for FCFSAlgorithm.

        Input:
            None.
        Output:
            str: Constant ALGO_FCFS ('fcfs').
        """
        return ALGO_FCFS

    @staticmethod
    def _estimate_fifo_completion_time(
        shadow: ShadowElevator,
        request: Request,
    ) -> float:
        """
        Simulate serving shadow's current stop queue in strict FIFO order
        followed by [request.src, request.dst] and return estimated dropoff time.

        Input:
            shadow (ShadowElevator): Candidate eligible shadow elevator.
            request (Request): Incoming passenger request.
        Output:
            float: Estimated completion timestamp at request.dst in seconds.
        """
        cfg = shadow.config
        current_t = max(request.time_s, shadow.last_update_time_s)
        current_floor = shadow.current_floor
        stop_service_s = (
            cfg.door_open_s + cfg.boarding_time_s.mean + cfg.door_close_s
        )

        for stop in shadow.stop_queue:
            if stop != current_floor:
                current_t += KinematicsEngine.travel_time(
                    distance_floors=float(abs(stop - current_floor)),
                    max_speed=cfg.max_speed_floors_per_s,
                    acceleration=cfg.acceleration_floors_per_s2,
                )
                current_floor = stop
            current_t += stop_service_s

        if request.src != current_floor:
            current_t += KinematicsEngine.travel_time(
                distance_floors=float(abs(request.src - current_floor)),
                max_speed=cfg.max_speed_floors_per_s,
                acceleration=cfg.acceleration_floors_per_s2,
            )
            current_floor = request.src
        current_t += stop_service_s

        current_t += KinematicsEngine.travel_time(
            distance_floors=float(abs(request.dst - current_floor)),
            max_speed=cfg.max_speed_floors_per_s,
            acceleration=cfg.acceleration_floors_per_s2,
        )
        current_t += cfg.door_open_s
        return current_t

    def allocate(self, request: Request) -> Response:
        """
        Assign request to the eligible elevator finishing the FIFO tail earliest,
        respecting floor subsets (Rule #8) and preferring cars with capacity headroom.

        Input:
            request (Request): Incoming passenger request.
        Output:
            Response: Contract-valid assignment Response.
        """
        eligible = self._eligible_shadows(request)
        with_capacity = [
            shadow for shadow in eligible if shadow.has_capacity_for_additional()
        ]
        candidates = sorted(
            with_capacity if with_capacity else eligible,
            key=lambda item: item.elevator_id,
        )

        best_shadow: ShadowElevator = candidates[FIRST_INDEX]
        best_score: float = INFINITE_COST

        for shadow in candidates:
            eta = self._estimate_fifo_completion_time(shadow, request)
            if eta < best_score - FLOAT_TOLERANCE:
                best_score = eta
                best_shadow = shadow

        if (
            not best_shadow.stop_queue
            or best_shadow.stop_queue[LAST_INDEX] != request.src
        ):
            best_shadow.stop_queue.append(request.src)
        if best_shadow.stop_queue[LAST_INDEX] != request.dst:
            best_shadow.stop_queue.append(request.dst)
        best_shadow.register_assignment(request)

        return Response(
            request_id=request.request_id,
            elevator_id=best_shadow.elevator_id,
        )
