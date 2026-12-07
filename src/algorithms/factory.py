"""Factory registry instantiating AllocationAlgorithm strategies by name."""

from __future__ import annotations

from typing import Optional

from src.algorithms.base import AllocationAlgorithm
from src.algorithms.fcfs import FCFSAlgorithm
from src.algorithms.scan import SCANAlgorithm
from src.algorithms.smart_dd import SmartDestinationDispatchAlgorithm
from src.constants import ALGO_ESP32, ALGO_FCFS, ALGO_SCAN, ALGO_SMART_DD
from src.esp32.remote_algorithm import ESP32RemoteAlgorithm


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
        Return the tuple of currently registered allocation algorithm names.

        Input:
            None.
        Output:
            tuple[str, ...]: Registered algorithm identifiers.
        """
        return (ALGO_FCFS, ALGO_SCAN, ALGO_SMART_DD, ALGO_ESP32)

    @staticmethod
    def create(
        algorithm_name: str,
        esp32_url: Optional[str] = None,
    ) -> AllocationAlgorithm:
        """
        Instantiate a concrete AllocationAlgorithm by its canonical name.

        Input:
            algorithm_name (str): Canonical name ('fcfs', 'scan', 'smart_dd', 'esp32').
            esp32_url (Optional[str]): Required ESP32 base URL when algorithm_name == 'esp32'.
        Output:
            AllocationAlgorithm: Newly constructed algorithm strategy instance.
        """
        normalized = algorithm_name.strip().lower()
        if normalized == ALGO_FCFS:
            return FCFSAlgorithm()
        if normalized == ALGO_SCAN:
            return SCANAlgorithm()
        if normalized == ALGO_SMART_DD:
            return SmartDestinationDispatchAlgorithm()
        if normalized == ALGO_ESP32:
            if not esp32_url:
                raise ValueError(
                    "ESP32 algorithm requires a non-empty --esp32-url "
                    "(e.g., 'http://192.168.1.50' or 'http://127.0.0.1:8081')."
                )
            return ESP32RemoteAlgorithm(base_url=esp32_url)
        raise ValueError(
            f"Unknown algorithm '{algorithm_name}'. "
            f"Available: {list(AlgorithmFactory.list_available())}."
        )
