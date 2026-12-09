"""Performance KPI and simulation summary dataclasses."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.constants import ZERO_FLOAT


@dataclass(frozen=True)
class RequestMetrics:
    """
    Timing breakdown for a single completed passenger request.

    Input:
        request_id (str): Completed request identifier.
        elevator_id (str): Elevator that served the request.
        assign_time_s (float): Timestamp of ASSIGN event.
        pickup_time_s (float): Timestamp of PICKUP event (doors opened at src).
        dropoff_time_s (float): Timestamp of DROPOFF event (doors opened at dst).
    Output:
        RequestMetrics: Immutable per-request metric record.
    """

    request_id: str
    elevator_id: str
    assign_time_s: float
    pickup_time_s: float
    dropoff_time_s: float

    @property
    def waiting_time_s(self) -> float:
        """
        Compute passenger waiting time (PICKUP - ASSIGN).

        Input:
            None.
        Output:
            float: Waiting time in seconds.
        """
        return self.pickup_time_s - self.assign_time_s

    @property
    def ride_time_s(self) -> float:
        """
        Compute passenger in-cabin ride time (DROPOFF - PICKUP).

        Input:
            None.
        Output:
            float: Ride time in seconds.
        """
        return self.dropoff_time_s - self.pickup_time_s

    @property
    def total_journey_time_s(self) -> float:
        """
        Compute primary objective Total Journey Time (DROPOFF - ASSIGN).

        Input:
            None.
        Output:
            float: Total journey time in seconds.
        """
        return self.dropoff_time_s - self.assign_time_s


@dataclass(frozen=True)
class ElevatorMetrics:
    """
    Operational utilization summary for one elevator car.

    Input:
        elevator_id (str): Elevator identifier.
        served_passengers (int): Number of passengers dropped off by this car.
        total_stops (int): Total physical door-open stops executed.
        total_floors_traveled (int): Cumulative floors moved across the simulation.
        peak_persons (int): Peak simultaneous onboard passenger count.
    Output:
        ElevatorMetrics: Immutable per-elevator operational summary.
    """

    elevator_id: str
    served_passengers: int
    total_stops: int
    total_floors_traveled: int
    peak_persons: int

    def to_dict(self) -> dict[str, Any]:
        """
        Convert ElevatorMetrics into a JSON-serializable dictionary for CLI/Web KPIs.

        Input:
            None.
        Output:
            dict[str, Any]: Dictionary of per-elevator metrics.
        """
        return {
            "elevator_id": self.elevator_id,
            "served_passengers": self.served_passengers,
            "total_stops": self.total_stops,
            "total_floors_traveled": self.total_floors_traveled,
            "peak_persons": self.peak_persons,
        }


@dataclass(frozen=True)
class SimulationSummary:
    """
    Aggregated KPI summary across an entire simulation run.

    Input:
        algorithm_name (str): Name of the allocation algorithm evaluated.
        total_requests (int): Number of initial passenger requests submitted.
        completed_requests (int): Number of passengers delivered to their destination.
        overflow_requeues (int): Number of Section-9 full-car retry requests emitted.
        avg_waiting_time_s (float): Mean waiting time, final PICKUP - original ASSIGN.
        avg_ride_time_s (float): Mean ride time, DROPOFF - PICKUP.
        avg_total_time_s (float): Mean total journey time, DROPOFF - original ASSIGN (primary KPI).
        p95_total_time_s (float): 95th-percentile total journey time.
        max_total_time_s (float): Worst-case total journey time.
        simulation_end_time_s (float): Timestamp of the final simulation event.
        elevator_metrics (tuple[ElevatorMetrics, ...]): Per-car utilization metrics.
        median_waiting_time_s (float): Median (P50) waiting time across passengers.
        median_ride_time_s (float): Median (P50) ride time across passengers.
        median_total_time_s (float): Median (P50) total journey time across passengers.
        p95_waiting_time_s (float): 95th-percentile waiting time.
        p95_ride_time_s (float): 95th-percentile ride time.
        max_waiting_time_s (float): Worst-case waiting time.
        max_ride_time_s (float): Worst-case ride time.
    Output:
        SimulationSummary: Immutable aggregated simulation summary.
    """

    algorithm_name: str
    total_requests: int
    completed_requests: int
    overflow_requeues: int
    avg_waiting_time_s: float
    avg_ride_time_s: float
    avg_total_time_s: float
    p95_total_time_s: float
    max_total_time_s: float
    simulation_end_time_s: float
    elevator_metrics: tuple[ElevatorMetrics, ...]
    median_waiting_time_s: float = ZERO_FLOAT
    median_ride_time_s: float = ZERO_FLOAT
    median_total_time_s: float = ZERO_FLOAT
    p95_waiting_time_s: float = ZERO_FLOAT
    p95_ride_time_s: float = ZERO_FLOAT
    max_waiting_time_s: float = ZERO_FLOAT
    max_ride_time_s: float = ZERO_FLOAT

    def to_dict(self) -> dict[str, Any]:
        """
        Serialize SimulationSummary into a JSON-compatible dictionary.

        Input:
            None.
        Output:
            dict[str, Any]: Dictionary containing all aggregated KPIs.
        """
        return {
            "algorithm_name": self.algorithm_name,
            "total_requests": self.total_requests,
            "completed_requests": self.completed_requests,
            "overflow_requeues": self.overflow_requeues,
            "avg_waiting_time_s": self.avg_waiting_time_s,
            "avg_ride_time_s": self.avg_ride_time_s,
            "avg_total_time_s": self.avg_total_time_s,
            "median_waiting_time_s": self.median_waiting_time_s,
            "median_ride_time_s": self.median_ride_time_s,
            "median_total_time_s": self.median_total_time_s,
            "p95_waiting_time_s": self.p95_waiting_time_s,
            "p95_ride_time_s": self.p95_ride_time_s,
            "p95_total_time_s": self.p95_total_time_s,
            "max_waiting_time_s": self.max_waiting_time_s,
            "max_ride_time_s": self.max_ride_time_s,
            "max_total_time_s": self.max_total_time_s,
            "simulation_end_time_s": self.simulation_end_time_s,
            "elevator_metrics": [m.to_dict() for m in self.elevator_metrics],
        }
