"""Factory registry instantiating AllocationAlgorithm strategies by name."""

from __future__ import annotations

from typing import Optional

from src.algorithms.base import AllocationAlgorithm
from src.algorithms.fcfs import FCFSAlgorithm
from src.algorithms.scan import SCANAlgorithm
from src.algorithms.smart_dd import SmartDestinationDispatchAlgorithm
from src.constants import ALGO_FCFS, ALGO_SCAN, ALGO_SMART_DD


class AlgorithmFactory:
    """
    Factory class decoupling CLI, Simulator, and Web GUI from concrete
    AllocationAlgorithm subclasses.

    Input:
        None (static factory methods).
    Output:
        AlgorithmFactory: Factory interface for instantiating algorithms.
    """

    @staticmethod
    def list_available() -> tuple[str, ...]:
        """
        Return the sorted tuple of currently registered allocation algorithm names.

        Input:
            None.
        Output:
            tuple[str, ...]: Registered algorithm identifiers.
        """
        return (ALGO_FCFS, ALGO_SCAN, ALGO_SMART_DD)

    @staticmethod
    def create(
        algorithm_name: str,
        esp32_url: Optional[str] = None,
    ) -> AllocationAlgorithm:
        """
        Instantiate a concrete AllocationAlgorithm by its canonical name.

        Input:
            algorithm_name (str): Canonical name ('fcfs', 'scan', 'smart_dd').
            esp32_url (Optional[str]): Optional base URL reserved for remote ESP32 mode.
        Output:
            AllocationAlgorithm: Newly constructed algorithm strategy instance.
        """
        _ = esp32_url
        normalized = algorithm_name.strip().lower()
        if normalized == ALGO_FCFS:
            return FCFSAlgorithm()
        if normalized == ALGO_SCAN:
            return SCANAlgorithm()
        if normalized == ALGO_SMART_DD:
            return SmartDestinationDispatchAlgorithm()
        raise ValueError(
            f"Unknown algorithm '{algorithm_name}'. "
            f"Available: {list(AlgorithmFactory.list_available())}."
        )
