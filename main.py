"""Unified CLI entry point for the Smart Elevator Allocation System."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from src.constants import (
    CLI_EXIT_ERROR,
    CLI_EXIT_OK,
    DEFAULT_REQUEST_COUNT,
    DEFAULT_SIMULATION_DURATION_S,
    EXAMPLE_CONFIG_PATH,
    PROFILE_MIXED,
    VALID_TRAFFIC_PROFILES,
)
from src.generator import RequestGenerator, TrafficProfile
from src.validation import ContractValidationError, ContractValidator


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
