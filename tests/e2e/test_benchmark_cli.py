"""End-to-end tests for the reproducible BenchmarkRunner and CLI benchmark command."""

import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest

from src.constants import (
    ALGO_FCFS,
    ALGO_SCAN,
    ALGO_SMART_DD,
    CLI_EXIT_OK,
    CSV_ENCODING,
    PROJECT_ROOT,
)
from src.generator import TrafficProfile
from src.simulator import BenchmarkRunner

FAST_COUNT: Final[int] = 20
FAST_DURATION_S: Final[float] = 100.0
FAST_SEEDS: Final[tuple[int, ...]] = (42,)
EXPECTED_BUILDING_COUNT: Final[int] = 3


@pytest.mark.e2e
def test_benchmark_runner_and_cli_markdown_export(tmp_path: Path) -> None:
    """
    Verify BenchmarkRunner and 'python main.py benchmark --markdown-out'
    execute cleanly across all 3 building presets and format a valid table.

    Input:
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if benchmark runner or CLI fails.
    """
    runner = BenchmarkRunner(
        seeds=FAST_SEEDS,
        request_count=FAST_COUNT,
        duration_s=FAST_DURATION_S,
    )
    results = runner.run_all(profiles=(TrafficProfile.MORNING_UP_PEAK,))
    assert len(results) == EXPECTED_BUILDING_COUNT
    for item in results:
        assert ALGO_FCFS in item.stats_by_algorithm
        assert ALGO_SCAN in item.stats_by_algorithm
        assert ALGO_SMART_DD in item.stats_by_algorithm

    md_out = tmp_path / "bench_table.md"
    proc = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "main.py"),
            "benchmark",
            "--count",
            str(FAST_COUNT),
            "--duration",
            str(FAST_DURATION_S),
            "--seeds",
            "42",
            "--markdown-out",
            str(md_out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == CLI_EXIT_OK, proc.stderr
    assert md_out.is_file()
    content = md_out.read_text(encoding=CSV_ENCODING)
    assert "Overall Macro-Average" in content
    assert "Ariel Tower" in content
