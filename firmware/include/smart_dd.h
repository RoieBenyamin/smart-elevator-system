#ifndef SMART_ELEVATOR_SMART_DD_H
#define SMART_ELEVATOR_SMART_DD_H

#include "models.h"

namespace smart_elevator {

struct RolloutResult {
  float dropoff_times[MAX_ACTIVE_PASSENGERS + 1];
  bool dropoff_recorded[MAX_ACTIVE_PASSENGERS + 1];
  int overflow_count = 0;
  int visited_stops[MAX_QUEUE_STOPS];
  int visited_count = 0;
};

/**
 * Real-time C++ implementation of SmartDestinationDispatchAlgorithm
 * (Minimum Marginal Cost Insertion with exact trapezoidal/triangular kinematics,
 * directional LOOK rollout, capacity enforcement, destination grouping synergy,
 * and BuildingMetadata lobby idle preservation).
 */
class SmartDestinationDispatchAllocator {
 public:
  SmartDestinationDispatchAllocator();

  bool initialize(
      const ElevatorSpec* elevators,
      int elevator_count,
      const BuildingMetaSpec& metadata);

  bool updateState(const ElevatorStateMsg& state);

  ResponseMsg allocate(const RequestMsg& request);

  bool isInitialized() const { return initialized_; }
  int elevatorCount() const { return elevator_count_; }

 private:
  bool initialized_;
  int elevator_count_;
  ShadowElevator shadows_[MAX_ELEVATORS];
  BuildingMetaSpec metadata_;

  // Reusable scratch buffers in DRAM (avoids stack overflow on ESP32 loopTask)
  ShadowPassenger combined_buf_[MAX_ACTIVE_PASSENGERS + 1];
  RolloutResult baseline_buf_;
  RolloutResult candidate_buf_;
  RolloutResult best_rollout_buf_;

  void computeExclusiveFloorCounts();

  static void chooseNextLookStop(
      int cur_floor,
      int cur_direction,
      const int* required_stops,
      int required_count,
      bool strict_ahead,
      int& out_next_stop,
      int& out_next_dir);

  static void simulateRollout(
      const ShadowElevator& shadow,
      const ShadowPassenger* passengers,
      int passenger_count,
      float request_time_s,
      RolloutResult& out);

  float computeSynergyAndMetadataAdjustment(
      const ShadowElevator& shadow,
      const RequestMsg& request,
      int eligible_count) const;
};

}  // namespace smart_elevator

#endif  // SMART_ELEVATOR_SMART_DD_H
