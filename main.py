"""Unified CLI entry point for the Smart Elevator Allocation System."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from src.algorithms import AlgorithmFactory
from src.constants import (
    ALGO_SMART_DD,
    BENCHMARK_DEFAULT_DURATION_S,
    BENCHMARK_DEFAULT_REQUEST_COUNT,
    BENCHMARK_DEFAULT_SEEDS,
    CLI_EXIT_ERROR,
    CLI_EXIT_OK,
    CSV_DELIMITER,
    CSV_ENCODING,
    DEFAULT_REQUEST_COUNT,
    DEFAULT_SIMULATION_DURATION_S,
    ESP32_MOCK_DEFAULT_HOST,
    ESP32_MOCK_DEFAULT_PORT,
    EXAMPLE_CONFIG_PATH,
    MAX_TCP_PORT,
    MIN_TCP_PORT,
    PROFILE_MIXED,
    VALID_TRAFFIC_PROFILES,
    WEB_DEFAULT_HOST,
    WEB_DEFAULT_PORT,
)
from src.generator import RequestGenerator, TrafficProfile
from src.simulator import BenchmarkRunner, SimulationEngine
from src.validation import ContractValidationError, ContractValidator


def _validate_tcp_port(port: int) -> None:
    """
    Ensure a CLI TCP port argument lies within valid range [1, 65535].

    Input:
        port (int): Candidate TCP port number.
    Output:
        None: Raises ValueError if out of range.
    """
    if port < MIN_TCP_PORT or port > MAX_TCP_PORT:
        raise ValueError(
            f"TCP port must be between {MIN_TCP_PORT} and {MAX_TCP_PORT}, got {port}."
        )


def _handle_generate(args: argparse.Namespace) -> int:
    """
    Execute the 'generate' CLI subcommand to produce a deterministic requests.csv.

    Input:
        args (argparse.Namespace): Parsed CLI arguments for generate.
    Output:
        int: Process exit code (CLI_EXIT_OK on success, CLI_EXIT_ERROR on failure).
    """
    validator = ContractValidator()
    config = validator.validate_config_file(Path(args.config))
    generator = RequestGenerator(config=config, seed=args.seed)
    profile = TrafficProfile(args.profile)

    requests = generator.generate(
        count=args.count,
        duration_s=args.duration,
        profile=profile,
    )
    output_path = Path(args.output)
    RequestGenerator.write_requests_csv(requests, output_path)
    validator.validate_requests_csv(output_path, config)

    print(
        f"Generated {len(requests)} requests ({profile.value}, seed={generator.seed}) "
        f"-> {output_path}"
    )
    return CLI_EXIT_OK


def _handle_simulate(args: argparse.Namespace) -> int:
    """
    Execute the 'simulate' CLI subcommand to run the discrete-event simulator
    and export a strictly validated CONTRACT.md Section-12 output.csv.

    Input:
        args (argparse.Namespace): Parsed CLI arguments for simulate.
    Output:
        int: Process exit code (CLI_EXIT_OK on success, CLI_EXIT_ERROR on failure).
    """
    validator = ContractValidator()
    config = validator.validate_config_file(Path(args.config))
    requests = validator.validate_requests_csv(Path(args.requests), config)

    allocator = AlgorithmFactory.create(args.algorithm, esp32_url=args.esp32_url)
    try:
        result = SimulationEngine(
            config=config, allocator=allocator, validator=validator
        ).run(requests)
    finally:
        allocator.close()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(result.output_csv_text, encoding=CSV_ENCODING)
    validator.validate_output_csv(output_path, config=config)

    summary = result.summary
    print(
        f"Simulated {summary.completed_requests}/{summary.total_requests} requests "
        f"[{summary.algorithm_name}] -> {output_path}"
    )
    print(
        f"KPIs | Avg Total: {summary.avg_total_time_s:.2f}s | "
        f"Avg Wait: {summary.avg_waiting_time_s:.2f}s | "
        f"Avg Ride: {summary.avg_ride_time_s:.2f}s | "
        f"Median Total: {summary.median_total_time_s:.2f}s | "
        f"P95 Total: {summary.p95_total_time_s:.2f}s | "
        f"Max Total: {summary.max_total_time_s:.2f}s | "
        f"Overflow Retries: {summary.overflow_requeues}"
    )
    return CLI_EXIT_OK


def _handle_web(args: argparse.Namespace) -> int:
    """
    Launch the FastAPI interactive Web GUI server using Uvicorn.

    Input:
        args (argparse.Namespace): Parsed CLI arguments (host, port).
    Output:
        int: Process exit code (CLI_EXIT_OK upon clean server shutdown).
    """
    _validate_tcp_port(args.port)
    import uvicorn

    from src.web import create_app

    print(
        f"Starting Smart Elevator Web GUI at http://{args.host}:{args.port} "
        "(Ctrl+C to stop)"
    )
    uvicorn.run(create_app(), host=args.host, port=args.port)
    return CLI_EXIT_OK


def _handle_esp32_mock(args: argparse.Namespace) -> int:
    """
    Launch the local Python ESP32 Mock/Loopback HTTP server for hardware-free
    testing of the WiFi HTTP/JSON allocation protocol.

    Input:
        args (argparse.Namespace): Parsed CLI arguments (host, port).
    Output:
        int: Process exit code (CLI_EXIT_OK upon clean shutdown).
    """
    _validate_tcp_port(args.port)
    import uvicorn

    from src.esp32 import create_esp32_mock_app

    print(
        f"Starting ESP32 Mock/Loopback HTTP server at http://{args.host}:{args.port} "
        "(Ctrl+C to stop)"
    )
    uvicorn.run(create_esp32_mock_app(), host=args.host, port=args.port)
    return CLI_EXIT_OK


def _handle_benchmark(args: argparse.Namespace) -> int:
    """
    Execute the reproducible multi-building, multi-seed benchmark suite
    comparing FCFS, SCAN, and Smart Destination Dispatch.

    Input:
        args (argparse.Namespace): Parsed CLI arguments (count, duration, seeds, markdown_out).
    Output:
        int: Process exit code (CLI_EXIT_OK on success).
    """
    seeds = tuple(
        int(tok.strip())
        for tok in args.seeds.split(CSV_DELIMITER)
        if tok.strip()
    )
    runner = BenchmarkRunner(
        seeds=seeds, request_count=args.count, duration_s=args.duration
    )
    table = BenchmarkRunner.format_markdown_table(runner.run_all())
    print(table)

    if args.markdown_out:
        out_path = Path(args.markdown_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(table + "\n", encoding=CSV_ENCODING)
        print(f"\nSaved benchmark table -> {out_path}")
    return CLI_EXIT_OK


def _add_generate_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """
    Register the 'generate' subcommand parser and its flags.

    Input:
        subparsers (argparse._SubParsersAction): Parent CLI subparsers registry.
    Output:
        None.
    """
    gen = subparsers.add_parser(
        "generate",
        help="Generate a deterministic CONTRACT.md-compliant requests.csv file.",
    )
    gen.add_argument("--config", type=str, default=str(EXAMPLE_CONFIG_PATH))
    gen.add_argument("--output", type=str, required=True)
    gen.add_argument("--count", type=int, default=DEFAULT_REQUEST_COUNT)
    gen.add_argument("--duration", type=float, default=DEFAULT_SIMULATION_DURATION_S)
    gen.add_argument(
        "--profile",
        type=str,
        choices=sorted(VALID_TRAFFIC_PROFILES),
        default=PROFILE_MIXED,
    )
    gen.add_argument("--seed", type=int, default=None)
    gen.set_defaults(handler=_handle_generate)


def _add_simulate_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """
    Register the 'simulate' subcommand parser and its flags.

    Input:
        subparsers (argparse._SubParsersAction): Parent CLI subparsers registry.
    Output:
        None.
    """
    sim = subparsers.add_parser(
        "simulate",
        help="Run the discrete-event elevator simulator and export output.csv.",
    )
    sim.add_argument("--config", type=str, default=str(EXAMPLE_CONFIG_PATH))
    sim.add_argument("--requests", type=str, required=True)
    sim.add_argument("--output", type=str, required=True)
    sim.add_argument(
        "--algorithm",
        type=str,
        choices=list(AlgorithmFactory.list_available()),
        default=ALGO_SMART_DD,
    )
    sim.add_argument("--esp32-url", type=str, default=None)
    sim.set_defaults(handler=_handle_simulate)


def _add_server_and_bench_parsers(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """
    Register the 'web', 'esp32-mock', and 'benchmark' subcommand parsers.

    Input:
        subparsers (argparse._SubParsersAction): Parent CLI subparsers registry.
    Output:
        None.
    """
    web = subparsers.add_parser(
        "web",
        help="Launch the interactive 60 FPS Web Visualization GUI & Algorithm Race server.",
    )
    web.add_argument("--host", type=str, default=WEB_DEFAULT_HOST)
    web.add_argument("--port", type=int, default=WEB_DEFAULT_PORT)
    web.set_defaults(handler=_handle_web)

    mock = subparsers.add_parser(
        "esp32-mock",
        help="Run the local ESP32 loopback HTTP server for PC-only protocol testing.",
    )
    mock.add_argument("--host", type=str, default=ESP32_MOCK_DEFAULT_HOST)
    mock.add_argument("--port", type=int, default=ESP32_MOCK_DEFAULT_PORT)
    mock.set_defaults(handler=_handle_esp32_mock)

    bench = subparsers.add_parser(
        "benchmark",
        help="Run multi-building, multi-seed comparative benchmarks (FCFS vs SCAN vs Smart DD).",
    )
    bench.add_argument("--count", type=int, default=BENCHMARK_DEFAULT_REQUEST_COUNT)
    bench.add_argument("--duration", type=float, default=BENCHMARK_DEFAULT_DURATION_S)
    bench.add_argument(
        "--seeds",
        type=str,
        default=CSV_DELIMITER.join(str(s) for s in BENCHMARK_DEFAULT_SEEDS),
    )
    bench.add_argument("--markdown-out", type=str, default=None)
    bench.set_defaults(handler=_handle_benchmark)


def build_parser() -> argparse.ArgumentParser:
    """
    Build the top-level ArgumentParser with all active CLI subcommands.

    Input:
        None.
    Output:
        argparse.ArgumentParser: Configured CLI argument parser.
    """
    parser = argparse.ArgumentParser(
        prog="smart-elevator-system",
        description="Smart Elevator Allocation System CLI",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    _add_generate_parser(subparsers)
    _add_simulate_parser(subparsers)
    _add_server_and_bench_parsers(subparsers)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """
    Parse CLI arguments and dispatch to the selected subcommand handler.

    Input:
        argv (Optional[list[str]]): Optional argument list (defaults to sys.argv[1:]).
    Output:
        int: Process exit code.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except KeyboardInterrupt:
        print("\nInterrupted by user.", file=sys.stderr)
        return CLI_EXIT_OK
    except (ContractValidationError, ValueError, RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return CLI_EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
