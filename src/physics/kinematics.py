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
            None: Raises ValueError if either parameter is non-positive.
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
            distance_floors (float): Non-negative travel distance in floors.
            max_speed (float): Maximum speed in floors/s (> 0).
            acceleration (float): Constant acceleration/deceleration in floors/s^2 (> 0).
        Output:
            float: Exact travel time in seconds (>= 0).
        """
        cls._validate_kinematic_params(max_speed, acceleration)
        if distance_floors < -FLOAT_TOLERANCE:
            raise ValueError(
                f"distance_floors must be >= 0, got {distance_floors}."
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
            current_speed (float): Current speed magnitude (or signed velocity) in floors/s.
            acceleration (float): Constant deceleration magnitude in floors/s^2 (> 0).
        Output:
            float: Minimum stopping distance in floors (>= 0).
        """
        if acceleration <= ZERO_FLOAT:
            raise ValueError(
                f"acceleration_floors_per_s2 must be > 0, got {acceleration}."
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
            initial_speed (float): Non-negative initial speed magnitude in floors/s.
            max_speed (float): Maximum cruising speed in floors/s (> 0).
            acceleration (float): Constant acceleration/deceleration in floors/s^2 (> 0).
        Output:
            float: Exact travel time in seconds (>= 0).
        """
        cls._validate_kinematic_params(max_speed, acceleration)
        v0 = abs(initial_speed)
        if v0 <= FLOAT_TOLERANCE:
            return cls.travel_time(distance_floors, max_speed, acceleration)

        if distance_floors <= FLOAT_TOLERANCE:
            return ZERO_FLOAT

        d_brake = cls.braking_distance(v0, acceleration)
        if distance_floors + FLOAT_TOLERANCE < d_brake:
            raise ValueError(
                f"Cannot brake within {distance_floors} floors from speed {v0} "
                f"(requires at least {d_brake:.4f} floors)."
            )

        v0_clamped = min(v0, max_speed)
        d_trap = (
            BRAKING_DISTANCE_FACTOR * (max_speed**SQUARE_EXPONENT)
            - (v0_clamped**SQUARE_EXPONENT)
        ) / (BRAKING_DISTANCE_FACTOR * acceleration)

        if distance_floors >= d_trap - FLOAT_TOLERANCE:
            t_accel = max(ZERO_FLOAT, (max_speed - v0_clamped) / acceleration)
            d_accel = (
                v0_clamped * t_accel
                + HALF_FACTOR * acceleration * (t_accel**SQUARE_EXPONENT)
            )
            t_decel = max_speed / acceleration
            d_decel = HALF_FACTOR * acceleration * (t_decel**SQUARE_EXPONENT)
            d_cruise = max(ZERO_DISTANCE_FLOORS, distance_floors - d_accel - d_decel)
            t_cruise = d_cruise / max_speed
            return t_accel + t_cruise + t_decel

        v_peak_sq = max(
            v0_clamped**SQUARE_EXPONENT,
            acceleration * distance_floors
            + HALF_FACTOR * (v0_clamped**SQUARE_EXPONENT),
        )
        v_peak = math.sqrt(v_peak_sq)
        t_accel = max(ZERO_FLOAT, (v_peak - v0_clamped) / acceleration)
        t_decel = v_peak / acceleration
        return t_accel + t_decel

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
            end_floor (float): Destination integer/float floor of the leg.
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
            resting_floor = int(round(end_floor))
            return MotionSample(
                position_floor=float(end_floor),
                velocity_floors_per_s=ZERO_VELOCITY_FLOORS_PER_S,
                last_passed_floor=resting_floor,
            )

        direction = DIRECTION_UP if delta > ZERO_FLOAT else DIRECTION_DOWN
        v0 = min(abs(initial_speed), max_speed)
        d_brake = cls.braking_distance(v0, acceleration)
        if distance + FLOAT_TOLERANCE < d_brake:
            raise ValueError(
                f"Cannot stop within distance {distance:.4f} floors from "
                f"initial speed {v0:.4f} (braking distance={d_brake:.4f})."
            )
        d_trap = (
            BRAKING_DISTANCE_FACTOR * (max_speed**SQUARE_EXPONENT)
            - (v0**SQUARE_EXPONENT)
        ) / (BRAKING_DISTANCE_FACTOR * acceleration)

        if distance >= d_trap - FLOAT_TOLERANCE:
            v_peak = max_speed
            t_accel = max(ZERO_FLOAT, (v_peak - v0) / acceleration)
            d_accel = (
                v0 * t_accel
                + HALF_FACTOR * acceleration * (t_accel**SQUARE_EXPONENT)
            )
            t_decel = v_peak / acceleration
            d_decel = HALF_FACTOR * acceleration * (t_decel**SQUARE_EXPONENT)
            d_cruise = max(ZERO_DISTANCE_FLOORS, distance - d_accel - d_decel)
            t_cruise = d_cruise / v_peak
        else:
            v_peak_sq = max(
                v0**SQUARE_EXPONENT,
                acceleration * distance + HALF_FACTOR * (v0**SQUARE_EXPONENT),
            )
            v_peak = math.sqrt(v_peak_sq)
            t_accel = max(ZERO_FLOAT, (v_peak - v0) / acceleration)
            d_accel = (
                v0 * t_accel
                + HALF_FACTOR * acceleration * (t_accel**SQUARE_EXPONENT)
            )
            d_cruise = ZERO_DISTANCE_FLOORS
            t_cruise = ZERO_FLOAT
            t_decel = v_peak / acceleration

        t_total = t_accel + t_cruise + t_decel
        if elapsed_s <= ZERO_FLOAT:
            traveled = ZERO_DISTANCE_FLOORS
            speed = v0
        elif elapsed_s >= t_total - FLOAT_TOLERANCE:
            return MotionSample(
                position_floor=float(end_floor),
                velocity_floors_per_s=ZERO_VELOCITY_FLOORS_PER_S,
                last_passed_floor=int(round(end_floor)),
            )
        elif elapsed_s <= t_accel:
            traveled = (
                v0 * elapsed_s
                + HALF_FACTOR * acceleration * (elapsed_s**SQUARE_EXPONENT)
            )
            speed = v0 + acceleration * elapsed_s
        elif elapsed_s <= t_accel + t_cruise:
            dt = elapsed_s - t_accel
            traveled = d_accel + v_peak * dt
            speed = v_peak
        else:
            dt = elapsed_s - (t_accel + t_cruise)
            traveled = (
                d_accel
                + d_cruise
                + v_peak * dt
                - HALF_FACTOR * acceleration * (dt**SQUARE_EXPONENT)
            )
            speed = max(ZERO_VELOCITY_FLOORS_PER_S, v_peak - acceleration * dt)

        position = start_floor + direction * min(traveled, distance)
        if direction == DIRECTION_UP:
            last_passed = int(math.floor(position + FLOAT_TOLERANCE))
        else:
            last_passed = int(math.ceil(position - FLOAT_TOLERANCE))

        return MotionSample(
            position_floor=position,
            velocity_floors_per_s=direction * speed,
            last_passed_floor=last_passed,
        )
