"""Unified CLI entry point for the Smart Elevator Allocation System."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from src.algorithms import AlgorithmFactory
from src.constants import (
    ALGO_SMART_DD,
    CLI_EXIT_ERROR,
    CLI_EXIT_OK,
    CSV_ENCODING,
    DEFAULT_REQUEST_COUNT,
    DEFAULT_SIMULATION_DURATION_S,
    ESP32_MOCK_DEFAULT_HOST,
    ESP32_MOCK_DEFAULT_PORT,
    EXAMPLE_CONFIG_PATH,
    PROFILE_MIXED,
    VALID_TRAFFIC_PROFILES,
    WEB_DEFAULT_HOST,
    WEB_DEFAULT_PORT,
)
from src.esp32 import create_esp32_mock_app
from src.generator import RequestGenerator, TrafficProfile
from src.simulator import SimulationEngine
from src.validation import ContractValidationError, ContractValidator
from src.web import create_app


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
    # Re-validate written CSV to guarantee 100% Section-11/Section-13 compliance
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

    allocator = AlgorithmFactory.create(
        args.algorithm,
        esp32_url=getattr(args, "esp32_url", None),
    )
    engine = SimulationEngine(
        config=config,
        allocator=allocator,
        validator=validator,
    )
    result = engine.run(requests)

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
        f"P95 Total: {summary.p95_total_time_s:.2f}s | "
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
    import uvicorn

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
    import uvicorn

    print(
        f"Starting ESP32 Mock/Loopback HTTP server at http://{args.host}:{args.port} "
        "(Ctrl+C to stop)"
    )
    uvicorn.run(create_esp32_mock_app(), host=args.host, port=args.port)
    return CLI_EXIT_OK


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

    gen_parser = subparsers.add_parser(
        "generate",
        help="Generate a deterministic CONTRACT.md-compliant requests.csv file.",
    )
    gen_parser.add_argument(
        "--config",
        type=str,
        default=str(EXAMPLE_CONFIG_PATH),
        help="Path to SimulationConfig JSON file.",
    )
    gen_parser.add_argument(
        "--output",
        type=str,
        required=True,
        help="Destination path for generated requests.csv.",
    )
    gen_parser.add_argument(
        "--count",
        type=int,
        default=DEFAULT_REQUEST_COUNT,
        help="Number of requests to generate.",
    )
    gen_parser.add_argument(
        "--duration",
        type=float,
        default=DEFAULT_SIMULATION_DURATION_S,
        help="Time span in seconds over which requests arrive.",
    )
    gen_parser.add_argument(
        "--profile",
        type=str,
        choices=sorted(VALID_TRAFFIC_PROFILES),
        default=PROFILE_MIXED,
        help="Traffic distribution profile.",
    )
    gen_parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional seed override (defaults to config.json seed).",
    )
    gen_parser.set_defaults(handler=_handle_generate)

    sim_parser = subparsers.add_parser(
        "simulate",
        help="Run the discrete-event elevator simulator and export output.csv.",
    )
    sim_parser.add_argument(
        "--config",
        type=str,
        default=str(EXAMPLE_CONFIG_PATH),
        help="Path to SimulationConfig JSON file.",
    )
    sim_parser.add_argument(
        "--requests",
        type=str,
        required=True,
        help="Path to input requests.csv file.",
    )
    sim_parser.add_argument(
        "--output",
        type=str,
        required=True,
        help="Destination path for output.csv.",
    )
    sim_parser.add_argument(
        "--algorithm",
        type=str,
        choices=list(AlgorithmFactory.list_available()),
        default=ALGO_SMART_DD,
        help="Allocation algorithm to run.",
    )
    sim_parser.add_argument(
        "--esp32-url",
        type=str,
        default=None,
        help="Base HTTP URL of ESP32 controller (required when --algorithm esp32).",
    )
    sim_parser.set_defaults(handler=_handle_simulate)

    web_parser = subparsers.add_parser(
        "web",
        help="Launch the interactive 60 FPS Web Visualization GUI & Algorithm Race server.",
    )
    web_parser.add_argument(
        "--host",
        type=str,
        default=WEB_DEFAULT_HOST,
        help="Bind host address.",
    )
    web_parser.add_argument(
        "--port",
        type=int,
        default=WEB_DEFAULT_PORT,
        help="Bind TCP port.",
    )
    web_parser.set_defaults(handler=_handle_web)

    mock_parser = subparsers.add_parser(
        "esp32-mock",
        help="Run the local ESP32 loopback HTTP server for PC-only protocol testing.",
    )
    mock_parser.add_argument(
        "--host",
        type=str,
        default=ESP32_MOCK_DEFAULT_HOST,
        help="Bind host address.",
    )
    mock_parser.add_argument(
        "--port",
        type=int,
        default=ESP32_MOCK_DEFAULT_PORT,
        help="Bind TCP port.",
    )
    mock_parser.set_defaults(handler=_handle_esp32_mock)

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
    except (ContractValidationError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return CLI_EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
