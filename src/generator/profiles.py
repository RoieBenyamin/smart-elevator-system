"""Traffic profile definitions and deterministic floor/time sampling helpers."""

from __future__ import annotations

import random
from enum import Enum
from typing import Final, Optional

from src.constants import (
    BUILDING_TYPE_HOSPITAL,
    BUILDING_TYPE_HOTEL,
    BUILDING_TYPE_MIXED,
    BUILDING_TYPE_RESIDENTIAL,
    DEFAULT_GROUND_FLOOR,
    EVENING_PEAK_LOBBY_DEST_PROB,
    HALF_FACTOR,
    MAX_UNIT_FRACTION,
    MIN_UNIT_FRACTION,
    MIN_VALID_TIME_S,
    MIXED_LOBBY_ORIGIN_SPLIT,
    MIXED_LOBBY_TRIP_PROB,
    MORNING_PEAK_LOBBY_ORIGIN_PROB,
    PEAK_BETA_SHAPE_HIGH,
    PEAK_BETA_SHAPE_LOW,
    PROFILE_EVENING_DOWN_PEAK,
    PROFILE_MIXED,
    PROFILE_MORNING_UP_PEAK,
    PROFILE_STRESS_TEST,
    STRESS_BURST_CENTERS,
    STRESS_BURST_PROB,
    STRESS_BURST_WINDOW_FRACTION,
    STRESS_LOBBY_TRIP_PROB,
)
from src.models import BuildingConfig

HOSPITAL_INTERFLOOR_LOBBY_PROB: Final[float] = 0.25
HOTEL_MIXED_LOBBY_PROB: Final[float] = 0.55
MIXED_BUILDING_LOBBY_PROB: Final[float] = 0.45


class TrafficProfile(str, Enum):
    """
    Supported synthetic traffic profiles for deterministic request generation.

    Input:
        value (str): Canonical profile name matching src/constants.py.
    Output:
        TrafficProfile: Enum member representing the selected traffic pattern.
    """

    MORNING_UP_PEAK = PROFILE_MORNING_UP_PEAK
    EVENING_DOWN_PEAK = PROFILE_EVENING_DOWN_PEAK
    MIXED = PROFILE_MIXED
    STRESS_TEST = PROFILE_STRESS_TEST


def resolve_lobby_floor(building: BuildingConfig) -> int:
    """
    Determine the effective lobby floor from BuildingMetadata or building bounds.

    Input:
        building (BuildingConfig): Validated building configuration.
    Output:
        int: Lobby floor number guaranteed to exist inside building.floors.
    """
    if (
        building.metadata is not None
        and building.metadata.lobby_floor is not None
    ):
        return building.metadata.lobby_floor
    if building.floors.contains(DEFAULT_GROUND_FLOOR):
        return DEFAULT_GROUND_FLOOR
    return building.floors.min_floor


def sample_arrival_time(
    rng: random.Random,
    duration_s: float,
    profile: TrafficProfile,
) -> float:
    """
    Sample a deterministic request arrival timestamp within [0, duration_s]
    according to the active traffic profile.

    Input:
        rng (random.Random): Isolated seeded RNG instance.
        duration_s (float): Total generation time horizon in seconds (>= 0).
        profile (TrafficProfile): Active traffic profile.
    Output:
        float: Sampled arrival timestamp clamped to [0.0, duration_s].
    """
    if duration_s <= MIN_VALID_TIME_S:
        return MIN_VALID_TIME_S

    if profile == TrafficProfile.MORNING_UP_PEAK:
        fraction = rng.betavariate(PEAK_BETA_SHAPE_LOW, PEAK_BETA_SHAPE_HIGH)
        return fraction * duration_s

    if profile == TrafficProfile.EVENING_DOWN_PEAK:
        fraction = rng.betavariate(PEAK_BETA_SHAPE_HIGH, PEAK_BETA_SHAPE_LOW)
        return fraction * duration_s

    if profile == TrafficProfile.STRESS_TEST:
        if rng.random() < STRESS_BURST_PROB:
            center_fraction = rng.choice(STRESS_BURST_CENTERS)
            half_window = STRESS_BURST_WINDOW_FRACTION * HALF_FACTOR
            raw_fraction = rng.uniform(
                center_fraction - half_window,
                center_fraction + half_window,
            )
            clamped = max(MIN_UNIT_FRACTION, min(MAX_UNIT_FRACTION, raw_fraction))
            return clamped * duration_s
        return rng.uniform(MIN_VALID_TIME_S, duration_s)

    return rng.uniform(MIN_VALID_TIME_S, duration_s)


def _resolve_mixed_lobby_prob(building_type: Optional[str]) -> float:
    """
    Return the lobby-trip probability for MIXED traffic tailored to building_type.

    Input:
        building_type (Optional[str]): Optional BuildingMetadata.building_type hint.
    Output:
        float: Probability in [0, 1] that a MIXED trip starts or ends at the lobby.
    """
    if building_type == BUILDING_TYPE_HOSPITAL:
        return HOSPITAL_INTERFLOOR_LOBBY_PROB
    if building_type == BUILDING_TYPE_HOTEL:
        return HOTEL_MIXED_LOBBY_PROB
    if building_type == BUILDING_TYPE_MIXED:
        return MIXED_BUILDING_LOBBY_PROB
    return MIXED_LOBBY_TRIP_PROB


def _pick_lobby_pair(
    rng: random.Random,
    from_lobby_pairs: tuple[tuple[int, int], ...],
    to_lobby_pairs: tuple[tuple[int, int], ...],
) -> Optional[tuple[int, int]]:
    """
    Choose a lobby-bound or lobby-originating pair according to MIXED_LOBBY_ORIGIN_SPLIT.

    Input:
        rng (random.Random): Isolated seeded RNG instance.
        from_lobby_pairs (tuple[tuple[int, int], ...]): Co-servable pairs starting at lobby.
        to_lobby_pairs (tuple[tuple[int, int], ...]): Co-servable pairs ending at lobby.
    Output:
        Optional[tuple[int, int]]: Selected lobby pair, or None if neither pool exists.
    """
    if rng.random() < MIXED_LOBBY_ORIGIN_SPLIT and from_lobby_pairs:
        return rng.choice(from_lobby_pairs)
    if to_lobby_pairs:
        return rng.choice(to_lobby_pairs)
    return rng.choice(from_lobby_pairs) if from_lobby_pairs else None


def sample_trip_pair(
    rng: random.Random,
    all_pairs: tuple[tuple[int, int], ...],
    from_lobby_pairs: tuple[tuple[int, int], ...],
    to_lobby_pairs: tuple[tuple[int, int], ...],
    interfloor_pairs: tuple[tuple[int, int], ...],
    profile: TrafficProfile,
    building_type: Optional[str],
    up_from_lobby_pairs: Optional[tuple[tuple[int, int], ...]] = None,
    down_to_lobby_pairs: Optional[tuple[tuple[int, int], ...]] = None,
) -> tuple[int, int]:
    """
    Select a guaranteed co-servable (src, dst) pair consistent with the chosen
    traffic profile and building type metadata.

    Input:
        rng (random.Random): Isolated seeded RNG instance.
        all_pairs (tuple[tuple[int, int], ...]): All valid co-servable (src, dst) pairs.
        from_lobby_pairs (tuple[tuple[int, int], ...]): Co-servable pairs starting at lobby.
        to_lobby_pairs (tuple[tuple[int, int], ...]): Co-servable pairs ending at lobby.
        interfloor_pairs (tuple[tuple[int, int], ...]): Co-servable non-lobby pairs.
        profile (TrafficProfile): Active traffic profile.
        building_type (Optional[str]): Optional BuildingMetadata.building_type hint.
        up_from_lobby_pairs (Optional[tuple[tuple[int, int], ...]]): Upward lobby departures.
        down_to_lobby_pairs (Optional[tuple[tuple[int, int], ...]]): Downward lobby arrivals.
    Output:
        tuple[int, int]: Selected co-servable (src, dst) pair with src != dst.
    """
    roll = rng.random()
    up_lobby = up_from_lobby_pairs or from_lobby_pairs
    down_lobby = down_to_lobby_pairs or to_lobby_pairs

    if profile in (TrafficProfile.MORNING_UP_PEAK, TrafficProfile.EVENING_DOWN_PEAK):
        is_morning = profile == TrafficProfile.MORNING_UP_PEAK
        is_residential = building_type == BUILDING_TYPE_RESIDENTIAL
        primary, fallback = (down_lobby, up_lobby) if (is_morning == is_residential) else (up_lobby, down_lobby)
        prob = MORNING_PEAK_LOBBY_ORIGIN_PROB if is_morning else EVENING_PEAK_LOBBY_DEST_PROB
        preferred = primary or fallback
        return rng.choice(preferred) if (preferred and roll < prob) else rng.choice(interfloor_pairs or all_pairs)

    if profile == TrafficProfile.STRESS_TEST:
        lobby_pairs = from_lobby_pairs + to_lobby_pairs
        return rng.choice(lobby_pairs) if (lobby_pairs and roll < STRESS_LOBBY_TRIP_PROB) else rng.choice(all_pairs)

    if roll < _resolve_mixed_lobby_prob(building_type):
        picked = _pick_lobby_pair(rng, from_lobby_pairs, to_lobby_pairs)
        if picked is not None:
            return picked
    return rng.choice(interfloor_pairs or all_pairs)
