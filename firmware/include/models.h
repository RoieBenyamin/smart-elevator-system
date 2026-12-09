#ifndef SMART_ELEVATOR_MODELS_H
#define SMART_ELEVATOR_MODELS_H

#include <cstring>
#include "config.h"

namespace smart_elevator {

struct BoardingTimeSpec {
  float mean_s = 1.0f;
  float std_s = 0.0f;
  float min_s = 0.3f;
};

struct ElevatorSpec {
  char id[MAX_ID_LENGTH] = {0};
  bool is_range = true;
  int min_floor = 0;
  int max_floor = 0;
  int explicit_floors[MAX_FLOORS_PER_ELEVATOR] = {0};
  int explicit_floor_count = 0;
  int initial_floor = 0;
  float max_weight_kg = 1000.0f;
  int max_persons = 10;
  float door_open_s = 2.0f;
  float door_close_s = 2.0f;
  float max_speed_floors_per_s = 1.0f;
  float acceleration_floors_per_s2 = 0.4f;
  BoardingTimeSpec boarding;

  bool servesFloor(int floor) const {
    if (is_range) {
      return floor >= min_floor && floor <= max_floor;
    }
    for (int i = 0; i < explicit_floor_count; ++i) {
      if (explicit_floors[i] == floor) {
        return true;
      }
    }
    return false;
  }

  bool servesTrip(int src, int dst) const {
    return servesFloor(src) && servesFloor(dst);
  }
};

struct ShadowPassenger {
  char request_id[MAX_ID_LENGTH] = {0};
  int src = 0;
  int dst = 0;
  float assign_time_s = 0.0f;
  bool boarded = false;
  float weight_kg = DEFAULT_PASSENGER_WEIGHT_KG;
};

struct ShadowElevator {
  ElevatorSpec spec;
  int current_floor = 0;
  float last_update_time_s = 0.0f;
  int direction = DIRECTION_IDLE;
  int stop_queue[MAX_QUEUE_STOPS] = {0};
  int stop_queue_count = 0;
  int onboard_persons = 0;
  float onboard_load_kg = 0.0f;
  bool departed_floor = false;
  ShadowPassenger active_passengers[MAX_ACTIVE_PASSENGERS];
  int active_passenger_count = 0;
  int exclusive_floor_count = 0;

  bool queueContains(int floor) const {
    for (int i = 0; i < stop_queue_count; ++i) {
      if (stop_queue[i] == floor) {
        return true;
      }
    }
    return false;
  }
};

struct BuildingMetaSpec {
  bool has_lobby_floor = false;
  int lobby_floor = 0;
  bool is_office = false;
};

struct RequestMsg {
  char request_id[MAX_ID_LENGTH] = {0};
  float time_s = 0.0f;
  int src = 0;
  int dst = 0;
};

struct ResponseMsg {
  char request_id[MAX_ID_LENGTH] = {0};
  char elevator_id[MAX_ID_LENGTH] = {0};
  bool ok = false;
};

struct ElevatorStateMsg {
  char elevator_id[MAX_ID_LENGTH] = {0};
  float time_s = 0.0f;
  int floor = 0;
  int queue[MAX_QUEUE_STOPS] = {0};
  int queue_count = 0;
  bool has_persons = false;
  int persons = 0;
  bool has_load_kg = false;
  float load_kg = 0.0f;
};

}  // namespace smart_elevator

#endif  // SMART_ELEVATOR_MODELS_H
