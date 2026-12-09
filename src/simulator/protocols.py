"""Allocator protocol (Dependency Inversion) and minimal round-robin fallback."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from src.constants import ALGO_SIMPLE_ROUND_ROBIN, UNIT_STEP, ZERO_INT
from src.models import ElevatorState, Request, Response, SimulationConfig


@runtime_checkable
class ElevatorAllocatorProtocol(Protocol):
    """
    Structural interface required by SimulationEngine for any allocation strategy
    (local Python algorithms or remote ESP32 adapter).

    Input:
        None (Protocol specification).
    Output:
        ElevatorAllocatorProtocol: Structural type contract.
    """

    @property
    def name(self) -> str:
        """
        Return the human-readable identifier of the allocation algorithm.

        Input:
            None.
        Output:
            str: Algorithm name.
        """
        ...

    def initialize(self, config: SimulationConfig) -> None:
        """
        Initialize allocator state once with the building SimulationConfig at t=0.

        Input:
            config (SimulationConfig): Validated simulation configuration.
        Output:
            None.
        """
        ...

    def allocate(self, request: Request) -> Response:
        """
        Choose an eligible elevator serving both request.src and request.dst.

        Input:
            request (Request): Incoming passenger Destination Dispatch request.
        Output:
            Response: Irrevocable assignment of an eligible elevator_id.
        """
        ...

    def update_state(self, state: ElevatorState) -> None:
        """
        Receive a live integer-floor ElevatorState snapshot from the simulator.

        Input:
            state (ElevatorState): Latest dynamic elevator telemetry.
        Output:
            None.
        """
        ...

    def close(self) -> None:
        """
        Release any external resources held by the allocator (no-op for local strategies).

        Input:
            None.
        Output:
            None.
        """
        ...


class SimpleRoundRobinAllocator:
    """
    Minimal contract-compliant round-robin allocator used for standalone
    simulator testing and Issue #5 CLI verification prior to full algorithms.

    Input:
        None.
    Output:
        SimpleRoundRobinAllocator: Stateless eligible round-robin allocator.
    """

    def __init__(self) -> None:
        """
        Initialize an unconfigured SimpleRoundRobinAllocator.

        Input:
            None.
        Output:
            None.
        """
        self._config: SimulationConfig | None = None
        self._cursor: int = ZERO_INT

    @property
    def name(self) -> str:
        """
        Return the identifier of this fallback allocator.

        Input:
            None.
        Output:
            str: Constant algorithm name ALGO_SIMPLE_ROUND_ROBIN.
        """
        return ALGO_SIMPLE_ROUND_ROBIN

    def initialize(self, config: SimulationConfig) -> None:
        """
        Store the validated SimulationConfig and reset the round-robin cursor.

        Input:
            config (SimulationConfig): Active building configuration.
        Output:
            None.
        """
        self._config = config
        self._cursor = ZERO_INT

    def allocate(self, request: Request) -> Response:
        """
        Assign the next eligible elevator in round-robin order respecting Rule #8.

        Input:
            request (Request): Incoming passenger request.
        Output:
            Response: Contract-valid Response assigning an eligible elevator.
        """
        if self._config is None:
            raise RuntimeError("Allocator must be initialized before allocate().")
        eligible = self._config.building.eligible_elevators(
            request.src, request.dst
        )
        if not eligible:
            raise ValueError(
                f"No eligible elevator serves trip ({request.src} -> {request.dst})."
            )
        chosen = eligible[self._cursor % len(eligible)]
        self._cursor += UNIT_STEP
        return Response(request_id=request.request_id, elevator_id=chosen.id)

    def update_state(self, state: ElevatorState) -> None:
        """
        Accept ElevatorState snapshots (no-op for stateless round-robin).

        Input:
            state (ElevatorState): Latest elevator telemetry snapshot.
        Output:
            None.
        """
        _ = state

    def close(self) -> None:
        """
        Release resources (no-op for stateless round-robin).

        Input:
            None.
        Output:
            None.
        """
        return None
