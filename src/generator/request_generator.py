"""Deterministic request auto-generator and requests.csv reader/writer."""

from __future__ import annotations

import csv
import math
import random
from pathlib import Path
from typing import Optional

from src.constants import (
    CSV_DELIMITER,
    CSV_ENCODING,
    CSV_LINE_TERMINATOR,
    CSV_NEWLINE,
    CSV_TIME_DECIMAL_PLACES,
    DEFAULT_REQUEST_COUNT,
    DEFAULT_SIMULATION_DURATION_S,
    FIRST_REQUEST_INDEX,
    MIN_REQUEST_COUNT,
    MIN_VALID_TIME_S,
    REQUESTS_CSV_HEADERS,
    REQUEST_ID_PREFIX,
)
from src.generator.profiles import (
    TrafficProfile,
    resolve_lobby_floor,
    sample_arrival_time,
    sample_trip_pair,
)
from src.models import Request, SimulationConfig
from src.models.floor_set import is_strict_int
from src.validation import ContractValidator


class RequestGenerator:
    """
    Deterministic seeded generator producing CONTRACT.md-compliant passenger
    requests (requests.csv) strictly respecting elevator floor subsets and
    BuildingMetadata.

    Input:
        config (SimulationConfig): Validated SimulationConfig defining building & elevators.
        seed (Optional[int]): Optional RNG seed override; defaults to config.seed.
    Output:
        RequestGenerator: Configured deterministic generator instance.
    """

    def __init__(
        self,
        config: SimulationConfig,
        seed: Optional[int] = None,
    ) -> None:
        """
        Precompute all co-servable (src, dst) pairs and initialize generator seed.

        Input:
            config (SimulationConfig): Validated SimulationConfig.
            seed (Optional[int]): Optional deterministic seed (defaults to config.seed).
        Output:
            None: Raises ValueError if no single elevator serves at least 2 floors.
        """
        self._config: SimulationConfig = config
        resolved_seed = config.seed if seed is None else seed
        if not is_strict_int(resolved_seed):
            raise ValueError(f"RequestGenerator seed must be a strict integer, got {resolved_seed!r}.")
        self._seed: int = resolved_seed
        self._lobby_floor: int = resolve_lobby_floor(config.building)
        metadata = config.building.metadata
        self._building_type: Optional[str] = metadata.building_type if metadata is not None else None

        pair_set = {
            (src, dst)
            for elevator in config.building.elevators
            for src in elevator.floors.sorted_floors()
            for dst in elevator.floors.sorted_floors()
            if src != dst
        }
        if not pair_set:
            raise ValueError(
                "Building has no valid co-servable (src, dst) floor pairs "
                "(at least one elevator must serve 2 or more distinct floors)."
            )

        lobby = self._lobby_floor
        self._all_pairs: tuple[tuple[int, int], ...] = tuple(sorted(pair_set))
        self._from_lobby_pairs = tuple((s, d) for s, d in self._all_pairs if s == lobby)
        self._up_from_lobby_pairs = tuple((s, d) for s, d in self._from_lobby_pairs if d > lobby)
        self._to_lobby_pairs = tuple((s, d) for s, d in self._all_pairs if d == lobby)
        self._down_to_lobby_pairs = tuple((s, d) for s, d in self._to_lobby_pairs if s > lobby)
        self._interfloor_pairs = tuple(
            (s, d) for s, d in self._all_pairs if s != lobby and d != lobby
        )

    @property
    def seed(self) -> int:
        """
        Return the deterministic integer seed used by this generator.

        Input:
            None.
        Output:
            int: Active RNG seed.
        """
        return self._seed

    @property
    def co_servable_pairs(self) -> tuple[tuple[int, int], ...]:
        """
        Return all valid (src, dst) floor pairs served by at least one elevator.

        Input:
            None.
        Output:
            tuple[tuple[int, int], ...]: Sorted tuple of co-servable floor pairs.
        """
        return self._all_pairs

    def generate(
        self,
        count: int = DEFAULT_REQUEST_COUNT,
        duration_s: float = DEFAULT_SIMULATION_DURATION_S,
        profile: TrafficProfile = TrafficProfile.MIXED,
    ) -> list[Request]:
        """
        Generate a deterministic, chronologically ordered list of Requests
        strictly sorted by (time_s, request_id) ascending per CONTRACT.md Section 11.

        Input:
            count (int): Number of requests to generate (>= 1).
            duration_s (float): Time window in seconds over which requests arrive (>= 0).
            profile (TrafficProfile): Traffic distribution profile.
        Output:
            list[Request]: Sorted list of contract-valid Request objects.
        """
        if not is_strict_int(count) or count < MIN_REQUEST_COUNT:
            raise ValueError(
                f"Request count must be a strict integer >= {MIN_REQUEST_COUNT}, got {count!r}."
            )
        if (
            isinstance(duration_s, bool)
            or not isinstance(duration_s, (int, float))
            or not math.isfinite(duration_s)
            or duration_s < MIN_VALID_TIME_S
        ):
            raise ValueError(
                f"Simulation duration_s must be finite and >= {MIN_VALID_TIME_S}, got {duration_s}."
            )

        rng = random.Random(self._seed)
        raw_events = sorted(
            (
                round(sample_arrival_time(rng, duration_s, profile), CSV_TIME_DECIMAL_PLACES),
                *sample_trip_pair(
                    rng=rng,
                    all_pairs=self._all_pairs,
                    from_lobby_pairs=self._from_lobby_pairs,
                    to_lobby_pairs=self._to_lobby_pairs,
                    interfloor_pairs=self._interfloor_pairs,
                    profile=profile,
                    building_type=self._building_type,
                    up_from_lobby_pairs=self._up_from_lobby_pairs,
                    down_to_lobby_pairs=self._down_to_lobby_pairs,
                ),
            )
            for _ in range(count)
        )
        requests = [
            Request(request_id=f"{REQUEST_ID_PREFIX}{idx}", time_s=time_s, src=src, dst=dst)
            for idx, (time_s, src, dst) in enumerate(raw_events, start=FIRST_REQUEST_INDEX)
        ]
        requests.sort(key=lambda req: (req.time_s, req.request_id))
        return requests

    @staticmethod
    def write_requests_csv(requests: list[Request], path: Path) -> None:
        """
        Write Requests to a UTF-8 requests.csv file matching CONTRACT.md Section 11.

        Input:
            requests (list[Request]): List of Request objects to serialize.
            path (Path): Target output CSV file path (parent directories auto-created).
        Output:
            None: Writes requests.csv sorted by (time_s, request_id) to disk.
        """
        ordered = sorted(
            requests,
            key=lambda req: (
                round(req.time_s, CSV_TIME_DECIMAL_PLACES),
                req.request_id,
            ),
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding=CSV_ENCODING, newline=CSV_NEWLINE) as csv_file:
            writer = csv.writer(
                csv_file,
                delimiter=CSV_DELIMITER,
                lineterminator=CSV_LINE_TERMINATOR,
            )
            writer.writerow(REQUESTS_CSV_HEADERS)
            for req in ordered:
                writer.writerow(req.to_csv_row())

    @staticmethod
    def read_requests_csv(
        path: Path,
        config: SimulationConfig,
        validator: Optional[ContractValidator] = None,
    ) -> list[Request]:
        """
        Read and strictly validate a requests.csv file against CONTRACT.md.

        Input:
            path (Path): Source requests.csv file path.
            config (SimulationConfig): Active building configuration for Rule #6 checks.
            validator (Optional[ContractValidator]): Optional reusable ContractValidator.
        Output:
            list[Request]: Ordered list of validated Request objects.
        """
        active_validator = validator or ContractValidator()
        return active_validator.validate_requests_csv(path, config)
