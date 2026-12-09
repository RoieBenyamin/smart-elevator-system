"""Metrics collection, KPI aggregation, and CONTRACT.md output.csv export."""

from __future__ import annotations

import csv
import io
import math
import statistics
from pathlib import Path
from typing import Optional

from src.constants import (
    CSV_DELIMITER,
    CSV_ENCODING,
    CSV_LINE_TERMINATOR,
    CSV_NEWLINE,
    LAST_INDEX,
    OUTPUT_CSV_HEADERS,
    P95_PERCENTILE_FRACTION,
    UNIT_STEP,
    ZERO_FLOAT,
    ZERO_INT,
)
from src.models import (
    ElevatorMetrics,
    EventType,
    OutputRow,
    Request,
    RequestMetrics,
    SimulationConfig,
    SimulationSummary,
)
from src.validation import ContractValidator


def _distribution_stats(values: list[float]) -> tuple[float, float, float, float]:
    """
    Compute (mean, median, p95, max) for a non-empty list of durations in seconds.

    Input:
        values (list[float]): Non-empty list of passenger timing durations in seconds.
    Output:
        tuple[float, float, float, float]: (mean, median, p95, max) tuple.
    """
    ordered = sorted(values)
    count = len(ordered)
    p95_idx = min(
        count - UNIT_STEP,
        max(ZERO_INT, math.ceil(P95_PERCENTILE_FRACTION * count) - UNIT_STEP),
    )
    return (
        sum(ordered) / count,
        statistics.median(ordered),
        ordered[p95_idx],
        ordered[LAST_INDEX],
    )


class MetricsCollector:
    """
    Collects exact CONTRACT.md Section-12 output.csv rows (ASSIGN, PICKUP, DROPOFF),
    tracks Section-9 full-car retry chains, computes KPIs, and exports output.csv.

    Input:
        algorithm_name (str): Identifier of the evaluated allocation algorithm.
    Output:
        MetricsCollector: Empty collector ready to record simulation events.
    """

    def __init__(self, algorithm_name: str) -> None:
        """
        Initialize internal event logs and passenger-level timing trackers.

        Input:
            algorithm_name (str): Name of the allocation algorithm being simulated.
        Output:
            None.
        """
        self._algorithm_name: str = algorithm_name
        self._output_rows: list[OutputRow] = []
        self._root_assign_times: dict[str, float] = {}
        self._root_pickup_times: dict[str, float] = {}
        self._root_dropoff_times: dict[str, float] = {}
        self._root_elevator: dict[str, str] = {}
        self._retry_to_root: dict[str, str] = {}
        self._overflow_requeues: int = ZERO_INT
        self._initial_request_count: int = ZERO_INT
        self._last_event_time_s: float = ZERO_FLOAT

    @property
    def output_rows(self) -> list[OutputRow]:
        """
        Return all recorded OutputRow entries in chronological emission order.

        Input:
            None.
        Output:
            list[OutputRow]: Copy of the recorded output rows.
        """
        return list(self._output_rows)

    def register_initial_request(self, request: Request) -> None:
        """
        Record an original (non-retry) passenger request for end-to-end KPI tracking.

        Input:
            request (Request): Initial Request loaded from input.
        Output:
            None.
        """
        self._initial_request_count += UNIT_STEP
        self._root_assign_times[request.request_id] = request.time_s
        self._retry_to_root[request.request_id] = request.request_id

    def record_overflow_retry(
        self,
        root_request_id: str,
        retry_request_id: str,
    ) -> None:
        """
        Link a Section-9 full-elevator retry request back to its original passenger.

        Input:
            root_request_id (str): Original request_id before any retries.
            retry_request_id (str): Newly emitted deterministic retry request_id.
        Output:
            None.
        """
        self._overflow_requeues += UNIT_STEP
        self._retry_to_root[retry_request_id] = root_request_id

    def record_assign(self, request: Request, elevator_id: str) -> None:
        """
        Record an ASSIGN row at request.time_s and floor=request.src.

        Input:
            request (Request): Assigned passenger request.
            elevator_id (str): Identifier of the chosen elevator.
        Output:
            None.
        """
        self._last_event_time_s = max(self._last_event_time_s, request.time_s)
        self._output_rows.append(
            OutputRow(
                request_id=request.request_id,
                time_s=request.time_s,
                src=request.src,
                dst=request.dst,
                elevator_id=elevator_id,
                event=EventType.ASSIGN,
                floor=request.src,
            )
        )

    def record_pickup(
        self,
        request: Request,
        elevator_id: str,
        door_open_time_s: float,
    ) -> None:
        """
        Record a PICKUP row at the exact door-open completion timestamp (Section 12).

        Input:
            request (Request): Boarding passenger request.
            elevator_id (str): Serving elevator ID.
            door_open_time_s (float): Exact timestamp when doors finished opening at src.
        Output:
            None.
        """
        root_id = self._retry_to_root.get(request.request_id, request.request_id)
        self._root_pickup_times[root_id] = door_open_time_s
        self._root_elevator[root_id] = elevator_id
        self._last_event_time_s = max(self._last_event_time_s, door_open_time_s)
        self._output_rows.append(
            OutputRow(
                request_id=request.request_id,
                time_s=door_open_time_s,
                src=request.src,
                dst=request.dst,
                elevator_id=elevator_id,
                event=EventType.PICKUP,
                floor=request.src,
            )
        )

    def record_dropoff(
        self,
        request: Request,
        elevator_id: str,
        door_open_time_s: float,
    ) -> None:
        """
        Record a DROPOFF row at the exact door-open completion timestamp (Section 12).

        Input:
            request (Request): Alighting passenger request.
            elevator_id (str): Serving elevator ID.
            door_open_time_s (float): Exact timestamp when doors finished opening at dst.
        Output:
            None.
        """
        root_id = self._retry_to_root.get(request.request_id, request.request_id)
        self._root_dropoff_times[root_id] = door_open_time_s
        self._last_event_time_s = max(self._last_event_time_s, door_open_time_s)
        self._output_rows.append(
            OutputRow(
                request_id=request.request_id,
                time_s=door_open_time_s,
                src=request.src,
                dst=request.dst,
                elevator_id=elevator_id,
                event=EventType.DROPOFF,
                floor=request.dst,
            )
        )

    def request_metrics(self) -> list[RequestMetrics]:
        """
        Build passenger-level timing records for every delivered passenger,
        attributing Section-9 retries back to the passenger's original ASSIGN time.

        Input:
            None.
        Output:
            list[RequestMetrics]: One record per delivered passenger.
        """
        metrics: list[RequestMetrics] = []
        for root_id, assign_t in self._root_assign_times.items():
            if (
                root_id in self._root_dropoff_times
                and root_id in self._root_pickup_times
            ):
                metrics.append(
                    RequestMetrics(
                        request_id=root_id,
                        elevator_id=self._root_elevator[root_id],
                        assign_time_s=assign_t,
                        pickup_time_s=self._root_pickup_times[root_id],
                        dropoff_time_s=self._root_dropoff_times[root_id],
                    )
                )
        return metrics

    def compute_summary(
        self,
        elevator_metrics: tuple[ElevatorMetrics, ...],
        simulation_end_time_s: Optional[float] = None,
    ) -> SimulationSummary:
        """
        Aggregate passenger-level mean, median (P50), P95, and max KPIs across
        waiting, ride, and total journey times (total = waiting + ride).

        Input:
            elevator_metrics (tuple[ElevatorMetrics, ...]): Per-elevator summaries.
            simulation_end_time_s (Optional[float]): Optional explicit end timestamp.
        Output:
            SimulationSummary: Immutable aggregated simulation summary.
        """
        end_t = (
            simulation_end_time_s
            if simulation_end_time_s is not None
            else self._last_event_time_s
        )
        completed = self.request_metrics()
        if not completed:
            return SimulationSummary(
                algorithm_name=self._algorithm_name,
                total_requests=self._initial_request_count,
                completed_requests=ZERO_INT,
                overflow_requeues=self._overflow_requeues,
                avg_waiting_time_s=ZERO_FLOAT,
                avg_ride_time_s=ZERO_FLOAT,
                avg_total_time_s=ZERO_FLOAT,
                p95_total_time_s=ZERO_FLOAT,
                max_total_time_s=ZERO_FLOAT,
                simulation_end_time_s=end_t,
                elevator_metrics=elevator_metrics,
            )

        avg_w, med_w, p95_w, max_w = _distribution_stats([m.waiting_time_s for m in completed])
        avg_r, med_r, p95_r, max_r = _distribution_stats([m.ride_time_s for m in completed])
        avg_t, med_t, p95_t, max_t = _distribution_stats([m.total_journey_time_s for m in completed])
        return SimulationSummary(
            algorithm_name=self._algorithm_name,
            total_requests=self._initial_request_count,
            completed_requests=len(completed),
            overflow_requeues=self._overflow_requeues,
            avg_waiting_time_s=avg_w, avg_ride_time_s=avg_r, avg_total_time_s=avg_t,
            median_waiting_time_s=med_w, median_ride_time_s=med_r, median_total_time_s=med_t,
            p95_waiting_time_s=p95_w, p95_ride_time_s=p95_r, p95_total_time_s=p95_t,
            max_waiting_time_s=max_w, max_ride_time_s=max_r, max_total_time_s=max_t,
            simulation_end_time_s=end_t, elevator_metrics=elevator_metrics,
        )

    def export_output_csv(
        self,
        path: Path,
        config: Optional[SimulationConfig] = None,
        validate: bool = True,
        validator: Optional[ContractValidator] = None,
    ) -> None:
        """
        Write output.csv in exact CONTRACT.md Section-12 format and optionally
        re-validate the written file through ContractValidator.

        Input:
            path (Path): Target file path for output.csv.
            config (Optional[SimulationConfig]): Optional building config for Rule #8 check.
            validate (bool): If True, validates written CSV via ContractValidator.
            validator (Optional[ContractValidator]): Optional reusable validator instance.
        Output:
            None: Writes output.csv to disk.
        """
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding=CSV_ENCODING, newline=CSV_NEWLINE) as csv_file:
            writer = csv.writer(
                csv_file,
                delimiter=CSV_DELIMITER,
                lineterminator=CSV_LINE_TERMINATOR,
            )
            writer.writerow(OUTPUT_CSV_HEADERS)
            for row in self._output_rows:
                writer.writerow(row.to_csv_row())

        if validate:
            active_validator = validator or ContractValidator()
            active_validator.validate_output_csv(path, config=config)

    def to_csv_string(self) -> str:
        """
        Render output.csv content directly into a UTF-8 string (for Web downloads).

        Input:
            None.
        Output:
            str: Complete output.csv text with exact Section-12 header.
        """
        buffer = io.StringIO()
        writer = csv.writer(
            buffer,
            delimiter=CSV_DELIMITER,
            lineterminator=CSV_LINE_TERMINATOR,
        )
        writer.writerow(OUTPUT_CSV_HEADERS)
        for row in self._output_rows:
            writer.writerow(row.to_csv_row())
        return buffer.getvalue()
