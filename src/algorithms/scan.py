"""Baseline 2: Directional Sweep (SCAN / Elevator Algorithm) allocation strategy."""

from __future__ import annotations

from typing import Final

from src.algorithms.base import AllocationAlgorithm, ShadowElevator
from src.constants import (
    ALGO_SCAN,
    DIRECTION_DOWN,
    DIRECTION_IDLE,
    DIRECTION_UP,
    INFINITE_COST,
)
from src.models import Request, Response
from src.physics import KinematicsEngine

FIRST_CANDIDATE_INDEX: Final[int] = 0
OPPOSITE_DIRECTION_PENALTY_STOPS: Final[int] = 1


class SCANAlgorithm(AllocationAlgorithm):
    """
    Baseline 2 (One-Way Sweep / SCAN) hall-call-style allocation strategy.
    Evaluates each eligible elevator's directional sweep distance and intermediate
    stops required to reach request.src (ignoring destination grouping), assigning
    the car minimizing estimated pickup ETA while respecting floor subsets and capacity.

    Input:
        None.
    Output:
        SCANAlgorithm: Strategy Pattern instance implementing SCAN allocation.
    """

    @property
    def name(self) -> str:
        """
        Return the canonical identifier for SCANAlgorithm.

        Input:
            None.
        Output:
            str: Constant ALGO_SCAN ('scan').
        """
        return ALGO_SCAN

    @staticmethod
    def _estimate_scan_pickup_eta(
        shadow: ShadowElevator,
        request: Request,
    ) -> float:
        """
        Estimate arrival time at request.src following a monotonic SCAN sweep
        along shadow's current direction before reversing.

        Input:
            shadow (ShadowElevator): Candidate eligible shadow elevator.
            request (Request): Incoming passenger request.
        Output:
            float: Estimated pickup ETA at request.src in seconds from request.time_s.
        """
        cfg = shadow.config
        pos = shadow.current_floor
        src = request.src
        req_dir = request.direction()
        per_stop_overhead = (
            cfg.door_open_s + cfg.boarding_time_s.mean + cfg.door_close_s
        )

        # Idle car travels directly to src
        if shadow.direction == DIRECTION_IDLE or not shadow.stop_queue:
            travel = KinematicsEngine.travel_time(
                distance_floors=float(abs(src - pos)),
                max_speed=cfg.max_speed_floors_per_s,
                acceleration=cfg.acceleration_floors_per_s2,
            )
            return travel + cfg.door_open_s

        if shadow.direction == DIRECTION_UP:
            top_stop = max(shadow.stop_queue + [pos])
            if src >= pos and req_dir == DIRECTION_UP:
                # Same direction and ahead on current upward sweep
                intermediate_stops = len(
                    [fl for fl in shadow.stop_queue if pos < fl < src]
                )
                sweep_distance = float(src - pos)
            else:
                # Finish upward sweep to top_stop, then reverse down to src
                intermediate_stops = (
                    len([fl for fl in shadow.stop_queue if fl > pos])
                    + len(
                        [fl for fl in shadow.stop_queue if src < fl < top_stop]
                    )
                    + OPPOSITE_DIRECTION_PENALTY_STOPS
                )
                sweep_distance = float((top_stop - pos) + abs(top_stop - src))
        else:
            bottom_stop = min(shadow.stop_queue + [pos])
            if src <= pos and req_dir == DIRECTION_DOWN:
                # Same direction and ahead on current downward sweep
                intermediate_stops = len(
                    [fl for fl in shadow.stop_queue if src < fl < pos]
                )
                sweep_distance = float(pos - src)
            else:
                # Finish downward sweep to bottom_stop, then reverse up to src
                intermediate_stops = (
                    len([fl for fl in shadow.stop_queue if fl < pos])
                    + len(
                        [fl for fl in shadow.stop_queue if bottom_stop < fl < src]
                    )
                    + OPPOSITE_DIRECTION_PENALTY_STOPS
                )
                sweep_distance = float(
                    (pos - bottom_stop) + abs(src - bottom_stop)
                )

        travel = KinematicsEngine.travel_time(
            distance_floors=sweep_distance,
            max_speed=cfg.max_speed_floors_per_s,
            acceleration=cfg.acceleration_floors_per_s2,
        )
        return travel + (intermediate_stops * per_stop_overhead) + cfg.door_open_s

    @staticmethod
    def _insert_scan_stops(
        shadow: ShadowElevator,
        src: int,
        dst: int,
    ) -> None:
        """
        Insert src and dst into shadow's directional SCAN stop sequence.

        Input:
            shadow (ShadowElevator): Chosen shadow elevator to update.
            src (int): Passenger origin floor.
            dst (int): Passenger destination floor.
        Output:
            None: Updates shadow.stop_queue and shadow.direction in place.
        """
        stops = set(shadow.stop_queue)
        stops.add(src)
        stops.add(dst)
        pos = shadow.current_floor

        if shadow.direction == DIRECTION_IDLE:
            if src > pos:
                shadow.direction = DIRECTION_UP
            elif src < pos:
                shadow.direction = DIRECTION_DOWN
            else:
                shadow.direction = DIRECTION_UP if dst > pos else DIRECTION_DOWN

        if shadow.direction == DIRECTION_UP:
            ahead = sorted(fl for fl in stops if fl >= pos)
            behind = sorted((fl for fl in stops if fl < pos), reverse=True)
            shadow.stop_queue = ahead + behind
        else:
            ahead = sorted((fl for fl in stops if fl <= pos), reverse=True)
            behind = sorted(fl for fl in stops if fl > pos)
            shadow.stop_queue = ahead + behind

    def allocate(self, request: Request) -> Response:
        """
        Assign request to the eligible elevator minimizing directional SCAN
        pickup ETA at request.src, respecting floor subsets and capacity headroom.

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
        best_eta: float = INFINITE_COST

        for shadow in sorted(candidates, key=lambda item: item.elevator_id):
            eta = self._estimate_scan_pickup_eta(shadow, request)
            if eta < best_eta:
                best_eta = eta
                best_shadow = shadow

        self._insert_scan_stops(best_shadow, request.src, request.dst)
        best_shadow.register_assignment(request)

        return Response(
            request_id=request.request_id,
            elevator_id=best_shadow.elevator_id,
        )
