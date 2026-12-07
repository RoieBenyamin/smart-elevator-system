#include <Arduino.h>
#include <ArduinoJson.h>
#include <WebServer.h>
#include <WiFi.h>

#include "config.h"
#include "models.h"
#include "smart_dd.h"

using namespace smart_elevator;

static WebServer server(HTTP_SERVER_PORT);
static SmartDestinationDispatchAllocator allocator;

static void sendJsonResponse(int status_code, const JsonDocument& doc) {
  String out;
  serializeJson(doc, out);
  server.send(status_code, "application/json", out);
}

static void handleHealth() {
  JsonDocument doc;
  doc["status"] = "ok";
  doc["mode"] = "esp32_hardware";
  doc["algorithm"] = "smart_dd";
  doc["initialized"] = allocator.isInitialized();
  doc["elevators"] = allocator.elevatorCount();
  sendJsonResponse(200, doc);
}

static void handleInit() {
  if (!server.hasArg("plain")) {
    JsonDocument err;
    err["error"] = "Missing JSON body";
    sendJsonResponse(400, err);
    return;
  }

  JsonDocument doc;
  DeserializationError parse_err = deserializeJson(doc, server.arg("plain"));
  if (parse_err) {
    JsonDocument err;
    err["error"] = parse_err.c_str();
    sendJsonResponse(400, err);
    return;
  }

  JsonObject building = doc["building"];
  JsonArray elev_arr = building["elevators"].as<JsonArray>();
  if (elev_arr.isNull() || elev_arr.size() == 0 ||
      elev_arr.size() > static_cast<size_t>(MAX_ELEVATORS)) {
    JsonDocument err;
    err["error"] = "Invalid or oversized elevators array";
    sendJsonResponse(422, err);
    return;
  }

  BuildingMetaSpec meta{};
  if (!building["metadata"].isNull()) {
    JsonObject meta_obj = building["metadata"];
    if (!meta_obj["lobby_floor"].isNull()) {
      meta.has_lobby_floor = true;
      meta.lobby_floor = meta_obj["lobby_floor"].as<int>();
    }
    if (!meta_obj["building_type"].isNull()) {
      const char* btype = meta_obj["building_type"].as<const char*>();
      meta.is_office = (btype != nullptr && std::strcmp(btype, "office") == 0);
    }
  }

  // Stored in static DRAM (not loopTask stack) to prevent ESP32 stack overflow
  static ElevatorSpec specs[MAX_ELEVATORS];
  int count = 0;
  for (JsonObject elev_obj : elev_arr) {
    ElevatorSpec& spec = specs[count++];
    spec = ElevatorSpec{};
    const char* id_str = elev_obj["id"].as<const char*>();
    if (id_str != nullptr) {
      std::strncpy(spec.id, id_str, MAX_ID_LENGTH - 1);
    }

    JsonVariant floors_var = elev_obj["floors"];
    if (floors_var.is<JsonObject>()) {
      spec.is_range = true;
      spec.min_floor = floors_var["min"].as<int>();
      spec.max_floor = floors_var["max"].as<int>();
    } else if (floors_var.is<JsonArray>()) {
      spec.is_range = false;
      spec.explicit_floor_count = 0;
      for (JsonVariant fl : floors_var.as<JsonArray>()) {
        if (spec.explicit_floor_count < MAX_FLOORS_PER_ELEVATOR) {
          spec.explicit_floors[spec.explicit_floor_count++] = fl.as<int>();
        }
      }
    }

    spec.initial_floor = elev_obj["initial_floor"].as<int>();
    spec.max_weight_kg = elev_obj["max_weight_kg"].as<float>();
    spec.max_persons = elev_obj["max_persons"].as<int>();
    spec.door_open_s = elev_obj["door_open_s"].as<float>();
    spec.door_close_s = elev_obj["door_close_s"].as<float>();
    spec.max_speed_floors_per_s = elev_obj["max_speed_floors_per_s"].as<float>();
    spec.acceleration_floors_per_s2 =
        elev_obj["acceleration_floors_per_s2"].as<float>();
    spec.boarding.mean_s = elev_obj["boarding_time_s"]["mean"].as<float>();
    spec.boarding.std_s = elev_obj["boarding_time_s"]["std"].as<float>();
    spec.boarding.min_s = elev_obj["boarding_time_s"]["min"].as<float>();
  }

  if (!allocator.initialize(specs, count, meta)) {
    JsonDocument err;
    err["error"] = "Failed to initialize allocator";
    sendJsonResponse(422, err);
    return;
  }

  JsonDocument resp;
  resp["status"] = "initialized";
  resp["elevators"] = count;
  sendJsonResponse(200, resp);
}

static void handleAllocate() {
  if (!allocator.isInitialized()) {
    JsonDocument err;
    err["error"] = "ESP32 not initialized. Call POST /init first.";
    sendJsonResponse(400, err);
    return;
  }

  JsonDocument doc;
  if (deserializeJson(doc, server.arg("plain"))) {
    JsonDocument err;
    err["error"] = "Invalid Request JSON";
    sendJsonResponse(400, err);
    return;
  }

  RequestMsg req{};
  const char* req_id = doc["request_id"].as<const char*>();
  if (req_id != nullptr) {
    std::strncpy(req.request_id, req_id, MAX_ID_LENGTH - 1);
  }
  req.time_s = doc["time_s"].as<float>();
  req.src = doc["src"].as<int>();
  req.dst = doc["dst"].as<int>();

  ResponseMsg result = allocator.allocate(req);
  if (!result.ok) {
    JsonDocument err;
    err["error"] = "No eligible elevator serves trip";
    sendJsonResponse(422, err);
    return;
  }

  // Exact CONTRACT.md Section 10 Response (zero extra keys)
  JsonDocument resp;
  resp["request_id"] = result.request_id;
  resp["elevator_id"] = result.elevator_id;
  sendJsonResponse(200, resp);
}

static void handleState() {
  if (!allocator.isInitialized()) {
    JsonDocument err;
    err["error"] = "ESP32 not initialized. Call POST /init first.";
    sendJsonResponse(400, err);
    return;
  }

  JsonDocument doc;
  if (deserializeJson(doc, server.arg("plain"))) {
    JsonDocument err;
    err["error"] = "Invalid ElevatorState JSON";
    sendJsonResponse(400, err);
    return;
  }

  ElevatorStateMsg msg{};
  const char* eid = doc["elevator_id"].as<const char*>();
  if (eid != nullptr) {
    std::strncpy(msg.elevator_id, eid, MAX_ID_LENGTH - 1);
  }
  msg.time_s = doc["time_s"].as<float>();
  msg.floor = doc["floor"].as<int>();

  JsonArray q_arr = doc["queue"].as<JsonArray>();
  msg.queue_count = 0;
  for (JsonVariant item : q_arr) {
    if (msg.queue_count < MAX_QUEUE_STOPS) {
      msg.queue[msg.queue_count++] = item.as<int>();
    }
  }

  if (!doc["persons"].isNull()) {
    msg.has_persons = true;
    msg.persons = doc["persons"].as<int>();
  }
  if (!doc["load_kg"].isNull()) {
    msg.has_load_kg = true;
    msg.load_kg = doc["load_kg"].as<float>();
  }

  allocator.updateState(msg);

  JsonDocument resp;
  resp["status"] = "updated";
  sendJsonResponse(200, resp);
}

/**
 * Built-in Serial loopback self-test invoked by sending "TEST" over USB Serial.
 */
static void runSerialSelfTest() {
  Serial.println("[SELF-TEST] Running onboard SmartDestinationDispatch test...");
  static ElevatorSpec specs[2];
  specs[0] = ElevatorSpec{};
  std::strncpy(specs[0].id, "E1", MAX_ID_LENGTH - 1);
  specs[0].is_range = true;
  specs[0].min_floor = -2;
  specs[0].max_floor = 20;
  specs[0].initial_floor = 0;

  specs[1] = ElevatorSpec{};
  std::strncpy(specs[1].id, "E2", MAX_ID_LENGTH - 1);
  specs[1].is_range = true;
  specs[1].min_floor = 10;
  specs[1].max_floor = 20;
  specs[1].initial_floor = 10;

  BuildingMetaSpec meta{};
  meta.has_lobby_floor = true;
  meta.lobby_floor = 0;
  meta.is_office = true;

  static SmartDestinationDispatchAllocator test_alloc;
  test_alloc.initialize(specs, 2, meta);

  RequestMsg req{};
  std::strncpy(req.request_id, "SELF_R1", MAX_ID_LENGTH - 1);
  req.time_s = 1.0f;
  req.src = 0;
  req.dst = 7;

  ResponseMsg r = test_alloc.allocate(req);
  Serial.printf(
      "[SELF-TEST] %s -> %s (ok=%d)\n",
      r.request_id,
      r.elevator_id,
      static_cast<int>(r.ok));
}

void setup() {
  Serial.begin(SERIAL_BAUD_RATE);
  delay(200);
  Serial.println("\n=== Smart Elevator ESP32 Allocator (Smart DD) ===");

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.printf("Connecting to WiFi '%s'", WIFI_SSID);

  uint16_t attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < WIFI_MAX_CONNECT_ATTEMPTS) {
    delay(WIFI_CONNECT_RETRY_DELAY_MS);
    Serial.print(".");
    attempts++;
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("WiFi Connected! ESP32 Base URL: http://");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("WiFi connection timed out. Type TEST in Serial Monitor for offline self-test.");
  }

  server.on("/health", HTTP_GET, handleHealth);
  server.on("/init", HTTP_POST, handleInit);
  server.on("/allocate", HTTP_POST, handleAllocate);
  server.on("/state", HTTP_POST, handleState);
  server.begin();
  Serial.println("HTTP REST server listening on port 80.");
}

void loop() {
  server.handleClient();

  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd.equalsIgnoreCase("TEST")) {
      runSerialSelfTest();
    }
  }
}
