#ifndef SMART_ELEVATOR_KINEMATICS_H
#define SMART_ELEVATOR_KINEMATICS_H

#include <cmath>
#include "config.h"

namespace smart_elevator {

/**
 * Compute critical distance d_crit = v_max^2 / a separating triangular and
 * trapezoidal velocity profiles (CONTRACT.md Section 7).
 */
inline float criticalDistance(float max_speed, float acceleration) {
  return (max_speed * max_speed) / acceleration;
}

/**
 * Compute exact rest-to-rest kinematic travel time in seconds.
 */
inline float travelTime(float distance_floors, float max_speed, float acceleration) {
  if (distance_floors <= FLOAT_TOLERANCE) {
    return 0.0f;
  }
  const float d_crit = criticalDistance(max_speed, acceleration);
  if (distance_floors >= d_crit) {
    return (distance_floors / max_speed) + (max_speed / acceleration);
  }
  return KINEMATICS_TRIANGULAR_FACTOR * std::sqrt(distance_floors / acceleration);
}

}  // namespace smart_elevator

#endif  // SMART_ELEVATOR_KINEMATICS_H
