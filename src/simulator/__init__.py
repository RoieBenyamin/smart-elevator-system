"""Public exports for the discrete-event elevator simulator package."""

from src.simulator.benchmark import (
    AlgorithmBenchmarkStats,
    BenchmarkRunner,
    BenchmarkScenarioResult,
)
from src.simulator.elevator_car import (
    AnimationSegment,
    ElevatorCar,
    PassengerRecord,
)
from src.simulator.engine import SimulationEngine, SimulationResult
from src.simulator.event_queue import EventQueue, SimEvent, SimEventType
from src.simulator.metrics_collector import MetricsCollector
from src.simulator.protocols import (
    ElevatorAllocatorProtocol,
    SimpleRoundRobinAllocator,
)

__all__ = [
    "AlgorithmBenchmarkStats",
    "AnimationSegment",
    "BenchmarkRunner",
    "BenchmarkScenarioResult",
    "ElevatorAllocatorProtocol",
    "ElevatorCar",
    "EventQueue",
    "MetricsCollector",
    "PassengerRecord",
    "SimEvent",
    "SimEventType",
    "SimpleRoundRobinAllocator",
    "SimulationEngine",
    "SimulationResult",
]
