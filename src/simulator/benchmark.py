"""Reproducible multi-building, multi-profile, multi-seed benchmark runner."""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from typing import Any

from src.algorithms import AlgorithmFactory, SmartDestinationDispatchAlgorithm
from src.algorithms import AllocationAlgorithm
from src.constants import (
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
    ALGO_SMART_DD_PURE,
    BENCHMARK_ALGORITHMS,
    BENCHMARK_DEFAULT_DURATION_S,
    BENCHMARK_DEFAULT_REQUEST_COUNT,
    BENCHMARK_DEFAULT_SEEDS,
    PERCENTAGE_SCALE,
    ZERO_FLOAT,
)
from src.generator import RequestGenerator, TrafficProfile
from src.simulator.engine import SimulationEngine
from src.validation import ContractValidator
from src.models.presets import load_building_presets

MIN_SEEDS_FOR_STD = 2

ALGORITHM_LABELS: dict[str, str] = {
    ALGO_FCFS: "FCFS",
    ALGO_SCAN: "SCAN",
    ALGO_SMART_DD: "Smart DD",
    ALGO_SMART_DD_PURE: "Smart DD (no heuristics)",
}


def create_benchmark_algorithm(name: str) -> AllocationAlgorithm:
    """
    Create an allocation algorithm for the benchmark, including the
    benchmark-only ablation variant that the factory does not expose.

    Input:
        name (str): Algorithm identifier from BENCHMARK_ALGORITHMS.
    Output:
        AllocationAlgorithm: Fresh algorithm instance.
    """
    if name == ALGO_SMART_DD_PURE:
        return SmartDestinationDispatchAlgorithm(use_heuristic_adjustments=False)
    return AlgorithmFactory.create(name)


def _pct_change(base: float, other: float) -> float:
    """
    Percentage change from base to other.

    Input:
        base (float): Baseline value.
        other (float): Compared value.
    Output:
        float: (other - base) / base * 100, or 0 when base is not positive.
    """
    if base <= ZERO_FLOAT:
        return ZERO_FLOAT
    return ((other - base) / base) * PERCENTAGE_SCALE


@dataclass(frozen=True)
class AlgorithmBenchmarkStats:
    """
    Multi-seed performance statistics for one algorithm on one scenario.
    Every per-seed value is a passenger-level average (see MetricsCollector).

    Input:
        algorithm (str): Algorithm identifier.
        total_times_by_seed (tuple[float, ...]): Mean total journey time per seed.
        avg_total_time_s (float): Mean over seeds of the mean total journey time.
        std_total_time_s (float): Sample standard deviation over seeds (0 for one seed).
        avg_waiting_time_s (float): Mean over seeds of the mean waiting time.
        avg_ride_time_s (float): Mean over seeds of the mean ride time.
        avg_p95_total_time_s (float): Mean over seeds of the P95 total journey time.
        total_overflow_requeues (int): Section-9 full-car retries summed over seeds.
    Output:
        AlgorithmBenchmarkStats: Immutable aggregated benchmark record.
    """

    algorithm: str
    total_times_by_seed: tuple[float, ...]
    avg_total_time_s: float
    std_total_time_s: float
    avg_waiting_time_s: float
    avg_ride_time_s: float
    avg_p95_total_time_s: float
    total_overflow_requeues: int


@dataclass(frozen=True)
class BenchmarkScenarioResult:
    """
    Comparative multi-seed results of all benchmark algorithms for a single
    (building, traffic_profile) pair.

    Input:
        building_id (str): Preset building identifier.
        building_name (str): Human-readable building name.
        profile (str): Traffic profile name.
        request_count (int): Number of requests per seed run.
        duration_s (float): Arrival time horizon per seed run.
        seeds (tuple[int, ...]): Deterministic seeds used.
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

    def change_pct(self, baseline_algo: str, algo: str = ALGO_SMART_DD) -> float:
        """
        Percentage change in mean total journey time of algo relative to
        baseline_algo. Negative means algo is faster (less time).

        Input:
            baseline_algo (str): Baseline algorithm identifier.
            algo (str): Compared algorithm identifier (default smart_dd).
        Output:
            float: (algo - baseline) / baseline * 100.
        """
        return _pct_change(
            self.stats_by_algorithm[baseline_algo].avg_total_time_s,
            self.stats_by_algorithm[algo].avg_total_time_s,
        )

    def seed_wins(self, baseline_algo: str, algo: str = ALGO_SMART_DD) -> int:
        """
        Count the seeds in which algo had a strictly lower mean total journey
        time than baseline_algo on the identical request stream (paired comparison).

        Input:
            baseline_algo (str): Baseline algorithm identifier.
            algo (str): Compared algorithm identifier (default smart_dd).
        Output:
            int: Number of seeds won by algo.
        """
        base = self.stats_by_algorithm[baseline_algo].total_times_by_seed
        other = self.stats_by_algorithm[algo].total_times_by_seed
        return sum(1 for b, o in zip(base, other) if o < b)


class BenchmarkRunner:
    """
    Executes reproducible comparative benchmarks of FCFS, SCAN, Smart
    Destination Dispatch and its no-heuristics ablation across validated
    building presets, traffic profiles and multiple deterministic seeds.

    Input:
        seeds (tuple[int, ...]): Deterministic seeds per scenario.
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
        Run all building presets across the given traffic profiles and seeds.

        Input:
            profiles (tuple[TrafficProfile, ...]): Traffic profiles to evaluate.
        Output:
            list[BenchmarkScenarioResult]: Ordered list of scenario results.
        """
        presets: list[dict[str, Any]] = load_building_presets()
        results: list[BenchmarkScenarioResult] = []

        for preset in presets:
            config = self._validator.validate_config_dict(preset["config"])
            for profile in profiles:
                samples: dict[str, dict[str, list[float]]] = {
                    alg: {"total": [], "wait": [], "ride": [], "p95": [], "retries": []}
                    for alg in BENCHMARK_ALGORITHMS
                }

                for seed in self._seeds:
                    requests = RequestGenerator(config, seed=seed).generate(
                        count=self._request_count,
                        duration_s=self._duration_s,
                        profile=profile,
                    )
                    for alg in BENCHMARK_ALGORITHMS:
                        summary = SimulationEngine(
                            config=config,
                            allocator=create_benchmark_algorithm(alg),
                            validator=self._validator,
                        ).run(requests).summary
                        samples[alg]["total"].append(summary.avg_total_time_s)
                        samples[alg]["wait"].append(summary.avg_waiting_time_s)
                        samples[alg]["ride"].append(summary.avg_ride_time_s)
                        samples[alg]["p95"].append(summary.p95_total_time_s)
                        samples[alg]["retries"].append(float(summary.overflow_requeues))

                stats_map: dict[str, AlgorithmBenchmarkStats] = {}
                for alg in BENCHMARK_ALGORITHMS:
                    totals = samples[alg]["total"]
                    stats_map[alg] = AlgorithmBenchmarkStats(
                        algorithm=alg,
                        total_times_by_seed=tuple(totals),
                        avg_total_time_s=statistics.fmean(totals),
                        std_total_time_s=(
                            statistics.stdev(totals)
                            if len(totals) >= MIN_SEEDS_FOR_STD
                            else ZERO_FLOAT
                        ),
                        avg_waiting_time_s=statistics.fmean(samples[alg]["wait"]),
                        avg_ride_time_s=statistics.fmean(samples[alg]["ride"]),
                        avg_p95_total_time_s=statistics.fmean(samples[alg]["p95"]),
                        total_overflow_requeues=int(sum(samples[alg]["retries"])),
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
        Format benchmark results as two GitHub-Flavored Markdown tables:
        total journey time (mean ± std over seeds) with paired seed wins,
        and the waiting / ride / P95 breakdown.

        Input:
            results (list[BenchmarkScenarioResult]): Scenario benchmark results.
        Output:
            str: Markdown text with both tables.
        """
        if not results:
            return ""
        seed_count = len(results[0].seeds)
        lines = [
            f"Mean total journey time in seconds (mean ± std over {seed_count} seeds). "
            "Change is relative to the baseline; negative = Smart DD is faster. "
            "Wins = seeds in which Smart DD beat the baseline on the same requests.",
            "",
            "| Building | Profile | FCFS | SCAN | Smart DD | Smart DD (no heuristics) "
            "| Δ vs FCFS | Δ vs SCAN | Wins vs FCFS | Wins vs SCAN | Retries (FCFS/SCAN/DD) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]

        for item in results:
            st = item.stats_by_algorithm
            best = min(s.avg_total_time_s for s in st.values())
            lines.append(
                f"| {item.building_name} | `{item.profile}` | "
                f"{_total_cell(st[ALGO_FCFS], best)} | {_total_cell(st[ALGO_SCAN], best)} | "
                f"{_total_cell(st[ALGO_SMART_DD], best)} | {_total_cell(st[ALGO_SMART_DD_PURE], best)} | "
                f"{item.change_pct(ALGO_FCFS):+.1f}% | {item.change_pct(ALGO_SCAN):+.1f}% | "
                f"{item.seed_wins(ALGO_FCFS)}/{seed_count} | "
                f"{item.seed_wins(ALGO_SCAN)}/{seed_count} | "
                f"{st[ALGO_FCFS].total_overflow_requeues}/"
                f"{st[ALGO_SCAN].total_overflow_requeues}/"
                f"{st[ALGO_SMART_DD].total_overflow_requeues} |"
            )

        overall = {
            alg: statistics.fmean(
                r.stats_by_algorithm[alg].avg_total_time_s for r in results
            )
            for alg in BENCHMARK_ALGORITHMS
        }
        total_runs = seed_count * len(results)
        wins_fcfs = sum(r.seed_wins(ALGO_FCFS) for r in results)
        wins_scan = sum(r.seed_wins(ALGO_SCAN) for r in results)
        lines.append(
            f"| **Overall Macro-Average ({len(results)} scenarios)** | all | "
            f"{overall[ALGO_FCFS]:.1f} | {overall[ALGO_SCAN]:.1f} | "
            f"{overall[ALGO_SMART_DD]:.1f} | {overall[ALGO_SMART_DD_PURE]:.1f} | "
            f"{_pct_change(overall[ALGO_FCFS], overall[ALGO_SMART_DD]):+.1f}% | {_pct_change(overall[ALGO_SCAN], overall[ALGO_SMART_DD]):+.1f}% | "
            f"{wins_fcfs}/{total_runs} | {wins_scan}/{total_runs} | "
            f"{sum(r.stats_by_algorithm[ALGO_FCFS].total_overflow_requeues for r in results)}/"
            f"{sum(r.stats_by_algorithm[ALGO_SCAN].total_overflow_requeues for r in results)}/"
            f"{sum(r.stats_by_algorithm[ALGO_SMART_DD].total_overflow_requeues for r in results)} |"
        )

        lines += [
            "",
            "Waiting, ride and P95 total time in seconds (means over seeds). "
            "For every passenger total = waiting + ride.",
            "",
            "| Building | Profile | Wait (FCFS / SCAN / DD) | Ride (FCFS / SCAN / DD) "
            "| P95 total (FCFS / SCAN / DD) |",
            "|---|---|---:|---:|---:|",
        ]
        for item in results:
            f, s, d = (
                item.stats_by_algorithm[ALGO_FCFS],
                item.stats_by_algorithm[ALGO_SCAN],
                item.stats_by_algorithm[ALGO_SMART_DD],
            )
            lines.append(
                f"| {item.building_name} | `{item.profile}` | "
                f"{f.avg_waiting_time_s:.1f} / {s.avg_waiting_time_s:.1f} / {d.avg_waiting_time_s:.1f} | "
                f"{f.avg_ride_time_s:.1f} / {s.avg_ride_time_s:.1f} / {d.avg_ride_time_s:.1f} | "
                f"{f.avg_p95_total_time_s:.1f} / {s.avg_p95_total_time_s:.1f} / {d.avg_p95_total_time_s:.1f} |"
            )

        return "\n".join(lines)


def _total_cell(stats: AlgorithmBenchmarkStats, best: float) -> str:
    """
    Format one "mean ± std" table cell, bold when it is the best in its row.

    Input:
        stats (AlgorithmBenchmarkStats): Algorithm statistics for the scenario.
        best (float): Lowest mean total journey time in the row.
    Output:
        str: Markdown cell text.
    """
    text = f"{stats.avg_total_time_s:.1f} ± {stats.std_total_time_s:.1f}"
    return f"**{text}**" if stats.avg_total_time_s == best else text
