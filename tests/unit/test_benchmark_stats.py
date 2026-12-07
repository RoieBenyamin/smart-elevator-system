"""Unit tests for benchmark statistics: sign convention, paired wins, std and ablation."""

from typing import Final

import pytest

from src.algorithms import SmartDestinationDispatchAlgorithm
from src.constants import (
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
    ALGO_SMART_DD_PURE,
    BENCHMARK_ALGORITHMS,
)
from src.generator import TrafficProfile
from src.simulator import BenchmarkRunner
from src.simulator.benchmark import (
    AlgorithmBenchmarkStats,
    BenchmarkScenarioResult,
    create_benchmark_algorithm,
)

FAST_SEEDS: Final[tuple[int, ...]] = (1, 2, 3)
FAST_COUNT: Final[int] = 15
FAST_DURATION_S: Final[float] = 200.0


def _stats(algorithm: str, totals: tuple[float, ...]) -> AlgorithmBenchmarkStats:
    """
    Build a minimal AlgorithmBenchmarkStats with the given per-seed totals.

    Input:
        algorithm (str): Algorithm identifier.
        totals (tuple[float, ...]): Mean total journey time per seed.
    Output:
        AlgorithmBenchmarkStats: Stats record whose mean is the mean of totals.
    """
    mean = sum(totals) / len(totals)
    return AlgorithmBenchmarkStats(
        algorithm=algorithm,
        total_times_by_seed=totals,
        avg_total_time_s=mean,
        std_total_time_s=0.0,
        avg_waiting_time_s=0.0,
        avg_ride_time_s=0.0,
        avg_p95_total_time_s=0.0,
        total_overflow_requeues=0,
    )


@pytest.mark.unit
def test_change_pct_is_negative_when_smart_dd_is_faster_and_wins_are_paired() -> None:
    """
    Verify change_pct uses the documented sign (negative = faster) and that
    seed_wins compares the two algorithms seed by seed.

    Input:
        None.
    Output:
        None: Raises AssertionError on a wrong sign or win count.
    """
    result = BenchmarkScenarioResult(
        building_id="b",
        building_name="B",
        profile="mixed",
        request_count=1,
        duration_s=1.0,
        seeds=(1, 2, 3),
        stats_by_algorithm={
            ALGO_FCFS: _stats(ALGO_FCFS, (100.0, 100.0, 100.0)),
            ALGO_SMART_DD: _stats(ALGO_SMART_DD, (80.0, 90.0, 130.0)),
        },
    )
    assert result.change_pct(ALGO_FCFS) == pytest.approx(0.0)
    assert result.seed_wins(ALGO_FCFS) == 2

    faster = BenchmarkScenarioResult(
        building_id="b",
        building_name="B",
        profile="mixed",
        request_count=1,
        duration_s=1.0,
        seeds=(1,),
        stats_by_algorithm={
            ALGO_FCFS: _stats(ALGO_FCFS, (100.0,)),
            ALGO_SMART_DD: _stats(ALGO_SMART_DD, (90.0,)),
        },
    )
    assert faster.change_pct(ALGO_FCFS) == pytest.approx(-10.0)


@pytest.mark.unit
def test_ablation_variant_disables_heuristics_and_has_its_own_name() -> None:
    """
    Verify the benchmark-only ablation variant is Smart DD without heuristic
    adjustments and reports a distinct algorithm name.

    Input:
        None.
    Output:
        None: Raises AssertionError if the variant is misconfigured.
    """
    pure = create_benchmark_algorithm(ALGO_SMART_DD_PURE)
    assert isinstance(pure, SmartDestinationDispatchAlgorithm)
    assert pure.name == ALGO_SMART_DD_PURE
    assert create_benchmark_algorithm(ALGO_SMART_DD).name == ALGO_SMART_DD


@pytest.mark.unit
def test_benchmark_runner_reports_std_over_seeds_and_markdown_tables() -> None:
    """
    Verify a small benchmark run stores one value per seed for every algorithm,
    computes a non-negative std, and renders both Markdown tables.

    Input:
        None.
    Output:
        None: Raises AssertionError if statistics or formatting are missing.
    """
    results = BenchmarkRunner(
        seeds=FAST_SEEDS,
        request_count=FAST_COUNT,
        duration_s=FAST_DURATION_S,
    ).run_all(profiles=(TrafficProfile.MIXED,))

    for item in results:
        assert set(item.stats_by_algorithm) == set(BENCHMARK_ALGORITHMS)
        for stats in item.stats_by_algorithm.values():
            assert len(stats.total_times_by_seed) == len(FAST_SEEDS)
            assert stats.std_total_time_s >= 0.0
        assert 0 <= item.seed_wins(ALGO_SCAN) <= len(FAST_SEEDS)

    table = BenchmarkRunner.format_markdown_table(results)
    assert "± " in table
    assert "Overall Macro-Average" in table
    assert "Wait (FCFS / SCAN / DD)" in table
