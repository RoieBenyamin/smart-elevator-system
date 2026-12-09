#include "smart_dd.h"

#include <cmath>
#include <cstring>
#include "kinematics.h"

namespace smart_elevator {

SmartDestinationDispatchAllocator::SmartDestinationDispatchAllocator()
    : initialized_(false), elevator_count_(0) {}

bool SmartDestinationDispatchAllocator::initialize(
    const ElevatorSpec* elevators,
    int elevator_count,
    const BuildingMetaSpec& metadata) {
  if (elevators == nullptr || elevator_count <= 0 || elevator_count > MAX_ELEVATORS) {
    return false;
  }

  elevator_count_ = elevator_count;
  metadata_ = metadata;

  for (int i = 0; i < elevator_count_; ++i) {
    ShadowElevator& s = shadows_[i];
    s = ShadowElevator{};
    s.spec = elevators[i];
    s.current_floor = elevators[i].initial_floor;
    s.last_update_time_s = 0.0f;
    s.direction = DIRECTION_IDLE;
  }

  computeExclusiveFloorCounts();
  initialized_ = true;
  return true;
}

void SmartDestinationDispatchAllocator::computeExclusiveFloorCounts() {
  for (int i = 0; i < elevator_count_; ++i) {
    int exclusive = 0;
    const ElevatorSpec& spec = shadows_[i].spec;
    if (spec.is_range) {
      for (int fl = spec.min_floor; fl <= spec.max_floor; ++fl) {
        int servers = 0;
        for (int j = 0; j < elevator_count_; ++j) {
          if (shadows_[j].spec.servesFloor(fl)) {
            servers++;
          }
        }
        if (servers == 1) {
          exclusive++;
        }
      }
    } else {
      for (int idx = 0; idx < spec.explicit_floor_count; ++idx) {
        int fl = spec.explicit_floors[idx];
        int servers = 0;
        for (int j = 0; j < elevator_count_; ++j) {
          if (shadows_[j].spec.servesFloor(fl)) {
            servers++;
          }
        }
        if (servers == 1) {
          exclusive++;
        }
      }
    }
    shadows_[i].exclusive_floor_count = exclusive;
  }
}

bool SmartDestinationDispatchAllocator::updateState(const ElevatorStateMsg& state) {
  if (!initialized_) {
    return false;
  }

  for (int i = 0; i < elevator_count_; ++i) {
    ShadowElevator& s = shadows_[i];
    if (std::strcmp(s.spec.id, state.elevator_id) != 0) {
      continue;
    }

    int prev_floor = s.current_floor;
    float prev_time = s.last_update_time_s;
    int prev_persons = s.onboard_persons;
    int prev_queue[MAX_QUEUE_STOPS];
    int prev_queue_count = s.stop_queue_count;
    for (int q = 0; q < prev_queue_count; ++q) {
      prev_queue[q] = s.stop_queue[q];
    }

    s.current_floor = state.floor;
    s.last_update_time_s = state.time_s;
    s.stop_queue_count =
        state.queue_count > MAX_QUEUE_STOPS ? MAX_QUEUE_STOPS : state.queue_count;
    for (int q = 0; q < s.stop_queue_count; ++q) {
      s.stop_queue[q] = state.queue[q];
    }

    if (state.has_persons) {
      s.onboard_persons = state.persons;
    }
    if (state.has_load_kg) {
      s.onboard_load_kg = state.load_kg;
    }

    if (s.stop_queue_count > 0) {
      if (s.stop_queue[0] > s.current_floor) {
        s.direction = DIRECTION_UP;
      } else if (s.stop_queue[0] < s.current_floor) {
        s.direction = DIRECTION_DOWN;
      }
    } else {
      s.direction = DIRECTION_IDLE;
    }

    if (s.stop_queue_count == 0 || s.stop_queue[0] == s.current_floor) {
      s.departed_floor = false;
    } else if (prev_floor != state.floor) {
      const bool arrived_at_head =
          (prev_queue_count > 0) && (prev_queue[0] == state.floor);
      s.departed_floor = !arrived_at_head;
    } else {
      bool queues_equal = (s.stop_queue_count == prev_queue_count);
      for (int q = 0; queues_equal && q < s.stop_queue_count; ++q) {
        if (s.stop_queue[q] != prev_queue[q]) {
          queues_equal = false;
        }
      }
      const bool deferred_here = s.queueContains(state.floor);
      const bool same_state_heartbeat =
          (state.time_s > prev_time + FLOAT_TOLERANCE) && queues_equal &&
          (s.onboard_persons == prev_persons);
      s.departed_floor = deferred_here || same_state_heartbeat;
    }

    // Two-pass passenger reconciliation matching Python ShadowElevator._reconcile_passengers
    const bool just_arrived = (prev_floor != state.floor);
    const float grace_window_s =
        s.spec.door_open_s + s.spec.door_close_s + FLOAT_TOLERANCE;
    ShadowPassenger reconciled[MAX_ACTIVE_PASSENGERS];
    int write_idx = 0;
    int boarded_count = 0;

    // Pass 1: Keep surviving boarded passengers first
    for (int p = 0; p < s.active_passenger_count; ++p) {
      const ShadowPassenger& pax = s.active_passengers[p];
      if (!pax.boarded) continue;
      if (pax.dst == state.floor && !s.queueContains(pax.dst)) continue;
      if (!s.queueContains(pax.dst) && s.onboard_persons == 0) continue;
      if (write_idx < MAX_ACTIVE_PASSENGERS) {
        reconciled[write_idx++] = pax;
        boarded_count++;
      }
    }

    // Pass 2: Reconcile waiting passengers without premature boarding or DOOR_CLOSING loss
    for (int p = 0; p < s.active_passenger_count; ++p) {
      ShadowPassenger pax = s.active_passengers[p];
      if (pax.boarded) continue;
      if (pax.src == state.floor && !s.queueContains(pax.src)) {
        const bool can_confirm =
            (!state.has_persons) || (boarded_count < s.onboard_persons);
        if (s.queueContains(pax.dst) && can_confirm) {
          pax.boarded = true;
          boarded_count++;
          if (write_idx < MAX_ACTIVE_PASSENGERS) reconciled[write_idx++] = pax;
        } else if (just_arrived ||
                   state.time_s <= pax.assign_time_s + grace_window_s) {
          if (write_idx < MAX_ACTIVE_PASSENGERS) reconciled[write_idx++] = pax;
        }
        continue;
      }
      if (s.stop_queue_count == 0 && s.onboard_persons == 0) {
        if (state.time_s <= pax.assign_time_s + grace_window_s &&
            write_idx < MAX_ACTIVE_PASSENGERS) {
          reconciled[write_idx++] = pax;
        }
        continue;
      }
      if (write_idx < MAX_ACTIVE_PASSENGERS) reconciled[write_idx++] = pax;
    }

    for (int k = 0; k < write_idx; ++k) {
      s.active_passengers[k] = reconciled[k];
    }
    s.active_passenger_count = write_idx;
    return true;
  }
  return false;
}

void SmartDestinationDispatchAllocator::chooseNextLookStop(
    int cur_floor,
    int cur_direction,
    const int* required_stops,
    int required_count,
    bool strict_ahead,
    int& out_next_stop,
    int& out_next_dir) {
  int dir = cur_direction;
  if (dir == DIRECTION_IDLE) {
    int best_fl = required_stops[0];
    int best_dist = std::abs(best_fl - cur_floor);
    for (int i = 1; i < required_count; ++i) {
      int fl = required_stops[i];
      int d = std::abs(fl - cur_floor);
      if (d < best_dist || (d == best_dist && fl > best_fl)) {
        best_dist = d;
        best_fl = fl;
      }
    }
    dir = (best_fl < cur_floor) ? DIRECTION_DOWN : DIRECTION_UP;
  }

  if (dir == DIRECTION_UP) {
    bool found_ahead = false;
    int min_ahead = 0;
    int max_any = required_stops[0];
    for (int i = 0; i < required_count; ++i) {
      int fl = required_stops[i];
      if (fl > max_any) max_any = fl;
      const bool is_ahead = strict_ahead ? (fl > cur_floor) : (fl >= cur_floor);
      if (is_ahead && (!found_ahead || fl < min_ahead)) {
        found_ahead = true;
        min_ahead = fl;
      }
    }
    if (found_ahead) {
      out_next_stop = min_ahead;
      out_next_dir = DIRECTION_UP;
    } else {
      out_next_stop = max_any;
      out_next_dir = DIRECTION_DOWN;
    }
    return;
  }

  bool found_ahead = false;
  int max_ahead = 0;
  int min_any = required_stops[0];
  for (int i = 0; i < required_count; ++i) {
    int fl = required_stops[i];
    if (fl < min_any) min_any = fl;
    const bool is_ahead = strict_ahead ? (fl < cur_floor) : (fl <= cur_floor);
    if (is_ahead && (!found_ahead || fl > max_ahead)) {
      found_ahead = true;
      max_ahead = fl;
    }
  }
  if (found_ahead) {
    out_next_stop = max_ahead;
    out_next_dir = DIRECTION_DOWN;
  } else {
    out_next_stop = min_any;
    out_next_dir = DIRECTION_UP;
  }
}

static bool containsInt(const int* arr, int count, int target) {
  for (int i = 0; i < count; ++i) {
    if (arr[i] == target) return true;
  }
  return false;
}

static void addUniqueStop(int* arr, int& count, int floor_val) {
  if (!containsInt(arr, count, floor_val) && count < MAX_QUEUE_STOPS) {
    arr[count++] = floor_val;
  }
}

void SmartDestinationDispatchAllocator::simulateRollout(
    const ShadowElevator& shadow,
    const ShadowPassenger* passengers,
    int passenger_count,
    float request_time_s,
    RolloutResult& out) {
  out.overflow_count = 0;
  out.visited_count = 0;
  for (int i = 0; i < MAX_ACTIVE_PASSENGERS + 1; ++i) {
    out.dropoff_times[i] = 0.0f;
    out.dropoff_recorded[i] = false;
  }

  const ElevatorSpec& cfg = shadow.spec;
  int cur_floor = shadow.current_floor;
  float cur_time =
      (request_time_s > shadow.last_update_time_s) ? request_time_s
                                                   : shadow.last_update_time_s;
  int direction = shadow.direction;

  bool is_boarded[MAX_ACTIVE_PASSENGERS + 1];
  bool is_done[MAX_ACTIVE_PASSENGERS + 1];
  int onboard_tracked = 0;
  float onboard_tracked_weight = 0.0f;

  for (int i = 0; i < passenger_count; ++i) {
    is_boarded[i] = passengers[i].boarded;
    is_done[i] = false;
    if (is_boarded[i]) {
      onboard_tracked++;
      onboard_tracked_weight += passengers[i].weight_kg;
    }
  }

  int extra_persons = shadow.onboard_persons > onboard_tracked
                          ? (shadow.onboard_persons - onboard_tracked)
                          : 0;
  float extra_weight = shadow.onboard_load_kg > onboard_tracked_weight
                           ? (shadow.onboard_load_kg - onboard_tracked_weight)
                           : 0.0f;

  int untracked_stops[MAX_QUEUE_STOPS];
  int untracked_stop_count = 0;
  if (extra_persons > 0) {
    for (int q = 0; q < shadow.stop_queue_count; ++q) {
      addUniqueStop(untracked_stops, untracked_stop_count, shadow.stop_queue[q]);
    }
  }

  const bool must_advance_first = shadow.departed_floor;

  int iterations = 0;
  while (iterations < MAX_ROLLOUT_ITERATIONS) {
    iterations++;

    int req_stops[MAX_QUEUE_STOPS];
    int req_count = 0;
    int onboard_now = 0;
    float onboard_weight_now = 0.0f;
    bool has_active_pax = false;
    bool has_alighting_here = false;

    for (int i = 0; i < passenger_count; ++i) {
      if (is_done[i]) continue;
      has_active_pax = true;
      int target_fl = is_boarded[i] ? passengers[i].dst : passengers[i].src;
      if (is_boarded[i]) {
        onboard_now++;
        onboard_weight_now += passengers[i].weight_kg;
        if (passengers[i].dst == cur_floor) {
          has_alighting_here = true;
        }
      }
      addUniqueStop(req_stops, req_count, target_fl);
    }

    if (!has_active_pax) {
      break;
    }

    if (extra_persons > 0) {
      for (int u = 0; u < untracked_stop_count; ++u) {
        if (untracked_stops[u] == cur_floor) has_alighting_here = true;
        addUniqueStop(req_stops, req_count, untracked_stops[u]);
      }
    }

    bool cabin_full =
        (onboard_now + extra_persons + 1 > cfg.max_persons) ||
        (onboard_weight_now + extra_weight + DEFAULT_PASSENGER_WEIGHT_KG >
         cfg.max_weight_kg + FLOAT_TOLERANCE);

    if (cabin_full && req_count > 1 && !has_alighting_here) {
      int write_k = 0;
      for (int k = 0; k < req_count; ++k) {
        if (req_stops[k] != cur_floor) {
          req_stops[write_k++] = req_stops[k];
        }
      }
      req_count = write_k;
    }

    int next_stop = cur_floor;
    int next_dir = direction;
    const bool strict_ahead = (iterations == 1 && must_advance_first);
    chooseNextLookStop(
        cur_floor, direction, req_stops, req_count, strict_ahead, next_stop, next_dir);
    direction = next_dir;

    if (next_stop != cur_floor) {
      cur_time += travelTime(
          static_cast<float>(std::abs(next_stop - cur_floor)),
          cfg.max_speed_floors_per_s,
          cfg.acceleration_floors_per_s2);
      cur_floor = next_stop;
    }

    bool any_alight = false;
    bool any_wait = false;
    float earliest_call = INFINITE_COST;
    const bool is_untracked_stop =
        containsInt(untracked_stops, untracked_stop_count, cur_floor);
    for (int i = 0; i < passenger_count; ++i) {
      if (is_done[i]) continue;
      if (is_boarded[i] && passengers[i].dst == cur_floor) {
        any_alight = true;
      } else if (!is_boarded[i] && passengers[i].src == cur_floor) {
        any_wait = true;
        if (passengers[i].assign_time_s < earliest_call) {
          earliest_call = passengers[i].assign_time_s;
        }
      }
    }
    if (!any_alight && any_wait && !is_untracked_stop && cur_time < earliest_call) {
      cur_time = earliest_call;
    }

    if (out.visited_count < MAX_QUEUE_STOPS) {
      out.visited_stops[out.visited_count++] = cur_floor;
    }

    const float t_open = cur_time + cfg.door_open_s;
    int dwell_actions = 0;

    // 1. Alight tracked passengers at cur_floor
    for (int i = 0; i < passenger_count; ++i) {
      if (!is_done[i] && is_boarded[i] && passengers[i].dst == cur_floor) {
        is_done[i] = true;
        out.dropoff_times[i] = t_open;
        out.dropoff_recorded[i] = true;
        onboard_now--;
        onboard_weight_now -= passengers[i].weight_kg;
        dwell_actions++;
      }
    }

    // Release untracked sensor riders only when visiting their queued stops
    if (is_untracked_stop) {
      int write_u = 0;
      for (int u = 0; u < untracked_stop_count; ++u) {
        if (untracked_stops[u] != cur_floor) {
          untracked_stops[write_u++] = untracked_stops[u];
        }
      }
      untracked_stop_count = write_u;
      if (untracked_stop_count == 0 && extra_persons > 0) {
        dwell_actions += extra_persons;
        extra_persons = 0;
        extra_weight = 0.0f;
      }
    }

    // 2. Board waiting passengers at cur_floor within person & weight limits
    for (int i = 0; i < passenger_count; ++i) {
      if (is_done[i] || is_boarded[i]) continue;
      if (passengers[i].src != cur_floor) continue;
      if (passengers[i].assign_time_s > t_open + FLOAT_TOLERANCE) continue;

      if (onboard_now + extra_persons + 1 <= cfg.max_persons &&
          onboard_weight_now + extra_weight + passengers[i].weight_kg <=
              cfg.max_weight_kg + FLOAT_TOLERANCE) {
        is_boarded[i] = true;
        onboard_now++;
        onboard_weight_now += passengers[i].weight_kg;
        dwell_actions++;
      } else {
        out.overflow_count++;
      }
    }

    cur_time =
        t_open + (static_cast<float>(dwell_actions) * cfg.boarding.mean_s) +
        cfg.door_close_s;

    if (dwell_actions == 0 && onboard_now == 0 && untracked_stop_count == 0 &&
        out.overflow_count > 0) {
      break;
    }
  }
}

float SmartDestinationDispatchAllocator::computeSynergyAndMetadataAdjustment(
    const ShadowElevator& shadow,
    const RequestMsg& request,
    int eligible_count) const {
  float adjustment = 0.0f;

  bool exact_match = false;
  bool adjacent_match = false;
  for (int i = 0; i < shadow.active_passenger_count; ++i) {
    int d = shadow.active_passengers[i].dst;
    if (d == request.dst) {
      exact_match = true;
      break;
    }
    if (std::abs(d - request.dst) <= ADJACENT_FLOOR_SPAN) {
      adjacent_match = true;
    }
  }
  if (exact_match) {
    adjustment -= SHARED_DESTINATION_BONUS_S;
  } else if (adjacent_match) {
    adjustment -= ADJACENT_DESTINATION_BONUS_S;
  }

  if (eligible_count >= MIN_MULTI_CAR_ELIGIBLE) {
    adjustment += static_cast<float>(shadow.exclusive_floor_count) *
                  ZONE_EXCLUSIVITY_WEIGHT_S;
  }

  if (metadata_.has_lobby_floor && request.src != metadata_.lobby_floor &&
      shadow.active_passenger_count == 0 &&
      shadow.current_floor == metadata_.lobby_floor &&
      eligible_count >= MIN_MULTI_CAR_ELIGIBLE) {
    adjustment += metadata_.is_office
                      ? IDLE_LOBBY_BIAS_S
                      : (IDLE_LOBBY_BIAS_S * NON_OFFICE_LOBBY_BIAS_FACTOR);
  }

  return adjustment;
}

ResponseMsg SmartDestinationDispatchAllocator::allocate(const RequestMsg& request) {
  ResponseMsg resp{};
  std::strncpy(resp.request_id, request.request_id, MAX_ID_LENGTH - 1);
  resp.ok = false;

  if (!initialized_) {
    return resp;
  }

  // Filter strictly to eligible elevators serving both src and dst (Rule #8)
  int eligible_indices[MAX_ELEVATORS];
  int eligible_count = 0;
  for (int i = 0; i < elevator_count_; ++i) {
    if (shadows_[i].spec.servesTrip(request.src, request.dst)) {
      eligible_indices[eligible_count++] = i;
    }
  }

  if (eligible_count == 0) {
    return resp;
  }

  // Sort eligible indices lexicographically by elevator ID (matches Python parity)
  for (int a = 0; a < eligible_count - 1; ++a) {
    for (int b = a + 1; b < eligible_count; ++b) {
      if (std::strcmp(
              shadows_[eligible_indices[b]].spec.id,
              shadows_[eligible_indices[a]].spec.id) < 0) {
        int tmp = eligible_indices[a];
        eligible_indices[a] = eligible_indices[b];
        eligible_indices[b] = tmp;
      }
    }
  }

  int best_idx = eligible_indices[0];
  float best_cost = INFINITE_COST;
  best_rollout_buf_.visited_count = 0;
  best_rollout_buf_.overflow_count = 0;

  ShadowPassenger new_pax{};
  std::strncpy(new_pax.request_id, request.request_id, MAX_ID_LENGTH - 1);
  new_pax.src = request.src;
  new_pax.dst = request.dst;
  new_pax.assign_time_s = request.time_s;
  new_pax.boarded = false;
  new_pax.weight_kg = DEFAULT_PASSENGER_WEIGHT_KG;

  for (int e = 0; e < eligible_count; ++e) {
    int idx = eligible_indices[e];
    const ShadowElevator& shadow = shadows_[idx];

    simulateRollout(
        shadow,
        shadow.active_passengers,
        shadow.active_passenger_count,
        request.time_s,
        baseline_buf_);

    int count = shadow.active_passenger_count;
    if (count > MAX_ACTIVE_PASSENGERS) {
      count = MAX_ACTIVE_PASSENGERS;
    }
    for (int p = 0; p < count; ++p) {
      combined_buf_[p] = shadow.active_passengers[p];
    }
    combined_buf_[count] = new_pax;

    simulateRollout(
        shadow,
        combined_buf_,
        count + 1,
        request.time_s,
        candidate_buf_);

    float new_journey = CAPACITY_OVERFLOW_PENALTY_S;
    if (candidate_buf_.dropoff_recorded[count]) {
      new_journey = candidate_buf_.dropoff_times[count] - request.time_s;
      if (new_journey < 0.0f) new_journey = 0.0f;
    }

    float existing_delay = 0.0f;
    for (int p = 0; p < count; ++p) {
      if (baseline_buf_.dropoff_recorded[p] &&
          candidate_buf_.dropoff_recorded[p] &&
          candidate_buf_.dropoff_times[p] > baseline_buf_.dropoff_times[p]) {
        existing_delay +=
            candidate_buf_.dropoff_times[p] - baseline_buf_.dropoff_times[p];
      }
    }

    float overflow_penalty =
        static_cast<float>(candidate_buf_.overflow_count) *
        CAPACITY_OVERFLOW_PENALTY_S;
    float adjustment =
        computeSynergyAndMetadataAdjustment(shadow, request, eligible_count);

    float total_cost = new_journey + (MARGINAL_DELAY_WEIGHT * existing_delay) +
                       overflow_penalty + adjustment;

    if (total_cost < best_cost - FLOAT_TOLERANCE) {
      best_cost = total_cost;
      best_idx = idx;
      best_rollout_buf_ = candidate_buf_;
    }
  }

  ShadowElevator& chosen = shadows_[best_idx];
  if (chosen.active_passenger_count < MAX_ACTIVE_PASSENGERS) {
    chosen.active_passengers[chosen.active_passenger_count++] = new_pax;
  }

  if (best_rollout_buf_.visited_count > 0) {
    chosen.stop_queue_count = best_rollout_buf_.visited_count;
    for (int k = 0; k < best_rollout_buf_.visited_count; ++k) {
      chosen.stop_queue[k] = best_rollout_buf_.visited_stops[k];
    }
    if (chosen.stop_queue[0] > chosen.current_floor) {
      chosen.direction = DIRECTION_UP;
    } else if (chosen.stop_queue[0] < chosen.current_floor) {
      chosen.direction = DIRECTION_DOWN;
    }
  }

  std::strncpy(resp.elevator_id, chosen.spec.id, MAX_ID_LENGTH - 1);
  resp.ok = true;
  return resp;
}

}  // namespace smart_elevator
