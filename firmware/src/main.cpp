#include <Arduino.h>
#include <ArduinoJson.h>
#include <WebServer.h>
#include <WiFi.h>
#include <cmath>
#include <cstring>
#include <memory>
#include <new>

#include "config.h"
#include "models.h"
#include "smart_dd.h"

using namespace smart_elevator;

static WebServer server(HTTP_SERVER_PORT);
static SmartDestinationDispatchAllocator* allocator = nullptr;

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
  doc["initialized"] = (allocator != nullptr && allocator->isInitialized());
  doc["elevators"] = (allocator != nullptr ? allocator->elevatorCount() : 0);
  sendJsonResponse(200, doc);
}

static void handleInit() {
  if (allocator == nullptr) {
    JsonDocument err;
    err["error"] = "Allocator unavailable (out of heap memory)";
    sendJsonResponse(500, err);
    return;
  }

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

  // Temporary RAII heap buffer sized to incoming elevators (avoids static .dram0.bss & stack overflow)
  const int elev_count = static_cast<int>(elev_arr.size());
  std::unique_ptr<ElevatorSpec[]> specs(
      new (std::nothrow) ElevatorSpec[elev_count]());
  if (!specs) {
    JsonDocument err;
    err["error"] = "Out of heap memory while parsing elevators";
    sendJsonResponse(500, err);
    return;
  }
  int count = 0;
  for (JsonObject elev_obj : elev_arr) {
    ElevatorSpec& spec = specs[count];
    spec = ElevatorSpec{};
    const char* id_str = elev_obj["id"].as<const char*>();
    if (id_str == nullptr || id_str[0] == '\0') {
      JsonDocument err;
      err["error"] = "Elevator id must be a non-empty string";
      sendJsonResponse(422, err);
      return;
    }
    std::strncpy(spec.id, id_str, MAX_ID_LENGTH - 1);
    for (int prev = 0; prev < count; ++prev) {
      if (std::strcmp(specs[prev].id, spec.id) == 0) {
        JsonDocument err;
        err["error"] = "Duplicate elevator id";
        sendJsonResponse(422, err);
        return;
      }
    }

    JsonVariant floors_var = elev_obj["floors"];
    if (floors_var.is<JsonObject>()) {
      if (floors_var["min"].isNull() || floors_var["max"].isNull()) {
        JsonDocument err;
        err["error"] = "Floors range requires min and max";
        sendJsonResponse(422, err);
        return;
      }
      spec.is_range = true;
      spec.min_floor = floors_var["min"].as<int>();
      spec.max_floor = floors_var["max"].as<int>();
      if (spec.max_floor < spec.min_floor) {
        JsonDocument err;
        err["error"] = "Floors range requires max >= min";
        sendJsonResponse(422, err);
        return;
      }
    } else if (floors_var.is<JsonArray>()) {
      JsonArray fl_arr = floors_var.as<JsonArray>();
      if (fl_arr.size() == 0 ||
          fl_arr.size() > static_cast<size_t>(MAX_FLOORS_PER_ELEVATOR)) {
        JsonDocument err;
        err["error"] = "Floors array empty or exceeds MAX_FLOORS_PER_ELEVATOR";
        sendJsonResponse(422, err);
        return;
      }
      spec.is_range = false;
      spec.explicit_floor_count = 0;
      for (JsonVariant fl : fl_arr) {
        spec.explicit_floors[spec.explicit_floor_count++] = fl.as<int>();
      }
    } else {
      JsonDocument err;
      err["error"] = "Elevator floors must be an object {min,max} or array";
      sendJsonResponse(422, err);
      return;
    }

    if (elev_obj["initial_floor"].isNull() ||
        !elev_obj["boarding_time_s"].is<JsonObject>()) {
      JsonDocument err;
      err["error"] = "Missing initial_floor or boarding_time_s";
      sendJsonResponse(422, err);
      return;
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

    if (!spec.servesFloor(spec.initial_floor) ||
        !std::isfinite(spec.max_weight_kg) || !(spec.max_weight_kg > 0.0f) ||
        spec.max_persons < 1 ||
        !std::isfinite(spec.door_open_s) || spec.door_open_s < 0.0f ||
        !std::isfinite(spec.door_close_s) || spec.door_close_s < 0.0f ||
        !std::isfinite(spec.max_speed_floors_per_s) ||
        !(spec.max_speed_floors_per_s > 0.0f) ||
        !std::isfinite(spec.acceleration_floors_per_s2) ||
        !(spec.acceleration_floors_per_s2 > 0.0f) ||
        !std::isfinite(spec.boarding.mean_s) || !(spec.boarding.mean_s > 0.0f) ||
        !std::isfinite(spec.boarding.std_s) || spec.boarding.std_s < 0.0f ||
        !std::isfinite(spec.boarding.min_s) || spec.boarding.min_s < 0.0f ||
        spec.boarding.min_s > spec.boarding.mean_s) {
      JsonDocument err;
      err["error"] = "Invalid elevator kinematics, capacity, or initial_floor";
      sendJsonResponse(422, err);
      return;
    }
    count++;
  }

  if (!allocator->initialize(specs.get(), count, meta)) {
    JsonDocument err;
    err["error"] = "Failed to initialize allocator";
    sendJsonResponse(422, err);
    return;
  }

  const char* bname = building["name"].as<const char*>();
  Serial.printf(
      "[ESP32] INIT building='%s' elevators=%d\n",
      bname != nullptr ? bname : "unknown",
      count);

  JsonDocument resp;
  resp["status"] = "initialized";
  resp["elevators"] = count;
  sendJsonResponse(200, resp);
}

static void handleAllocate() {
  if (allocator == nullptr) {
    JsonDocument err;
    err["error"] = "Allocator unavailable (out of heap memory)";
    sendJsonResponse(500, err);
    return;
  }

  if (!allocator->isInitialized()) {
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
  if (req_id == nullptr || req_id[0] == '\0' || doc["time_s"].isNull() ||
      doc["src"].isNull() || doc["dst"].isNull()) {
    JsonDocument err;
    err["error"] = "Missing required Request fields (request_id, time_s, src, dst)";
    sendJsonResponse(422, err);
    return;
  }
  std::strncpy(req.request_id, req_id, MAX_ID_LENGTH - 1);
  req.time_s = doc["time_s"].as<float>();
  req.src = doc["src"].as<int>();
  req.dst = doc["dst"].as<int>();

  if (!std::isfinite(req.time_s) || req.time_s < 0.0f || req.src == req.dst) {
    JsonDocument err;
    err["error"] = "Invalid Request: time_s must be >= 0 and src != dst";
    sendJsonResponse(422, err);
    return;
  }

  const unsigned long t0_us = micros();
  ResponseMsg result = allocator->allocate(req);
  const unsigned long dt_us = micros() - t0_us;
  if (!result.ok) {
    JsonDocument err;
    err["error"] = "No eligible elevator serves trip";
    sendJsonResponse(422, err);
    return;
  }

  Serial.printf(
      "[ESP32] ALLOC %s (F%d->F%d @ %.2fs) -> %s (%lu us)\n",
      result.request_id,
      req.src,
      req.dst,
      req.time_s,
      result.elevator_id,
      dt_us);

  // Exact CONTRACT.md Section 10 Response (zero extra keys)
  JsonDocument resp;
  resp["request_id"] = result.request_id;
  resp["elevator_id"] = result.elevator_id;
  sendJsonResponse(200, resp);
}

static void handleState() {
  if (allocator == nullptr) {
    JsonDocument err;
    err["error"] = "Allocator unavailable (out of heap memory)";
    sendJsonResponse(500, err);
    return;
  }

  if (!allocator->isInitialized()) {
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
  if (eid == nullptr || eid[0] == '\0' || doc["time_s"].isNull() ||
      doc["floor"].isNull() || !doc["queue"].is<JsonArray>()) {
    JsonDocument err;
    err["error"] = "Missing required ElevatorState fields";
    sendJsonResponse(422, err);
    return;
  }
  std::strncpy(msg.elevator_id, eid, MAX_ID_LENGTH - 1);
  msg.time_s = doc["time_s"].as<float>();
  msg.floor = doc["floor"].as<int>();
  if (!std::isfinite(msg.time_s) || msg.time_s < 0.0f) {
    JsonDocument err;
    err["error"] = "ElevatorState time_s must be >= 0";
    sendJsonResponse(422, err);
    return;
  }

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

  if (!allocator->updateState(msg)) {
    JsonDocument err;
    err["error"] = "Unknown elevator_id in ElevatorState";
    sendJsonResponse(422, err);
    return;
  }

  JsonDocument resp;
  resp["status"] = "updated";
  sendJsonResponse(200, resp);
}

/**
 * Built-in Serial loopback self-test invoked by sending "TEST" over USB Serial.
 */
static void runSerialSelfTest() {
  Serial.println("[SELF-TEST] Running onboard SmartDestinationDispatch test...");
  ElevatorSpec specs[2];
  specs[0] = ElevatorSpec{};
  std::strncpy(specs[0].id, "E1", MAX_ID_LENGTH - 1);
  specs[0].is_range = true;
  specs[0].min_floor = -2;
  specs[0].max_floor = 20;
  specs[0].initial_floor = 0;

  specs[1] = ElevatorSpec{};
  std::strncpy(specs[1].id, "E2", MAX_ID_LENGTH - 1);
  specs[1].is_range = true;
  specs[1].min_floor = 0;
  specs[1].max_floor = 20;
  specs[1].initial_floor = 10;

  BuildingMetaSpec meta{};
  meta.has_lobby_floor = true;
  meta.lobby_floor = 0;
  meta.is_office = true;

  // Allocate temporarily on heap (and free immediately) to avoid wasting ~55 KB static .bss DRAM
  SmartDestinationDispatchAllocator* test_alloc =
      new (std::nothrow) SmartDestinationDispatchAllocator();
  if (test_alloc == nullptr) {
    Serial.println("[SELF-TEST] Out of heap memory.");
    return;
  }
  test_alloc->initialize(specs, 2, meta);

  RequestMsg req{};
  std::strncpy(req.request_id, "SELF_R1", MAX_ID_LENGTH - 1);
  req.time_s = 1.0f;
  req.src = 0;
  req.dst = 7;

  ResponseMsg r = test_alloc->allocate(req);
  Serial.printf(
      "[SELF-TEST] %s -> %s (ok=%d)\n",
      r.request_id,
      r.elevator_id,
      static_cast<int>(r.ok));
  delete test_alloc;
}

void setup() {
  Serial.begin(SERIAL_BAUD_RATE);
  Serial.setTimeout(50);
  delay(200);
  Serial.println("\n=== Smart Elevator ESP32 Allocator (Smart DD) ===");

  allocator = new (std::nothrow) SmartDestinationDispatchAllocator();
  if (allocator == nullptr) {
    Serial.println("[ERROR] Failed to allocate SmartDestinationDispatchAllocator on heap!");
  }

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
