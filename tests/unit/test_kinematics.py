"""Unit tests for exact trapezoidal and triangular elevator kinematics."""

import math
from typing import Final

import pytest

from src.models import is_strict_int
from src.physics import KinematicsEngine

V_MAX_E1: Final[float] = 0.8
ACCEL_E1: Final[float] = 0.3
DIST_ZERO: Final[float] = 0.0
DIST_TRIANGULAR: Final[float] = 1.0
DIST_TRAPEZOIDAL: Final[float] = 7.0
HALF: Final[float] = 0.5
TWO: Final[float] = 2.0
FLOOR_ZERO: Final[float] = 0.0
FLOOR_TEN: Final[float] = 10.0
MID_POS_UP: Final[float] = 4.0
NEAR_TARGET_TOO_CLOSE: Final[int] = 4
SAFE_TARGET_AHEAD: Final[int] = 8
BEHIND_TARGET: Final[int] = 2
NEGATIVE_VAL: Final[float] = -1.0
SMALL_TIME_STEP: Final[float] = 0.5
INITIAL_MOVING_SPEED: Final[float] = 0.6


@pytest.mark.unit
def test_critical_distance_and_trapezoidal_vs_triangular_exact() -> None:
    """
    Verify critical distance, zero distance, triangular profile, trapezoidal
    profile, and exact continuity at d == d_crit.

    Input:
        None.
    Output:
        None: Raises AssertionError if kinematic formulas deviate.
    """
    d_crit = KinematicsEngine.critical_distance(V_MAX_E1, ACCEL_E1)
    assert d_crit == pytest.approx((V_MAX_E1 * V_MAX_E1) / ACCEL_E1)

    assert KinematicsEngine.travel_time(DIST_ZERO, V_MAX_E1, ACCEL_E1) == pytest.approx(
        DIST_ZERO
    )

    t_tri = KinematicsEngine.travel_time(DIST_TRIANGULAR, V_MAX_E1, ACCEL_E1)
    assert t_tri == pytest.approx(TWO * math.sqrt(DIST_TRIANGULAR / ACCEL_E1))

    t_trap = KinematicsEngine.travel_time(DIST_TRAPEZOIDAL, V_MAX_E1, ACCEL_E1)
    assert t_trap == pytest.approx(
        (DIST_TRAPEZOIDAL / V_MAX_E1) + (V_MAX_E1 / ACCEL_E1)
    )

    # Exact continuity at boundary d == d_crit
    t_boundary = KinematicsEngine.travel_time(d_crit, V_MAX_E1, ACCEL_E1)
    t_boundary_tri = TWO * math.sqrt(d_crit / ACCEL_E1)
    t_boundary_trap = (d_crit / V_MAX_E1) + (V_MAX_E1 / ACCEL_E1)
    assert t_boundary == pytest.approx(t_boundary_tri)
    assert t_boundary == pytest.approx(t_boundary_trap)


@pytest.mark.unit
def test_braking_distance_and_can_stop_at_floor() -> None:
    """
    Verify minimum braking distance d_brake = v^2 / (2a) and directional
    stop-feasibility checks.

    Input:
        None.
    Output:
        None: Raises AssertionError if braking checks are inaccurate.
    """
    d_brake = KinematicsEngine.braking_distance(V_MAX_E1, ACCEL_E1)
    assert d_brake == pytest.approx((V_MAX_E1 * V_MAX_E1) / (TWO * ACCEL_E1))

    assert KinematicsEngine.can_stop_at_floor(
        current_pos=MID_POS_UP,
        target_floor=SAFE_TARGET_AHEAD,
        velocity=V_MAX_E1,
        acceleration=ACCEL_E1,
    )
    assert not KinematicsEngine.can_stop_at_floor(
        current_pos=MID_POS_UP,
        target_floor=BEHIND_TARGET,
        velocity=V_MAX_E1,
        acceleration=ACCEL_E1,
    )
    assert not KinematicsEngine.can_stop_at_floor(
        current_pos=MID_POS_UP + SMALL_TIME_STEP,
        target_floor=NEAR_TARGET_TOO_CLOSE + 1,
        velocity=V_MAX_E1,
        acceleration=ACCEL_E1,
    )


@pytest.mark.unit
def test_sample_motion_monotonicity_endpoints_and_integer_last_passed_floor() -> None:
    """
    Verify sample_motion starts at start_floor, ends cleanly at end_floor with
    zero velocity, moves monotonically, and always reports a strict int floor.

    Input:
        None.
    Output:
        None: Raises AssertionError if sampled kinematics are inconsistent.
    """
    t_total = KinematicsEngine.travel_time(FLOOR_TEN, V_MAX_E1, ACCEL_E1)
    start_sample = KinematicsEngine.sample_motion(
        FLOOR_ZERO, FLOOR_TEN, DIST_ZERO, V_MAX_E1, ACCEL_E1
    )
    mid_sample = KinematicsEngine.sample_motion(
        FLOOR_ZERO, FLOOR_TEN, t_total * HALF, V_MAX_E1, ACCEL_E1
    )
    end_sample = KinematicsEngine.sample_motion(
        FLOOR_ZERO, FLOOR_TEN, t_total, V_MAX_E1, ACCEL_E1
    )

    assert start_sample.position_floor == pytest.approx(FLOOR_ZERO)
    assert mid_sample.position_floor == pytest.approx(FLOOR_TEN * HALF)
    assert end_sample.position_floor == pytest.approx(FLOOR_TEN)
    assert end_sample.velocity_floors_per_s == pytest.approx(DIST_ZERO)

    # Check both upward and downward trips report strict int last_passed_floor
    down_mid = KinematicsEngine.sample_motion(
        FLOOR_TEN, FLOOR_ZERO, t_total * HALF, V_MAX_E1, ACCEL_E1
    )
    assert down_mid.position_floor == pytest.approx(FLOOR_TEN * HALF)
    assert down_mid.velocity_floors_per_s < DIST_ZERO
    assert is_strict_int(mid_sample.last_passed_floor)
    assert is_strict_int(down_mid.last_passed_floor)

    # Non-zero initial speed travel time and invalid parameter guards
    t_mid_vel = KinematicsEngine.travel_time_from_velocity(
        distance_floors=DIST_TRAPEZOIDAL,
        initial_speed=INITIAL_MOVING_SPEED,
        max_speed=V_MAX_E1,
        acceleration=ACCEL_E1,
    )
    assert t_mid_vel < t_total

    with pytest.raises(ValueError):
        KinematicsEngine.travel_time(NEGATIVE_VAL, V_MAX_E1, ACCEL_E1)
    with pytest.raises(ValueError):
        KinematicsEngine.travel_time(DIST_TRIANGULAR, DIST_ZERO, ACCEL_E1)
    with pytest.raises(ValueError):
        KinematicsEngine.travel_time_from_velocity(
            distance_floors=SMALL_TIME_STEP * HALF,
            initial_speed=V_MAX_E1,
            max_speed=V_MAX_E1,
            acceleration=ACCEL_E1,
        )


@pytest.mark.unit
def test_negative_basement_floors_and_finiteness_guards() -> None:
    """
    Verify kinematics sampling, integer last_passed_floor, and braking checks
    across negative basement floors (-3..5), plus NaN/Inf and braking guards.

    Input:
        None.
    Output:
        None: Raises AssertionError if negative floor kinematics or guards fail.
    """
    basement_low: float = -3.0
    basement_mid: float = -2.0
    basement_high: float = -1.0
    upper_five: float = 5.0
    dist_up: float = upper_five - basement_mid
    t_up = KinematicsEngine.travel_time(dist_up, V_MAX_E1, ACCEL_E1)

    up_mid = KinematicsEngine.sample_motion(
        basement_mid, upper_five, t_up * HALF, V_MAX_E1, ACCEL_E1
    )
    down_mid = KinematicsEngine.sample_motion(
        upper_five, basement_mid, t_up * HALF, V_MAX_E1, ACCEL_E1
    )
    assert up_mid.position_floor == pytest.approx((basement_mid + upper_five) * HALF)
    assert down_mid.position_floor == pytest.approx((basement_mid + upper_five) * HALF)
    assert is_strict_int(up_mid.last_passed_floor)
    assert is_strict_int(down_mid.last_passed_floor)
    assert up_mid.last_passed_floor == math.floor(up_mid.position_floor)
    assert down_mid.last_passed_floor == math.ceil(down_mid.position_floor)

    # Pure basement leg (-3 -> -1)
    t_base = KinematicsEngine.travel_time(
        basement_high - basement_low, V_MAX_E1, ACCEL_E1
    )
    base_mid = KinematicsEngine.sample_motion(
        basement_low, basement_high, t_base * HALF, V_MAX_E1, ACCEL_E1
    )
    assert base_mid.position_floor == pytest.approx(basement_mid)
    assert base_mid.last_passed_floor == int(basement_mid)

    # Directional braking check on negative floors
    assert KinematicsEngine.can_stop_at_floor(
        current_pos=basement_high,
        target_floor=int(basement_low),
        velocity=-V_MAX_E1,
        acceleration=ACCEL_E1,
    )
    assert not KinematicsEngine.can_stop_at_floor(
        current_pos=basement_high,
        target_floor=int(upper_five),
        velocity=-V_MAX_E1,
        acceleration=ACCEL_E1,
    )

    # Finiteness and negative/zero-distance braking guards
    with pytest.raises(ValueError):
        KinematicsEngine.travel_time(float("nan"), V_MAX_E1, ACCEL_E1)
    with pytest.raises(ValueError):
        KinematicsEngine.travel_time(float("inf"), V_MAX_E1, ACCEL_E1)
    with pytest.raises(ValueError):
        KinematicsEngine.braking_distance(V_MAX_E1, float("nan"))
    with pytest.raises(ValueError):
        KinematicsEngine.travel_time_from_velocity(
            NEGATIVE_VAL, V_MAX_E1, V_MAX_E1, ACCEL_E1
        )
    with pytest.raises(ValueError):
        KinematicsEngine.travel_time_from_velocity(
            DIST_ZERO, V_MAX_E1, V_MAX_E1, ACCEL_E1
        )
