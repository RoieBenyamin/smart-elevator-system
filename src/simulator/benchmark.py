"""Reproducible multi-building, multi-profile, multi-seed benchmark runner."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import Any, Final

from src.algorithms import AlgorithmFactory, AllocationAlgorithm
from src.constants import (
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
    ALGO_SMART_DD_PURE,
    BENCHMARK_ALGORITHMS,
    BENCHMARK_DEFAULT_DURATION_S,
    BENCHMARK_DEFAULT_REQUEST_COUNT,
    BENCHMARK_DEFAULT_SEEDS,
    BENCHMARK_MIN_SEEDS_FOR_STD,
    FIRST_INDEX,
    FLOAT_TOLERANCE,
    MIN_REQUEST_COUNT,
    MIN_VALID_TIME_S,
    PERCENTAGE_SCALE,
    UNIT_STEP,
    ZERO_FLOAT,
)
from src.generator import RequestGenerator, TrafficProfile
from src.models import SimulationConfig
from src.models.presets import load_building_presets
from src.simulator.engine import SimulationEngine
from src.validation import ContractValidator

ALGORITHM_LABELS: Final[dict[str, str]] = {
    ALGO_FCFS: "FCFS",
    ALGO_SCAN: "SCAN",
    ALGO_SMART_DD: "Smart DD",
    ALGO_SMART_DD_PURE: "Smart DD (no heuristics)",
}


def create_benchmark_algorithm(name: str) -> AllocationAlgorithm:
    """
    Create an allocation algorithm for the benchmark via AlgorithmFactory.

    Input:
        name (str): Algorithm identifier from BENCHMARK_ALGORITHMS.
    Output:
        AllocationAlgorithm: Fresh algorithm instance.
    """
    return AlgorithmFactory.create(name)


def _pct_change(base: float, other: float) -> float:
    """
    Compute percentage change from base to other.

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
    Every per-seed value is a passenger-level metric (see MetricsCollector).

    Input:
        algorithm (str): Algorithm identifier.
        total_times_by_seed (tuple[float, ...]): Mean total journey time per seed.
        avg_total_time_s (float): Mean over seeds of the mean total journey time.
        std_total_time_s (float): Sample standard deviation over seeds (0 for one seed).
        avg_waiting_time_s (float): Mean over seeds of the mean waiting time.
        avg_ride_time_s (float): Mean over seeds of the mean ride time.
        avg_p95_total_time_s (float): Mean over seeds of the P95 total journey time.
        total_overflow_requeues (int): Section-9 full-car retries summed over seeds.
        avg_median_total_time_s (float): Mean over seeds of median (P50) total time.
        avg_max_total_time_s (float): Mean over seeds of worst-case total time.
        avg_median_waiting_time_s (float): Mean over seeds of median waiting time.
        avg_max_waiting_time_s (float): Mean over seeds of max waiting time.
        avg_median_ride_time_s (float): Mean over seeds of median ride time.
        avg_max_ride_time_s (float): Mean over seeds of max ride time.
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
    avg_median_total_time_s: float = ZERO_FLOAT
    avg_max_total_time_s: float = ZERO_FLOAT
    avg_median_waiting_time_s: float = ZERO_FLOAT
    avg_max_waiting_time_s: float = ZERO_FLOAT
    avg_median_ride_time_s: float = ZERO_FLOAT
    avg_max_ride_time_s: float = ZERO_FLOAT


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
        return sum(UNIT_STEP for b, o in zip(base, other) if o < b - FLOAT_TOLERANCE)


def _total_cell(stats: AlgorithmBenchmarkStats, best: float) -> str:
    """
    Format one "mean ± std" table cell, bold when it matches the best in its row.

    Input:
        stats (AlgorithmBenchmarkStats): Algorithm statistics for the scenario.
        best (float): Lowest mean total journey time in the row.
    Output:
        str: Markdown cell text.
    """
    text = f"{stats.avg_total_time_s:.1f} ± {stats.std_total_time_s:.1f}"
    return (
        f"**{text}**"
        if math.isclose(stats.avg_total_time_s, best, abs_tol=FLOAT_TOLERANCE)
        else text
    )


def _format_primary_table(
    results: list[BenchmarkScenarioResult],
    seed_count: int,
) -> list[str]:
    """
    Build Markdown lines for the primary mean ± std total journey time table.

    Input:
        results (list[BenchmarkScenarioResult]): Scenario benchmark results.
        seed_count (int): Number of paired seeds evaluated per scenario.
    Output:
        list[str]: Markdown table lines including macro-average footer row.
    """
    lines = [
        f"Mean total journey time in seconds (mean ± std over {seed_count} seeds). "
        "Change is relative to the baseline; negative = Smart DD is faster. "
        "Wins = seeds in which Smart DD beat the baseline on the same requests.",
        "",
        f"| Building | Profile | {ALGORITHM_LABELS[ALGO_FCFS]} | "
        f"{ALGORITHM_LABELS[ALGO_SCAN]} | {ALGORITHM_LABELS[ALGO_SMART_DD]} | "
        f"{ALGORITHM_LABELS[ALGO_SMART_DD_PURE]} | Δ vs FCFS | Δ vs SCAN | "
        "Wins vs FCFS | Wins vs SCAN | Retries (FCFS/SCAN/DD) |",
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
        alg: statistics.fmean(r.stats_by_algorithm[alg].avg_total_time_s for r in results)
        for alg in BENCHMARK_ALGORITHMS
    }
    total_runs = seed_count * len(results)
    lines.append(
        f"| **Overall Macro-Average ({len(results)} scenarios)** | all | "
        f"{overall[ALGO_FCFS]:.1f} | {overall[ALGO_SCAN]:.1f} | "
        f"{overall[ALGO_SMART_DD]:.1f} | {overall[ALGO_SMART_DD_PURE]:.1f} | "
        f"{_pct_change(overall[ALGO_FCFS], overall[ALGO_SMART_DD]):+.1f}% | "
        f"{_pct_change(overall[ALGO_SCAN], overall[ALGO_SMART_DD]):+.1f}% | "
        f"{sum(r.seed_wins(ALGO_FCFS) for r in results)}/{total_runs} | "
        f"{sum(r.seed_wins(ALGO_SCAN) for r in results)}/{total_runs} | "
        f"{sum(r.stats_by_algorithm[ALGO_FCFS].total_overflow_requeues for r in results)}/"
        f"{sum(r.stats_by_algorithm[ALGO_SCAN].total_overflow_requeues for r in results)}/"
        f"{sum(r.stats_by_algorithm[ALGO_SMART_DD].total_overflow_requeues for r in results)} |"
    )
    return lines


def _format_breakdown_table(results: list[BenchmarkScenarioResult]) -> list[str]:
    """
    Build Markdown lines for the Wait, Ride, Median (P50), P95, and Max table.

    Input:
        results (list[BenchmarkScenarioResult]): Scenario benchmark results.
    Output:
        list[str]: Markdown table lines for secondary distribution metrics.
    """
    lines = [
        "",
        "Waiting, ride, median (P50), P95, and max total time in seconds (means over seeds). "
        "For every passenger total = waiting + ride.",
        "",
        "| Building | Profile | Wait (FCFS / SCAN / DD) | Ride (FCFS / SCAN / DD) "
        "| Median total (FCFS / SCAN / DD) | P95 total (FCFS / SCAN / DD) "
        "| Max total (FCFS / SCAN / DD) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for item in results:
        f = item.stats_by_algorithm[ALGO_FCFS]
        s = item.stats_by_algorithm[ALGO_SCAN]
        d = item.stats_by_algorithm[ALGO_SMART_DD]
        lines.append(
            f"| {item.building_name} | `{item.profile}` | "
            f"{f.avg_waiting_time_s:.1f} / {s.avg_waiting_time_s:.1f} / {d.avg_waiting_time_s:.1f} | "
            f"{f.avg_ride_time_s:.1f} / {s.avg_ride_time_s:.1f} / {d.avg_ride_time_s:.1f} | "
            f"{f.avg_median_total_time_s:.1f} / {s.avg_median_total_time_s:.1f} / {d.avg_median_total_time_s:.1f} | "
            f"{f.avg_p95_total_time_s:.1f} / {s.avg_p95_total_time_s:.1f} / {d.avg_p95_total_time_s:.1f} | "
            f"{f.avg_max_total_time_s:.1f} / {s.avg_max_total_time_s:.1f} / {d.avg_max_total_time_s:.1f} |"
        )
    return lines


def _aggregate_algorithm_stats(
    algorithm: str,
    samples: dict[str, list[float]],
) -> AlgorithmBenchmarkStats:
    """
    Aggregate per-seed simulation metrics into one immutable AlgorithmBenchmarkStats.

    Input:
        algorithm (str): Algorithm identifier.
        samples (dict[str, list[float]]): Per-seed metric lists collected across trials.
    Output:
        AlgorithmBenchmarkStats: Aggregated mean, std, median, P95, max, and retry stats.
    """
    totals = samples["total"]
    return AlgorithmBenchmarkStats(
        algorithm=algorithm,
        total_times_by_seed=tuple(totals),
        avg_total_time_s=statistics.fmean(totals),
        std_total_time_s=(
            statistics.stdev(totals)
            if len(totals) >= BENCHMARK_MIN_SEEDS_FOR_STD
            else ZERO_FLOAT
        ),
        avg_waiting_time_s=statistics.fmean(samples["wait"]),
        avg_ride_time_s=statistics.fmean(samples["ride"]),
        avg_p95_total_time_s=statistics.fmean(samples["p95_total"]),
        total_overflow_requeues=int(sum(samples["retries"])),
        avg_median_total_time_s=statistics.fmean(samples["med_total"]),
        avg_max_total_time_s=statistics.fmean(samples["max_total"]),
        avg_median_waiting_time_s=statistics.fmean(samples["med_wait"]),
        avg_max_waiting_time_s=statistics.fmean(samples["max_wait"]),
        avg_median_ride_time_s=statistics.fmean(samples["med_ride"]),
        avg_max_ride_time_s=statistics.fmean(samples["max_ride"]),
    )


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
            request_count (int): Requests per workload (>= 1).
            duration_s (float): Arrival duration in seconds (>= 0).
        Output:
            None.
        """
        if not seeds:
            raise ValueError("BenchmarkRunner requires at least one seed.")
        if request_count < MIN_REQUEST_COUNT:
            raise ValueError(f"request_count must be >= {MIN_REQUEST_COUNT}.")
        if not math.isfinite(duration_s) or duration_s < MIN_VALID_TIME_S:
            raise ValueError(f"duration_s must be finite and >= {MIN_VALID_TIME_S}.")
        self._seeds: tuple[int, ...] = seeds
        self._request_count: int = request_count
        self._duration_s: float = duration_s
        self._validator: ContractValidator = ContractValidator()

    @staticmethod
    def _record_summary_sample(
        rec: dict[str, list[float]],
        summary: Any,
    ) -> None:
        """
        Append one SimulationSummary's KPI fields into an algorithm's sample buckets.

        Input:
            rec (dict[str, list[float]]): Per-metric sample lists for one algorithm.
            summary (Any): SimulationSummary returned by SimulationEngine.run().
        Output:
            None: Appends values in place.
        """
        for key, value in (
            ("total", summary.avg_total_time_s),
            ("wait", summary.avg_waiting_time_s),
            ("ride", summary.avg_ride_time_s),
            ("med_total", summary.median_total_time_s),
            ("p95_total", summary.p95_total_time_s),
            ("max_total", summary.max_total_time_s),
            ("med_wait", summary.median_waiting_time_s),
            ("max_wait", summary.max_waiting_time_s),
            ("med_ride", summary.median_ride_time_s),
            ("max_ride", summary.max_ride_time_s),
            ("retries", float(summary.overflow_requeues)),
        ):
            rec[key].append(value)

    def _run_scenario(
        self,
        preset_id: str,
        config: SimulationConfig,
        profile: TrafficProfile,
    ) -> BenchmarkScenarioResult:
        """
        Evaluate all benchmark algorithms across every configured seed for one
        (building, traffic_profile) scenario, varying both request and boarding seeds.

        Input:
            preset_id (str): Preset identifier.
            config (SimulationConfig): Validated base building configuration.
            profile (TrafficProfile): Traffic profile to evaluate.
        Output:
            BenchmarkScenarioResult: Paired multi-seed benchmark summary.
        """
        keys = (
            "total", "wait", "ride", "med_total", "p95_total",
            "max_total", "med_wait", "max_wait", "med_ride", "max_ride", "retries",
        )
        samples: dict[str, dict[str, list[float]]] = {
            alg: {k: [] for k in keys} for alg in BENCHMARK_ALGORITHMS
        }
        for seed in self._seeds:
            seeded_cfg = SimulationConfig(seed=seed, building=config.building)
            requests = RequestGenerator(seeded_cfg, seed=seed).generate(
                count=self._request_count, duration_s=self._duration_s, profile=profile
            )
            for alg in BENCHMARK_ALGORITHMS:
                summary = SimulationEngine(
                    config=seeded_cfg,
                    allocator=create_benchmark_algorithm(alg),
                    validator=self._validator,
                ).run(requests).summary
                self._record_summary_sample(samples[alg], summary)

        stats_map = {
            alg: _aggregate_algorithm_stats(alg, samples[alg])
            for alg in BENCHMARK_ALGORITHMS
        }
        return BenchmarkScenarioResult(
            building_id=preset_id,
            building_name=config.building.name,
            profile=profile.value,
            request_count=self._request_count,
            duration_s=self._duration_s,
            seeds=self._seeds,
            stats_by_algorithm=stats_map,
        )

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
        results: list[BenchmarkScenarioResult] = []
        for preset in load_building_presets():
            config = self._validator.validate_config_dict(preset["config"])
            for profile in profiles:
                results.append(self._run_scenario(preset["id"], config, profile))
        return results

    @staticmethod
    def format_markdown_table(
        results: list[BenchmarkScenarioResult],
    ) -> str:
        """
        Format benchmark results as two GitHub-Flavored Markdown tables:
        total journey time (mean ± std over seeds) with paired seed wins,
        and the Wait / Ride / Median (P50) / P95 / Max breakdown.

        Input:
            results (list[BenchmarkScenarioResult]): Scenario benchmark results.
        Output:
            str: Markdown text with both tables.
        """
        if not results:
            return ""
        seed_count = len(results[FIRST_INDEX].seeds)
        lines = _format_primary_table(results, seed_count)
        lines.extend(_format_breakdown_table(results))
        return "\n".join(lines)
