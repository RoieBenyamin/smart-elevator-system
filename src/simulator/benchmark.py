"""Reproducible multi-building, multi-profile, multi-seed benchmark runner."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.algorithms import AlgorithmFactory
from src.constants import (
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
    BENCHMARK_DEFAULT_DURATION_S,
    BENCHMARK_DEFAULT_REQUEST_COUNT,
    BENCHMARK_DEFAULT_SEEDS,
    PERCENTAGE_SCALE,
    RACE_DEFAULT_ALGORITHMS,
    ZERO_FLOAT,
)
from src.generator import RequestGenerator, TrafficProfile
from src.simulator.engine import SimulationEngine
from src.validation import ContractValidator
from src.models.presets import load_building_presets


@dataclass(frozen=True)
class AlgorithmBenchmarkStats:
    """
    Multi-seed averaged performance statistics for one algorithm on one scenario.

    Input:
        algorithm (str): Algorithm identifier ('fcfs', 'scan', 'smart_dd').
        avg_total_time_s (float): Mean Avg Total Journey Time (DROPOFF - ASSIGN).
        avg_waiting_time_s (float): Mean Avg Waiting Time (PICKUP - ASSIGN).
        avg_ride_time_s (float): Mean Avg Ride Time (DROPOFF - PICKUP).
        avg_p95_total_time_s (float): Mean P95 Total Journey Time.
        total_overflow_requeues (int): Cumulative Section-9 full-car retries across seeds.
    Output:
        AlgorithmBenchmarkStats: Immutable aggregated benchmark record.
    """

    algorithm: str
    avg_total_time_s: float
    avg_waiting_time_s: float
    avg_ride_time_s: float
    avg_p95_total_time_s: float
    total_overflow_requeues: int


@dataclass(frozen=True)
class BenchmarkScenarioResult:
    """
    Comparative multi-seed benchmark results across FCFS, SCAN, and Smart DD
    for a single (building, traffic_profile) pair.

    Input:
        building_id (str): Preset building identifier.
        building_name (str): Human-readable building name.
        profile (str): Traffic profile name.
        request_count (int): Number of requests per seed run.
        duration_s (float): Arrival time horizon per seed run.
        seeds (tuple[int, ...]): Deterministic seeds averaged.
        stats_by_algorithm (dict[str, AlgorithmBenchmarkStats]): Per-algorithm stats.
    Output:
        BenchmarkScenarioResult: Immutable scenario benchmark bundle.
    """

    building_id: str
    building_name: str
    profile: str
    request_count: int
    duration_s: float
    seeds: tuple[int, ...]
    stats_by_algorithm: dict[str, AlgorithmBenchmarkStats]

    def improvement_pct(self, baseline_algo: str) -> float:
        """
        Compute percentage Total Journey Time reduction of smart_dd vs baseline_algo.

        Input:
            baseline_algo (str): Baseline algorithm identifier ('fcfs' or 'scan').
        Output:
            float: Positive percentage indicates smart_dd is faster than baseline_algo.
        """
        base = self.stats_by_algorithm[baseline_algo].avg_total_time_s
        smart = self.stats_by_algorithm[ALGO_SMART_DD].avg_total_time_s
        if base <= ZERO_FLOAT:
            return ZERO_FLOAT
        return ((base - smart) / base) * PERCENTAGE_SCALE


class BenchmarkRunner:
    """
    Executes reproducible comparative benchmarks of FCFS, SCAN, and Smart
    Destination Dispatch across validated building presets, traffic profiles,
    and multiple deterministic seeds.

    Input:
        seeds (tuple[int, ...]): Deterministic seeds to average per scenario.
        request_count (int): Requests generated per seed run.
        duration_s (float): Arrival window in seconds per seed run.
    Output:
        BenchmarkRunner: Configured reproducible benchmark suite runner.
    """

    def __init__(
        self,
        seeds: tuple[int, ...] = BENCHMARK_DEFAULT_SEEDS,
        request_count: int = BENCHMARK_DEFAULT_REQUEST_COUNT,
        duration_s: float = BENCHMARK_DEFAULT_DURATION_S,
    ) -> None:
        """
        Store benchmark parameters and initialize a reusable ContractValidator.

        Input:
            seeds (tuple[int, ...]): Tuple of integer RNG seeds.
            request_count (int): Requests per workload.
            duration_s (float): Arrival duration in seconds.
        Output:
            None.
        """
        if not seeds:
            raise ValueError("BenchmarkRunner requires at least one seed.")
        self._seeds: tuple[int, ...] = seeds
        self._request_count: int = request_count
        self._duration_s: float = duration_s
        self._validator: ContractValidator = ContractValidator()

    def run_all(
        self,
        profiles: tuple[TrafficProfile, ...] = tuple(TrafficProfile),
    ) -> list[BenchmarkScenarioResult]:
        """
        Run all curated building presets across the specified traffic profiles
        and seeds, returning structured multi-seed comparison results.

        Input:
            profiles (tuple[TrafficProfile, ...]): Traffic profiles to evaluate.
        Output:
            list[BenchmarkScenarioResult]: Ordered list of scenario results.
        """
        presets: list[dict[str, Any]] = load_building_presets()
        results: list[BenchmarkScenarioResult] = []
        seed_count = len(self._seeds)

        for preset in presets:
            config = self._validator.validate_config_dict(preset["config"])
            for profile in profiles:
                accum: dict[str, dict[str, float]] = {
                    alg: {
                        "total": ZERO_FLOAT,
                        "wait": ZERO_FLOAT,
                        "ride": ZERO_FLOAT,
                        "p95": ZERO_FLOAT,
                        "retries": ZERO_FLOAT,
                    }
                    for alg in RACE_DEFAULT_ALGORITHMS
                }

                for seed in self._seeds:
                    requests = RequestGenerator(config, seed=seed).generate(
                        count=self._request_count,
                        duration_s=self._duration_s,
                        profile=profile,
                    )
                    for alg in RACE_DEFAULT_ALGORITHMS:
                        summary = SimulationEngine(
                            config=config,
                            allocator=AlgorithmFactory.create(alg),
                            validator=self._validator,
                        ).run(requests).summary
                        accum[alg]["total"] += summary.avg_end_to_end_passenger_time_s
                        accum[alg]["wait"] += summary.avg_waiting_time_s
                        accum[alg]["ride"] += summary.avg_ride_time_s
                        accum[alg]["p95"] += summary.p95_total_time_s
                        accum[alg]["retries"] += float(summary.overflow_requeues)

                stats_map: dict[str, AlgorithmBenchmarkStats] = {}
                for alg in RACE_DEFAULT_ALGORITHMS:
                    stats_map[alg] = AlgorithmBenchmarkStats(
                        algorithm=alg,
                        avg_total_time_s=accum[alg]["total"] / seed_count,
                        avg_waiting_time_s=accum[alg]["wait"] / seed_count,
                        avg_ride_time_s=accum[alg]["ride"] / seed_count,
                        avg_p95_total_time_s=accum[alg]["p95"] / seed_count,
                        total_overflow_requeues=int(accum[alg]["retries"]),
                    )

                results.append(
                    BenchmarkScenarioResult(
                        building_id=preset["id"],
                        building_name=config.building.name,
                        profile=profile.value,
                        request_count=self._request_count,
                        duration_s=self._duration_s,
                        seeds=self._seeds,
                        stats_by_algorithm=stats_map,
                    )
                )

        return results

    @staticmethod
    def format_markdown_table(
        results: list[BenchmarkScenarioResult],
    ) -> str:
        """
        Format benchmark results as a clean GitHub-Flavored Markdown table.

        Input:
            results (list[BenchmarkScenarioResult]): Scenario benchmark results.
        Output:
            str: Markdown table summarizing all scenarios and percentage gains.
        """
        lines = [
            "| Building | Traffic Profile | FCFS Total (s) | SCAN Total (s) | Smart DD Total (s) | Smart DD vs FCFS | Smart DD vs SCAN | Retries (FCFS/SCAN/DD) |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
        for item in results:
            fcfs = item.stats_by_algorithm[ALGO_FCFS]
            scan = item.stats_by_algorithm[ALGO_SCAN]
            smart = item.stats_by_algorithm[ALGO_SMART_DD]
            gain_fcfs = item.improvement_pct(ALGO_FCFS)
            gain_scan = item.improvement_pct(ALGO_SCAN)
            retries_str = (
                f"{fcfs.total_overflow_requeues}/"
                f"{scan.total_overflow_requeues}/"
                f"{smart.total_overflow_requeues}"
            )
            best_val = min(
                fcfs.avg_total_time_s,
                scan.avg_total_time_s,
                smart.avg_total_time_s,
            )
            fcfs_cell = (
                f"**{fcfs.avg_total_time_s:.2f}**"
                if fcfs.avg_total_time_s == best_val
                else f"{fcfs.avg_total_time_s:.2f}"
            )
            scan_cell = (
                f"**{scan.avg_total_time_s:.2f}**"
                if scan.avg_total_time_s == best_val
                else f"{scan.avg_total_time_s:.2f}"
            )
            smart_cell = (
                f"**{smart.avg_total_time_s:.2f}**"
                if smart.avg_total_time_s == best_val
                else f"{smart.avg_total_time_s:.2f}"
            )
            lines.append(
                f"| {item.building_name} | `{item.profile}` | "
                f"{fcfs_cell} | {scan_cell} | {smart_cell} | "
                f"{gain_fcfs:+.1f}% | {gain_scan:+.1f}% | {retries_str} |"
            )

        if results:
            overall_fcfs = sum(
                r.stats_by_algorithm[ALGO_FCFS].avg_total_time_s for r in results
            ) / len(results)
            overall_scan = sum(
                r.stats_by_algorithm[ALGO_SCAN].avg_total_time_s for r in results
            ) / len(results)
            overall_smart = sum(
                r.stats_by_algorithm[ALGO_SMART_DD].avg_total_time_s
                for r in results
            ) / len(results)
            overall_vs_fcfs = (
                ((overall_fcfs - overall_smart) / overall_fcfs) * PERCENTAGE_SCALE
                if overall_fcfs > ZERO_FLOAT
                else ZERO_FLOAT
            )
            overall_vs_scan = (
                ((overall_scan - overall_smart) / overall_scan) * PERCENTAGE_SCALE
                if overall_scan > ZERO_FLOAT
                else ZERO_FLOAT
            )
            tot_r_fcfs = sum(
                r.stats_by_algorithm[ALGO_FCFS].total_overflow_requeues
                for r in results
            )
            tot_r_scan = sum(
                r.stats_by_algorithm[ALGO_SCAN].total_overflow_requeues
                for r in results
            )
            tot_r_smart = sum(
                r.stats_by_algorithm[ALGO_SMART_DD].total_overflow_requeues
                for r in results
            )
            lines.append(
                f"| **Overall Macro-Average ({len(results)} scenarios)** | **All** | "
                f"**{overall_fcfs:.2f}** | **{overall_scan:.2f}** | "
                f"**{overall_smart:.2f}** | **{overall_vs_fcfs:+.1f}%** | "
                f"**{overall_vs_scan:+.1f}%** | "
                f"**{tot_r_fcfs}/{tot_r_scan}/{tot_r_smart}** |"
            )

        return "\n".join(lines)
