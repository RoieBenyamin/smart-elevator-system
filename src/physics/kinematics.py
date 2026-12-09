"""Exact linear kinematics engine for elevator motion and animation sampling."""

from __future__ import annotations

import math
from dataclasses import dataclass

from src.constants import (
    BRAKING_DISTANCE_FACTOR,
    DIRECTION_DOWN,
    DIRECTION_UP,
    FLOAT_TOLERANCE,
    HALF_FACTOR,
    KINEMATICS_TRIANGULAR_FACTOR,
    SQUARE_EXPONENT,
    ZERO_DISTANCE_FLOORS,
    ZERO_FLOAT,
    ZERO_VELOCITY_FLOORS_PER_S,
)


@dataclass(frozen=True)
class MotionSample:
    """
    Instantaneous physical motion snapshot of an elevator car along a travel leg.

    Input:
        position_floor (float): Continuous floor position for physics/GUI easing.
        velocity_floors_per_s (float): Signed velocity (+up, -down) in floors/s.
        last_passed_floor (int): Strict integer last-passed floor per Section 8.
    Output:
        MotionSample: Immutable instantaneous kinematic sample.
    """

    position_floor: float
    velocity_floors_per_s: float
    last_passed_floor: int


@dataclass(frozen=True)
class _LegVelocityProfile:
    """
    Internal precomputed phase durations and distances for a single motion leg.

    Input:
        v0 (float): Clamped initial speed magnitude in floors/s.
        v_peak (float): Peak speed magnitude reached during the leg in floors/s.
        t_accel (float): Acceleration phase duration in seconds.
        d_accel (float): Distance covered during acceleration in floors.
        t_cruise (float): Constant-velocity cruise duration in seconds.
        d_cruise (float): Distance covered during cruise in floors.
        t_decel (float): Deceleration phase duration in seconds.
    Output:
        _LegVelocityProfile: Immutable phase decomposition of one travel leg.
    """

    v0: float
    v_peak: float
    t_accel: float
    d_accel: float
    t_cruise: float
    d_cruise: float
    t_decel: float

    @property
    def total_time_s(self) -> float:
        """
        Return total travel duration across all three kinematic phases.

        Input:
            None.
        Output:
            float: Sum of acceleration, cruise, and deceleration durations in seconds.
        """
        return self.t_accel + self.t_cruise + self.t_decel


class KinematicsEngine:
    """
    Exact symmetric constant-acceleration/deceleration kinematics calculator
    implementing CONTRACT.md Section 7 (trapezoidal and triangular motion profiles).

    Input:
        None (stateless pure-physics engine).
    Output:
        KinematicsEngine: Reusable kinematics calculation engine.
    """

    @staticmethod
    def _validate_kinematic_params(
        max_speed: float,
        acceleration: float,
    ) -> None:
        """
        Validate that max_speed and acceleration are strictly positive finite values.

        Input:
            max_speed (float): Maximum speed in floors/s.
            acceleration (float): Constant acceleration/deceleration in floors/s^2.
        Output:
            None: Raises ValueError if either parameter is non-positive or non-finite.
        """
        if not math.isfinite(max_speed) or max_speed <= ZERO_FLOAT:
            raise ValueError(
                f"max_speed_floors_per_s must be finite and > 0, got {max_speed}."
            )
        if not math.isfinite(acceleration) or acceleration <= ZERO_FLOAT:
            raise ValueError(
                f"acceleration_floors_per_s2 must be finite and > 0, got {acceleration}."
            )

    @classmethod
    def _compute_leg_profile(
        cls,
        distance_floors: float,
        initial_speed: float,
        max_speed: float,
        acceleration: float,
    ) -> _LegVelocityProfile:
        """
        Compute shared trapezoidal/triangular phase durations and distances for
        a leg covering distance_floors starting from initial_speed and ending at rest.

        Input:
            distance_floors (float): Non-negative distance in floors.
            initial_speed (float): Initial speed magnitude in floors/s.
            max_speed (float): Maximum cruising speed in floors/s (> 0).
            acceleration (float): Constant acceleration/deceleration in floors/s^2 (> 0).
        Output:
            _LegVelocityProfile: Exact phase timing and distance breakdown.
        """
        if not math.isfinite(distance_floors) or distance_floors < -FLOAT_TOLERANCE:
            raise ValueError(f"distance_floors must be finite and >= 0, got {distance_floors}.")
        if not math.isfinite(initial_speed):
            raise ValueError(f"initial_speed must be finite, got {initial_speed}.")
        v0_raw = abs(initial_speed)
        d_brake = cls.braking_distance(v0_raw, acceleration)
        if distance_floors + FLOAT_TOLERANCE < d_brake:
            raise ValueError(
                f"Cannot brake within {distance_floors:.4f} floors from speed "
                f"{v0_raw:.4f} (requires at least {d_brake:.4f} floors)."
            )

        v0 = min(v0_raw, max_speed)
        d_trap = (
            BRAKING_DISTANCE_FACTOR * (max_speed**SQUARE_EXPONENT) - (v0**SQUARE_EXPONENT)
        ) / (BRAKING_DISTANCE_FACTOR * acceleration)
        if distance_floors >= d_trap - FLOAT_TOLERANCE:
            v_peak = max_speed
        else:
            v_peak = math.sqrt(
                max(v0**SQUARE_EXPONENT, acceleration * distance_floors + HALF_FACTOR * (v0**SQUARE_EXPONENT))
            )

        t_accel = max(ZERO_FLOAT, (v_peak - v0) / acceleration)
        d_accel = v0 * t_accel + HALF_FACTOR * acceleration * (t_accel**SQUARE_EXPONENT)
        t_decel = v_peak / acceleration
        d_decel = HALF_FACTOR * acceleration * (t_decel**SQUARE_EXPONENT)
        d_cruise = (
            max(ZERO_DISTANCE_FLOORS, distance_floors - d_accel - d_decel)
            if distance_floors >= d_trap - FLOAT_TOLERANCE
            else ZERO_DISTANCE_FLOORS
        )
        t_cruise = d_cruise / v_peak if d_cruise > ZERO_DISTANCE_FLOORS else ZERO_FLOAT
        return _LegVelocityProfile(v0, v_peak, t_accel, d_accel, t_cruise, d_cruise, t_decel)

    @classmethod
    def critical_distance(
        cls,
        max_speed: float,
        acceleration: float,
    ) -> float:
        """
        Compute critical transition distance d_crit = v_max^2 / a separating
        triangular from trapezoidal velocity profiles.

        Input:
            max_speed (float): Maximum speed in floors/s (> 0).
            acceleration (float): Constant acceleration in floors/s^2 (> 0).
        Output:
            float: Critical distance in floors.
        """
        cls._validate_kinematic_params(max_speed, acceleration)
        return (max_speed**SQUARE_EXPONENT) / acceleration

    @classmethod
    def travel_time(
        cls,
        distance_floors: float,
        max_speed: float,
        acceleration: float,
    ) -> float:
        """
        Compute exact rest-to-rest travel time over distance_floors using
        trapezoidal (d >= d_crit) or triangular (0 < d < d_crit) kinematics.

        Input:
            distance_floors (float): Non-negative finite travel distance in floors.
            max_speed (float): Maximum speed in floors/s (> 0).
            acceleration (float): Constant acceleration/deceleration in floors/s^2 (> 0).
        Output:
            float: Exact travel time in seconds (>= 0).
        """
        cls._validate_kinematic_params(max_speed, acceleration)
        if not math.isfinite(distance_floors) or distance_floors < -FLOAT_TOLERANCE:
            raise ValueError(
                f"distance_floors must be finite and >= 0, got {distance_floors}."
            )
        if distance_floors <= FLOAT_TOLERANCE:
            return ZERO_FLOAT

        d_crit = cls.critical_distance(max_speed, acceleration)
        if distance_floors >= d_crit:
            return (distance_floors / max_speed) + (max_speed / acceleration)
        return KINEMATICS_TRIANGULAR_FACTOR * math.sqrt(
            distance_floors / acceleration
        )

    @classmethod
    def braking_distance(
        cls,
        current_speed: float,
        acceleration: float,
    ) -> float:
        """
        Compute minimum stopping distance d_brake = v^2 / (2 * a) from current_speed.

        Input:
            current_speed (float): Finite current speed (or signed velocity) in floors/s.
            acceleration (float): Finite constant deceleration in floors/s^2 (> 0).
        Output:
            float: Minimum stopping distance in floors (>= 0).
        """
        if not math.isfinite(current_speed):
            raise ValueError(f"current_speed must be finite, got {current_speed}.")
        if not math.isfinite(acceleration) or acceleration <= ZERO_FLOAT:
            raise ValueError(
                f"acceleration_floors_per_s2 must be finite and > 0, got {acceleration}."
            )
        speed_mag = abs(current_speed)
        return (speed_mag**SQUARE_EXPONENT) / (
            BRAKING_DISTANCE_FACTOR * acceleration
        )

    @classmethod
    def can_stop_at_floor(
        cls,
        current_pos: float,
        target_floor: int,
        velocity: float,
        acceleration: float,
    ) -> bool:
        """
        Determine whether a moving elevator at current_pos with signed velocity
        can safely decelerate to rest at target_floor without overshooting.

        Input:
            current_pos (float): Continuous current floor position.
            target_floor (int): Candidate integer stop floor.
            velocity (float): Signed current velocity (+up, -down, 0 idle) in floors/s.
            acceleration (float): Constant deceleration magnitude in floors/s^2 (> 0).
        Output:
            bool: True if target_floor lies ahead and remaining distance >= d_brake.
        """
        delta = float(target_floor) - current_pos
        if abs(velocity) <= FLOAT_TOLERANCE:
            return True
        if velocity > ZERO_VELOCITY_FLOORS_PER_S and delta < -FLOAT_TOLERANCE:
            return False
        if velocity < ZERO_VELOCITY_FLOORS_PER_S and delta > FLOAT_TOLERANCE:
            return False

        d_brake = cls.braking_distance(velocity, acceleration)
        return abs(delta) + FLOAT_TOLERANCE >= d_brake

    @classmethod
    def travel_time_from_velocity(
        cls,
        distance_floors: float,
        initial_speed: float,
        max_speed: float,
        acceleration: float,
    ) -> float:
        """
        Compute exact travel time to come to rest over distance_floors starting
        from initial_speed >= 0 in the direction of motion.

        Input:
            distance_floors (float): Non-negative distance remaining to target floor.
            initial_speed (float): Initial speed magnitude in floors/s.
            max_speed (float): Maximum cruising speed in floors/s (> 0).
            acceleration (float): Constant acceleration/deceleration in floors/s^2 (> 0).
        Output:
            float: Exact travel time in seconds (>= 0).
        """
        cls._validate_kinematic_params(max_speed, acceleration)
        if not math.isfinite(initial_speed):
            raise ValueError(f"initial_speed must be finite, got {initial_speed}.")
        if abs(initial_speed) <= FLOAT_TOLERANCE:
            return cls.travel_time(distance_floors, max_speed, acceleration)

        profile = cls._compute_leg_profile(
            distance_floors=distance_floors,
            initial_speed=initial_speed,
            max_speed=max_speed,
            acceleration=acceleration,
        )
        return profile.total_time_s

    @staticmethod
    def _evaluate_profile_at(
        profile: _LegVelocityProfile,
        elapsed_s: float,
        acceleration: float,
    ) -> tuple[float, float]:
        """
        Evaluate unsigned distance traveled and instantaneous speed at elapsed_s
        along an already-computed kinematic velocity profile.

        Input:
            profile (_LegVelocityProfile): Precomputed phase durations and distances.
            elapsed_s (float): Seconds elapsed since leg start (0 <= elapsed_s < total_time_s).
            acceleration (float): Constant acceleration/deceleration in floors/s^2 (> 0).
        Output:
            tuple[float, float]: (traveled_distance_floors, unsigned_speed_floors_per_s).
        """
        if elapsed_s <= ZERO_FLOAT:
            return ZERO_DISTANCE_FLOORS, profile.v0
        if elapsed_s <= profile.t_accel:
            traveled = profile.v0 * elapsed_s + HALF_FACTOR * acceleration * (elapsed_s**SQUARE_EXPONENT)
            return traveled, profile.v0 + acceleration * elapsed_s
        if elapsed_s <= profile.t_accel + profile.t_cruise:
            dt = elapsed_s - profile.t_accel
            return profile.d_accel + profile.v_peak * dt, profile.v_peak
        dt = elapsed_s - (profile.t_accel + profile.t_cruise)
        traveled = (
            profile.d_accel
            + profile.d_cruise
            + profile.v_peak * dt
            - HALF_FACTOR * acceleration * (dt**SQUARE_EXPONENT)
        )
        return traveled, max(ZERO_VELOCITY_FLOORS_PER_S, profile.v_peak - acceleration * dt)

    @classmethod
    def sample_motion(
        cls,
        start_floor: float,
        end_floor: float,
        elapsed_s: float,
        max_speed: float,
        acceleration: float,
        initial_speed: float = ZERO_VELOCITY_FLOORS_PER_S,
    ) -> MotionSample:
        """
        Sample exact continuous position, signed velocity, and strict integer
        last-passed floor at elapsed_s seconds along a kinematic leg.

        Input:
            start_floor (float): Starting floor position of the leg.
            end_floor (float): Destination floor of the leg.
            elapsed_s (float): Seconds elapsed since leg start.
            max_speed (float): Maximum cruising speed in floors/s (> 0).
            acceleration (float): Constant acceleration/deceleration in floors/s^2 (> 0).
            initial_speed (float): Initial speed magnitude in direction of motion (>= 0).
        Output:
            MotionSample: Continuous position, signed velocity, and integer last_passed_floor.
        """
        cls._validate_kinematic_params(max_speed, acceleration)
        delta = end_floor - start_floor
        distance = abs(delta)
        if distance <= FLOAT_TOLERANCE:
            return MotionSample(float(end_floor), ZERO_VELOCITY_FLOORS_PER_S, int(round(end_floor)))

        direction = DIRECTION_UP if delta > ZERO_FLOAT else DIRECTION_DOWN
        profile = cls._compute_leg_profile(distance, initial_speed, max_speed, acceleration)
        if elapsed_s >= profile.total_time_s - FLOAT_TOLERANCE:
            return MotionSample(float(end_floor), ZERO_VELOCITY_FLOORS_PER_S, int(round(end_floor)))

        traveled, speed = cls._evaluate_profile_at(profile, elapsed_s, acceleration)
        position = start_floor + direction * min(traveled, distance)
        last_passed = (
            int(math.floor(position + FLOAT_TOLERANCE))
            if direction == DIRECTION_UP
            else int(math.ceil(position - FLOAT_TOLERANCE))
        )
        return MotionSample(position, direction * speed, last_passed)
