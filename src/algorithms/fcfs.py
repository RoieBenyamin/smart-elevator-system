"""Baseline 1: First-Come, First-Served (FCFS) elevator allocation algorithm."""

from __future__ import annotations

from typing import Final

from src.algorithms.base import AllocationAlgorithm, ShadowElevator
from src.constants import ALGO_FCFS, INFINITE_COST, ZERO_FLOAT
from src.models import Request, Response
from src.physics import KinematicsEngine

FIRST_CANDIDATE_INDEX: Final[int] = 0
LAST_STOP_INDEX: Final[int] = -1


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

        # Traverse existing queued stops in FIFO order
        for stop in shadow.stop_queue:
            if stop != current_floor:
                current_t += KinematicsEngine.travel_time(
                    distance_floors=float(abs(stop - current_floor)),
                    max_speed=cfg.max_speed_floors_per_s,
                    acceleration=cfg.acceleration_floors_per_s2,
                )
                current_floor = stop
            current_t += stop_service_s

        # Append pickup at request.src then dropoff at request.dst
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
        candidates = with_capacity if with_capacity else eligible

        best_shadow: ShadowElevator = candidates[FIRST_CANDIDATE_INDEX]
        best_score: float = INFINITE_COST

        for shadow in sorted(candidates, key=lambda item: item.elevator_id):
            eta = self._estimate_fifo_completion_time(shadow, request)
            if eta < best_score:
                best_score = eta
                best_shadow = shadow

        # Update internal FIFO shadow model immediately (online irrevocability)
        if (
            not best_shadow.stop_queue
            or best_shadow.stop_queue[LAST_STOP_INDEX] != request.src
        ):
            best_shadow.stop_queue.append(request.src)
        if best_shadow.stop_queue[LAST_STOP_INDEX] != request.dst:
            best_shadow.stop_queue.append(request.dst)
        best_shadow.available_time_s = max(
            ZERO_FLOAT,
            best_score
            + best_shadow.config.boarding_time_s.mean
            + best_shadow.config.door_close_s,
        )
        best_shadow.register_assignment(request)

        return Response(
            request_id=request.request_id,
            elevator_id=best_shadow.elevator_id,
        )
