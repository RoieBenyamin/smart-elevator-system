"""Deterministic priority-queue scheduler for discrete-event simulation."""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Optional

from src.constants import FIRST_INDEX, UNIT_STEP, ZERO_INT


class SimEventType(IntEnum):
    """
    Discrete simulation event types ordered by deterministic tie-break priority
    when multiple events occur at identical timestamps.

    Input:
        value (int): Tie-breaking execution priority (lower runs first).
    Output:
        SimEventType: Priority-ordered enum member.
    """

    ELEVATOR_ARRIVAL = 1
    DOOR_OPENED = 2
    DWELL_COMPLETE = 3
    DOOR_CLOSED = 4
    REQUEST_ARRIVAL = 5


@dataclass(order=True)
class SimEvent:
    """
    Single scheduled discrete-event entry ordered by (time_s, priority, seq_id).

    Input:
        time_s (float): Scheduled execution timestamp in simulation seconds.
        priority (int): Event type priority from SimEventType.
        seq_id (int): Monotonically increasing tie-breaking sequence number.
        event_type (SimEventType): Semantic type of the event.
        elevator_id (Optional[str]): Target elevator identifier if applicable.
        version (int): Cancellation token matched against car state version.
        payload (Any): Optional event payload (e.g., Request object).
    Output:
        SimEvent: Comparable event object suitable for heapq scheduling.
    """

    time_s: float
    priority: int
    seq_id: int
    event_type: SimEventType = field(compare=False)
    elevator_id: Optional[str] = field(default=None, compare=False)
    version: int = field(default=ZERO_INT, compare=False)
    payload: Any = field(default=None, compare=False)


class EventQueue:
    """
    Min-heap discrete event queue guaranteeing deterministic chronological
    processing with monotonic sequence tie-breaking.

    Input:
        None.
    Output:
        EventQueue: Empty priority queue ready for scheduling simulation events.
    """

    def __init__(self) -> None:
        """
        Initialize an empty min-heap and sequence counter.

        Input:
            None.
        Output:
            None.
        """
        self._heap: list[SimEvent] = []
        self._next_seq: int = ZERO_INT

    def push(
        self,
        time_s: float,
        event_type: SimEventType,
        elevator_id: Optional[str] = None,
        version: int = ZERO_INT,
        payload: Any = None,
    ) -> SimEvent:
        """
        Schedule a new SimEvent at time_s and return the created event record.

        Input:
            time_s (float): Execution timestamp in simulation seconds.
            event_type (SimEventType): Type of simulation event.
            elevator_id (Optional[str]): Associated elevator ID, if any.
            version (int): Optional state version token for O(1) stale cancellation.
            payload (Any): Optional payload attached to the event.
        Output:
            SimEvent: The enqueued SimEvent instance.
        """
        event = SimEvent(
            time_s=time_s,
            priority=int(event_type),
            seq_id=self._next_seq,
            event_type=event_type,
            elevator_id=elevator_id,
            version=version,
            payload=payload,
        )
        self._next_seq += UNIT_STEP
        heapq.heappush(self._heap, event)
        return event

    def pop(self) -> SimEvent:
        """
        Remove and return the earliest chronological SimEvent.

        Input:
            None.
        Output:
            SimEvent: Next event to process.
        """
        return heapq.heappop(self._heap)

    def peek(self) -> Optional[SimEvent]:
        """
        Inspect the earliest chronological SimEvent without removing it.

        Input:
            None.
        Output:
            Optional[SimEvent]: Earliest queued event, or None if queue is empty.
        """
        return self._heap[FIRST_INDEX] if self._heap else None

    def __bool__(self) -> bool:
        """
        Return True while at least one event remains in the queue.

        Input:
            None.
        Output:
            bool: Non-empty indicator.
        """
        return bool(self._heap)

    def __len__(self) -> int:
        """
        Return the number of currently queued events.

        Input:
            None.
        Output:
            int: Pending event count.
        """
        return len(self._heap)
