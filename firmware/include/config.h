#ifndef SMART_ELEVATOR_CONFIG_H
#define SMART_ELEVATOR_CONFIG_H

#include <cstddef>
#include <cstdint>

// Optional local gitignored secrets header (copy from secrets.h.example)
#if __has_include("secrets.h")
#include "secrets.h"
#endif

namespace smart_elevator {

// WiFi credentials (define in gitignored firmware/include/secrets.h or -D build_flags)
#ifndef WIFI_SSID
#define WIFI_SSID "YOUR_WIFI_SSID"
#endif

#ifndef WIFI_PASSWORD
#define WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
#endif

// Network, HTTP & Serial constants
constexpr uint16_t HTTP_SERVER_PORT = 80;
constexpr uint32_t SERIAL_BAUD_RATE = 115200;
constexpr uint32_t SERIAL_READ_TIMEOUT_MS = 50;
constexpr uint32_t BOOT_SETTLE_DELAY_MS = 200;
constexpr uint32_t WIFI_CONNECT_RETRY_DELAY_MS = 500;
constexpr uint16_t WIFI_MAX_CONNECT_ATTEMPTS = 40;
constexpr size_t LOOP_TASK_STACK_BYTES = 16384;
constexpr size_t MAX_HTTP_BODY_BYTES = 16384;

constexpr int HTTP_STATUS_OK = 200;
constexpr int HTTP_STATUS_BAD_REQUEST = 400;
constexpr int HTTP_STATUS_NOT_FOUND = 404;
constexpr int HTTP_STATUS_UNPROCESSABLE = 422;
constexpr int HTTP_STATUS_INTERNAL_ERROR = 500;

// Fixed SRAM-safe bounds (allocator heap-allocated once in setup(); zero allocator heap fragmentation)
constexpr int MAX_ELEVATORS = 16;
constexpr int MAX_FLOORS_PER_ELEVATOR = 64;
constexpr int MAX_QUEUE_STOPS = 64;
constexpr int MAX_ACTIVE_PASSENGERS = 64;
constexpr int MAX_ID_LENGTH = 32;
constexpr int MAX_BUILDING_NAME_LENGTH = 64;

// Physics & Marginal-Cost constants (matching src/constants.py)
constexpr float FLOAT_TOLERANCE = 1e-5f;
constexpr float KINEMATICS_TRIANGULAR_FACTOR = 2.0f;
constexpr float DEFAULT_PASSENGER_WEIGHT_KG = 75.0f;
constexpr float CAPACITY_OVERFLOW_PENALTY_S = 10000.0f;
constexpr float MARGINAL_DELAY_WEIGHT = 1.0f;
constexpr float SHARED_DESTINATION_BONUS_S = 1.5f;
constexpr float ADJACENT_DESTINATION_BONUS_S = 0.75f;
constexpr int ADJACENT_FLOOR_SPAN = 1;
constexpr float ZONE_EXCLUSIVITY_WEIGHT_S = 0.25f;
constexpr float IDLE_LOBBY_BIAS_S = 0.5f;
constexpr float NON_OFFICE_LOBBY_BIAS_FACTOR = 0.25f;
constexpr float INFINITE_COST = 1e18f;
constexpr int MAX_ROLLOUT_ITERATIONS = 200;

constexpr int DIRECTION_UP = 1;
constexpr int DIRECTION_DOWN = -1;
constexpr int DIRECTION_IDLE = 0;

}  // namespace smart_elevator

#endif  // SMART_ELEVATOR_CONFIG_H
