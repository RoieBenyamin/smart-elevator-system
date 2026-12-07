"""FloorSet domain model supporting range and explicit-array representations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from src.constants import MIN_FLOOR_ITEMS, RANGE_INCLUSIVE_OFFSET

FLOOR_RANGE_MIN_KEY: Final[str] = "min"
FLOOR_RANGE_MAX_KEY: Final[str] = "max"
FLOOR_RANGE_EXPECTED_KEYS: Final[frozenset[str]] = frozenset(
    {FLOOR_RANGE_MIN_KEY, FLOOR_RANGE_MAX_KEY}
)


def is_strict_int(value: Any) -> bool:
    """
    Check whether a value is an exact Python int and not a boolean.

    Input:
        value (Any): Candidate value to inspect.
    Output:
        bool: True if value is an integer and not a bool; False otherwise.
    """
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass(frozen=True)
class FloorSet:
    """
    Immutable set of integer floors defined either by an inclusive range or an
    explicit deduplicated list, strictly matching CONTRACT.md Section 3.

    Input:
        floors (frozenset[int]): Non-empty frozenset of serviceable floor numbers.
        is_range (bool): True if constructed from a {min, max} range object.
        min_floor (int): Lowest floor number in the set.
        max_floor (int): Highest floor number in the set.
    Output:
        FloorSet: Validated immutable FloorSet instance.
    """

    floors: frozenset[int]
    is_range: bool
    min_floor: int
    max_floor: int

    def __post_init__(self) -> None:
        """
        Validate internal invariants immediately upon FloorSet construction.

        Input:
            None.
        Output:
            None: Raises ValueError if floors is empty or bounds are inconsistent.
        """
        if len(self.floors) < MIN_FLOOR_ITEMS:
            raise ValueError("FloorSet must contain at least one floor.")
        if not all(is_strict_int(floor) for floor in self.floors):
            raise ValueError("All floors in FloorSet must be strict integers.")
        if self.max_floor < self.min_floor:
            raise ValueError(
                f"Invalid floor range: max ({self.max_floor}) < min ({self.min_floor})."
            )
        if min(self.floors) != self.min_floor or max(self.floors) != self.max_floor:
            raise ValueError(
                "FloorSet min_floor/max_floor must match the actual floor bounds."
            )

    @classmethod
    def from_raw(cls, raw: dict[str, Any] | list[Any]) -> FloorSet:
        """
        Parse a contract Floors representation (range dict or integer list).

        Input:
            raw (dict[str, Any] | list[Any]): Raw JSON value for Floors.
        Output:
            FloorSet: Validated FloorSet preserving original representation mode.
        """
        if isinstance(raw, dict):
            keys = set(raw.keys())
            if keys != FLOOR_RANGE_EXPECTED_KEYS:
                raise ValueError(
                    f"Range Floors must have exact keys {sorted(FLOOR_RANGE_EXPECTED_KEYS)}, "
                    f"got {sorted(keys)}."
                )
            min_val = raw[FLOOR_RANGE_MIN_KEY]
            max_val = raw[FLOOR_RANGE_MAX_KEY]
            if not is_strict_int(min_val) or not is_strict_int(max_val):
                raise ValueError("Floor range 'min' and 'max' must be strict integers.")
            if max_val < min_val:
                raise ValueError(
                    f"Section 13 Rule #4 violation: max ({max_val}) < min ({min_val})."
                )
            floor_values = frozenset(
                range(min_val, max_val + RANGE_INCLUSIVE_OFFSET)
            )
            return cls(
                floors=floor_values,
                is_range=True,
                min_floor=min_val,
                max_floor=max_val,
            )

        if isinstance(raw, list):
            if len(raw) < MIN_FLOOR_ITEMS:
                raise ValueError("Array Floors must contain at least one floor.")
            if not all(is_strict_int(item) for item in raw):
                raise ValueError("All entries in array Floors must be strict integers.")
            unique_floors = frozenset(raw)
            if len(unique_floors) != len(raw):
                raise ValueError("Array Floors must not contain duplicate floors.")
            return cls(
                floors=unique_floors,
                is_range=False,
                min_floor=min(unique_floors),
                max_floor=max(unique_floors),
            )

        raise ValueError(
            f"Floors must be a range dict or integer list, got {type(raw).__name__}."
        )

    def contains(self, floor: int) -> bool:
        """
        Determine whether the given integer floor belongs to this FloorSet.

        Input:
            floor (int): Candidate floor number.
        Output:
            bool: True if floor is a strict int contained in this FloorSet.
        """
        return is_strict_int(floor) and floor in self.floors

    def is_subset_of(self, other: FloorSet) -> bool:
        """
        Check whether every floor in this FloorSet exists in another FloorSet.

        Input:
            other (FloorSet): Superset candidate (typically building floors).
        Output:
            bool: True if self.floors is a subset of other.floors.
        """
        return self.floors.issubset(other.floors)

    def sorted_floors(self) -> tuple[int, ...]:
        """
        Return all floors in ascending numerical order.

        Input:
            None.
        Output:
            tuple[int, ...]: Sorted tuple of integer floors.
        """
        return tuple(sorted(self.floors))

    def to_contract_raw(self) -> dict[str, int] | list[int]:
        """
        Serialize this FloorSet back to its exact CONTRACT.md JSON format.

        Input:
            None.
        Output:
            dict[str, int] | list[int]: Range object if is_range else sorted list.
        """
        if self.is_range:
            return {
                FLOOR_RANGE_MIN_KEY: self.min_floor,
                FLOOR_RANGE_MAX_KEY: self.max_floor,
            }
        return list(self.sorted_floors())

    def __len__(self) -> int:
        """
        Return the total number of distinct floors in this FloorSet.

        Input:
            None.
        Output:
            int: Cardinality of self.floors.
        """
        return len(self.floors)

    def __contains__(self, floor: object) -> bool:
        """
        Support Python 'in' membership checks against integer floor values.

        Input:
            floor (object): Candidate floor to check.
        Output:
            bool: True if floor is a strict integer in this FloorSet.
        """
        return is_strict_int(floor) and floor in self.floors
