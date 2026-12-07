"""Integration and CLI tests for FCFSAlgorithm and SCANAlgorithm inside SimulationEngine."""

import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest

from src.algorithms import AlgorithmFactory
from src.constants import (
    ALGO_FCFS,
    ALGO_SCAN,
    CLI_EXIT_OK,
    CSV_ENCODING,
    EXAMPLE_CONFIG_PATH,
    PROJECT_ROOT,
)
from src.generator import RequestGenerator, TrafficProfile
from src.simulator import SimulationEngine
from src.validation import ContractValidator

SIM_REQUEST_COUNT: Final[int] = 40
SIM_DURATION_S: Final[float] = 240.0
CLI_REQUEST_COUNT: Final[int] = 20
CLI_DURATION_S: Final[float] = 120.0
EVENTS_PER_REQUEST: Final[int] = 3


@pytest.mark.integration
@pytest.mark.parametrize("algo_name", [ALGO_FCFS, ALGO_SCAN])
@pytest.mark.parametrize(
    "profile",
    [
        TrafficProfile.MORNING_UP_PEAK,
        TrafficProfile.EVENING_DOWN_PEAK,
        TrafficProfile.MIXED,
        TrafficProfile.STRESS_TEST,
    ],
)
def test_baselines_complete_all_requests_and_export_valid_output_csv(
    algo_name: str,
    profile: TrafficProfile,
    tmp_path: Path,
) -> None:
    """
    Verify FCFS and SCAN complete 100% of requests on Ariel Tower across all 4
    traffic profiles and export strictly contract-valid output.csv files.

    Input:
        algo_name (str): Baseline algorithm name ('fcfs' or 'scan').
        profile (TrafficProfile): Traffic generation profile.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if simulation or contract validation fails.
    """
    validator = ContractValidator()
    config = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    requests = RequestGenerator(config).generate(
        count=SIM_REQUEST_COUNT,
        duration_s=SIM_DURATION_S,
        profile=profile,
    )

    algo = AlgorithmFactory.create(algo_name)
    result = SimulationEngine(config, algo, validator).run(requests)

    assert result.summary.algorithm_name == algo_name
    assert result.summary.completed_requests == SIM_REQUEST_COUNT
    assert result.summary.avg_total_time_s > 0.0
    assert result.summary.avg_total_time_s == pytest.approx(
        result.summary.avg_waiting_time_s + result.summary.avg_ride_time_s
    )

    out_csv = tmp_path / f"{algo_name}_{profile.value}.csv"
    out_csv.write_text(result.output_csv_text, encoding=CSV_ENCODING)
    validated_rows = validator.validate_output_csv(out_csv, config)
    assert len(validated_rows) >= SIM_REQUEST_COUNT * EVENTS_PER_REQUEST


@pytest.mark.e2e
@pytest.mark.parametrize("algo_name", [ALGO_FCFS, ALGO_SCAN])
def test_cli_simulate_with_fcfs_and_scan_end_to_end(
    algo_name: str,
    tmp_path: Path,
) -> None:
    """
    Verify 'python main.py simulate --algorithm fcfs|scan' runs cleanly and
    produces contract-validated output.csv.

    Input:
        algo_name (str): Baseline algorithm identifier.
        tmp_path (Path): Pytest temporary directory.
    Output:
        None: Raises AssertionError if CLI run or output validation fails.
    """
    req_csv = tmp_path / "requests.csv"
    out_csv = tmp_path / f"output_{algo_name}.csv"

    gen_proc = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "main.py"),
            "generate",
            "--config",
            str(EXAMPLE_CONFIG_PATH),
            "--output",
            str(req_csv),
            "--count",
            str(CLI_REQUEST_COUNT),
            "--duration",
            str(CLI_DURATION_S),
            "--profile",
            TrafficProfile.MORNING_UP_PEAK.value,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert gen_proc.returncode == CLI_EXIT_OK, gen_proc.stderr

    sim_proc = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "main.py"),
            "simulate",
            "--config",
            str(EXAMPLE_CONFIG_PATH),
            "--requests",
            str(req_csv),
            "--output",
            str(out_csv),
            "--algorithm",
            algo_name,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert sim_proc.returncode == CLI_EXIT_OK, sim_proc.stderr
    assert f"[{algo_name}]" in sim_proc.stdout

    validator = ContractValidator()
    config = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    validated = validator.validate_output_csv(out_csv, config)
    assert len(validated) >= CLI_REQUEST_COUNT * EVENTS_PER_REQUEST
