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

// Ensure 16 KB loopTask stack even when compiled from Arduino IDE
#ifdef SET_LOOP_TASK_STACK_SIZE
SET_LOOP_TASK_STACK_SIZE(LOOP_TASK_STACK_BYTES);
#endif

static WebServer server(HTTP_SERVER_PORT);
static SmartDestinationDispatchAllocator* allocator = nullptr;

static void sendJsonResponse(int status_code, const JsonDocument& doc) {
  String out;
  serializeJson(doc, out);
  server.send(status_code, "application/json", out);
}

static void sendJsonError(int status_code, const char* message) {
  JsonDocument err;
  err["error"] = message;
  sendJsonResponse(status_code, err);
}

static bool tryReadStrictInt(JsonVariantConst var, int& out_val) {
  if (var.isNull() || var.is<bool>() || var.is<const char*>()) {
    return false;
  }
  if (var.is<int>()) {
    out_val = var.as<int>();
    return true;
  }
  return false;
}

static bool tryReadStrictFloat(JsonVariantConst var, float& out_val) {
  if (var.isNull() || var.is<bool>() || var.is<const char*>()) {
    return false;
  }
  if (var.is<float>() || var.is<double>() || var.is<int>()) {
    float val = var.as<float>();
    if (std::isfinite(val)) {
      out_val = val;
      return true;
    }
  }
  return false;
}

static bool parseJsonBody(JsonDocument& doc) {
  if (!server.hasArg("plain")) {
    sendJsonError(HTTP_STATUS_BAD_REQUEST, "Missing JSON body");
    return false;
  }
  const String& body = server.arg("plain");
  if (body.length() == 0 || body.length() > MAX_HTTP_BODY_BYTES) {
    sendJsonError(HTTP_STATUS_BAD_REQUEST, "Empty or oversized JSON body");
    return false;
  }
  DeserializationError parse_err = deserializeJson(doc, body);
  if (parse_err) {
    sendJsonError(HTTP_STATUS_BAD_REQUEST, parse_err.c_str());
    return false;
  }
  return true;
}

static bool parseFloorSpec(JsonVariantConst floors_var, ElevatorSpec& out_spec) {
  if (floors_var.is<JsonObjectConst>()) {
    if (!tryReadStrictInt(floors_var["min"], out_spec.min_floor) ||
        !tryReadStrictInt(floors_var["max"], out_spec.max_floor) ||
        out_spec.max_floor < out_spec.min_floor) {
      return false;
    }
    out_spec.is_range = true;
    out_spec.explicit_floor_count = 0;
    return true;
  }
  if (floors_var.is<JsonArrayConst>()) {
    JsonArrayConst fl_arr = floors_var.as<JsonArrayConst>();
    if (fl_arr.size() == 0 ||
        fl_arr.size() > static_cast<size_t>(MAX_FLOORS_PER_ELEVATOR)) {
      return false;
    }
    out_spec.is_range = false;
    out_spec.explicit_floor_count = 0;
    for (JsonVariantConst fl : fl_arr) {
      int fl_val = 0;
      if (!tryReadStrictInt(fl, fl_val)) {
        return false;
      }
      for (int prev = 0; prev < out_spec.explicit_floor_count; ++prev) {
        if (out_spec.explicit_floors[prev] == fl_val) {
          return false;
        }
      }
      out_spec.explicit_floors[out_spec.explicit_floor_count++] = fl_val;
    }
    return true;
  }
  return false;
}

static bool elevatorFloorsSubsetOfBuilding(
    const ElevatorSpec& elev,
    const ElevatorSpec& building_bounds) {
  if (elev.is_range) {
    for (int fl = elev.min_floor; fl <= elev.max_floor; ++fl) {
      if (!building_bounds.servesFloor(fl)) {
        return false;
      }
    }
    return true;
  }
  for (int i = 0; i < elev.explicit_floor_count; ++i) {
    if (!building_bounds.servesFloor(elev.explicit_floors[i])) {
      return false;
    }
  }
  return true;
}

static void handleHealth() {
  JsonDocument doc;
  doc["status"] = "ok";
  doc["mode"] = "esp32_hardware";
  doc["algorithm"] = "smart_dd";
  doc["initialized"] = (allocator != nullptr && allocator->isInitialized());
  doc["elevators"] = (allocator != nullptr ? allocator->elevatorCount() : 0);
  sendJsonResponse(HTTP_STATUS_OK, doc);
}

static void handleNotFound() {
  sendJsonError(HTTP_STATUS_NOT_FOUND, "Endpoint not found");
}

static void handleInit() {
  if (allocator == nullptr) {
    sendJsonError(
        HTTP_STATUS_INTERNAL_ERROR, "Allocator unavailable (out of heap memory)");
    return;
  }

  JsonDocument doc;
  if (!parseJsonBody(doc)) {
    return;
  }

  JsonObjectConst building = doc["building"];
  ElevatorSpec building_floors{};
  if (building.isNull() || !parseFloorSpec(building["floors"], building_floors)) {
    sendJsonError(
        HTTP_STATUS_UNPROCESSABLE, "Invalid or missing building.floors");
    return;
  }

  JsonArrayConst elev_arr = building["elevators"].as<JsonArrayConst>();
  if (elev_arr.isNull() || elev_arr.size() == 0 ||
      elev_arr.size() > static_cast<size_t>(MAX_ELEVATORS)) {
    sendJsonError(
        HTTP_STATUS_UNPROCESSABLE, "Invalid or oversized elevators array");
    return;
  }

  BuildingMetaSpec meta{};
  if (!building["metadata"].isNull()) {
    JsonObjectConst meta_obj = building["metadata"];
    if (!meta_obj["lobby_floor"].isNull()) {
      if (!tryReadStrictInt(meta_obj["lobby_floor"], meta.lobby_floor) ||
          !building_floors.servesFloor(meta.lobby_floor)) {
        sendJsonError(
            HTTP_STATUS_UNPROCESSABLE,
            "metadata.lobby_floor must be an integer in building.floors");
        return;
      }
      meta.has_lobby_floor = true;
    }
    if (!meta_obj["building_type"].isNull()) {
      const char* btype = meta_obj["building_type"].as<const char*>();
      meta.is_office = (btype != nullptr && std::strcmp(btype, "office") == 0);
    }
  }

  const int elev_count = static_cast<int>(elev_arr.size());
  std::unique_ptr<ElevatorSpec[]> specs(
      new (std::nothrow) ElevatorSpec[elev_count]());
  if (!specs) {
    sendJsonError(
        HTTP_STATUS_INTERNAL_ERROR, "Out of heap memory while parsing elevators");
    return;
  }

  int count = 0;
  for (JsonObjectConst elev_obj : elev_arr) {
    ElevatorSpec& spec = specs[count];
    spec = ElevatorSpec{};
    const char* id_str = elev_obj["id"].as<const char*>();
    if (id_str == nullptr || id_str[0] == '\0' ||
        std::strlen(id_str) >= static_cast<size_t>(MAX_ID_LENGTH)) {
      sendJsonError(
          HTTP_STATUS_UNPROCESSABLE,
          "Elevator id must be non-empty and shorter than MAX_ID_LENGTH");
      return;
    }
    std::strncpy(spec.id, id_str, MAX_ID_LENGTH - 1);
    for (int prev = 0; prev < count; ++prev) {
      if (std::strcmp(specs[prev].id, spec.id) == 0) {
        sendJsonError(HTTP_STATUS_UNPROCESSABLE, "Duplicate elevator id");
        return;
      }
    }

    if (!parseFloorSpec(elev_obj["floors"], spec) ||
        !elevatorFloorsSubsetOfBuilding(spec, building_floors)) {
      sendJsonError(
          HTTP_STATUS_UNPROCESSABLE,
          "Invalid elevator floors or floor outside building.floors");
      return;
    }

    JsonObjectConst boarding = elev_obj["boarding_time_s"];
    if (boarding.isNull() ||
        !tryReadStrictInt(elev_obj["initial_floor"], spec.initial_floor) ||
        !tryReadStrictFloat(elev_obj["max_weight_kg"], spec.max_weight_kg) ||
        !tryReadStrictInt(elev_obj["max_persons"], spec.max_persons) ||
        !tryReadStrictFloat(elev_obj["door_open_s"], spec.door_open_s) ||
        !tryReadStrictFloat(elev_obj["door_close_s"], spec.door_close_s) ||
        !tryReadStrictFloat(
            elev_obj["max_speed_floors_per_s"], spec.max_speed_floors_per_s) ||
        !tryReadStrictFloat(
            elev_obj["acceleration_floors_per_s2"],
            spec.acceleration_floors_per_s2) ||
        !tryReadStrictFloat(boarding["mean"], spec.boarding.mean_s) ||
        !tryReadStrictFloat(boarding["std"], spec.boarding.std_s) ||
        !tryReadStrictFloat(boarding["min"], spec.boarding.min_s)) {
      sendJsonError(
          HTTP_STATUS_UNPROCESSABLE,
          "Missing or invalid elevator numeric fields");
      return;
    }

    if (!spec.servesFloor(spec.initial_floor) || !(spec.max_weight_kg > 0.0f) ||
        spec.max_persons < 1 || spec.door_open_s < 0.0f ||
        spec.door_close_s < 0.0f || !(spec.max_speed_floors_per_s > 0.0f) ||
        !(spec.acceleration_floors_per_s2 > 0.0f) ||
        !(spec.boarding.mean_s > 0.0f) || spec.boarding.std_s < 0.0f ||
        spec.boarding.min_s < 0.0f ||
        spec.boarding.min_s > spec.boarding.mean_s) {
      sendJsonError(
          HTTP_STATUS_UNPROCESSABLE,
          "Invalid elevator kinematics, capacity, or initial_floor");
      return;
    }
    count++;
  }

  if (!allocator->initialize(specs.get(), count, meta)) {
    sendJsonError(HTTP_STATUS_UNPROCESSABLE, "Failed to initialize allocator");
    return;
  }

  const char* bname = building["name"].as<const char*>();
  Serial.printf(
      "[ESP32-S3] INIT building='%s' elevators=%d\n",
      bname != nullptr ? bname : "unknown",
      count);

  JsonDocument resp;
  resp["status"] = "initialized";
  resp["elevators"] = count;
  sendJsonResponse(HTTP_STATUS_OK, resp);
}

static void handleAllocate() {
  if (allocator == nullptr) {
    sendJsonError(
        HTTP_STATUS_INTERNAL_ERROR, "Allocator unavailable (out of heap memory)");
    return;
  }
  if (!allocator->isInitialized()) {
    sendJsonError(
        HTTP_STATUS_BAD_REQUEST, "ESP32 not initialized. Call POST /init first.");
    return;
  }

  JsonDocument doc;
  if (!parseJsonBody(doc)) {
    return;
  }

  RequestMsg req{};
  const char* req_id = doc["request_id"].as<const char*>();
  if (req_id == nullptr || req_id[0] == '\0' ||
      std::strlen(req_id) >= static_cast<size_t>(MAX_ID_LENGTH) ||
      !tryReadStrictFloat(doc["time_s"], req.time_s) ||
      !tryReadStrictInt(doc["src"], req.src) ||
      !tryReadStrictInt(doc["dst"], req.dst)) {
    sendJsonError(
        HTTP_STATUS_UNPROCESSABLE,
        "Invalid or missing Request fields (request_id, time_s, src, dst)");
    return;
  }
  std::strncpy(req.request_id, req_id, MAX_ID_LENGTH - 1);

  if (req.time_s < 0.0f || req.src == req.dst) {
    sendJsonError(
        HTTP_STATUS_UNPROCESSABLE,
        "Invalid Request: time_s must be >= 0 and src != dst");
    return;
  }

  const unsigned long t0_us = micros();
  ResponseMsg result = allocator->allocate(req);
  const unsigned long dt_us = micros() - t0_us;
  if (!result.ok) {
    sendJsonError(HTTP_STATUS_UNPROCESSABLE, "No eligible elevator serves trip");
    return;
  }

  Serial.printf(
      "[ESP32-S3] ALLOC %s (F%d->F%d @ %.2fs) -> %s (%lu us)\n",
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
  sendJsonResponse(HTTP_STATUS_OK, resp);
}

static void handleState() {
  if (allocator == nullptr) {
    sendJsonError(
        HTTP_STATUS_INTERNAL_ERROR, "Allocator unavailable (out of heap memory)");
    return;
  }
  if (!allocator->isInitialized()) {
    sendJsonError(
        HTTP_STATUS_BAD_REQUEST, "ESP32 not initialized. Call POST /init first.");
    return;
  }

  JsonDocument doc;
  if (!parseJsonBody(doc)) {
    return;
  }

  ElevatorStateMsg msg{};
  const char* eid = doc["elevator_id"].as<const char*>();
  if (eid == nullptr || eid[0] == '\0' ||
      std::strlen(eid) >= static_cast<size_t>(MAX_ID_LENGTH) ||
      !tryReadStrictFloat(doc["time_s"], msg.time_s) ||
      !tryReadStrictInt(doc["floor"], msg.floor) ||
      !doc["queue"].is<JsonArrayConst>()) {
    sendJsonError(
        HTTP_STATUS_UNPROCESSABLE, "Missing or invalid ElevatorState fields");
    return;
  }
  std::strncpy(msg.elevator_id, eid, MAX_ID_LENGTH - 1);
  if (msg.time_s < 0.0f) {
    sendJsonError(HTTP_STATUS_UNPROCESSABLE, "ElevatorState time_s must be >= 0");
    return;
  }

  JsonArrayConst q_arr = doc["queue"].as<JsonArrayConst>();
  if (q_arr.size() > static_cast<size_t>(MAX_QUEUE_STOPS)) {
    sendJsonError(
        HTTP_STATUS_UNPROCESSABLE, "ElevatorState queue exceeds MAX_QUEUE_STOPS");
    return;
  }
  msg.queue_count = 0;
  for (JsonVariantConst item : q_arr) {
    int stop_fl = 0;
    if (!tryReadStrictInt(item, stop_fl)) {
      sendJsonError(
          HTTP_STATUS_UNPROCESSABLE, "ElevatorState queue entries must be ints");
      return;
    }
    msg.queue[msg.queue_count++] = stop_fl;
  }

  if (!doc["persons"].isNull()) {
    if (!tryReadStrictInt(doc["persons"], msg.persons) || msg.persons < 0) {
      sendJsonError(
          HTTP_STATUS_UNPROCESSABLE, "ElevatorState persons must be int >= 0");
      return;
    }
    msg.has_persons = true;
  }
  if (!doc["load_kg"].isNull()) {
    if (!tryReadStrictFloat(doc["load_kg"], msg.load_kg) || msg.load_kg < 0.0f) {
      sendJsonError(
          HTTP_STATUS_UNPROCESSABLE, "ElevatorState load_kg must be >= 0");
      return;
    }
    msg.has_load_kg = true;
  }

  if (!allocator->updateState(msg)) {
    sendJsonError(
        HTTP_STATUS_UNPROCESSABLE, "Unknown elevator_id in ElevatorState");
    return;
  }

  Serial.printf(
      "[ESP32-S3] STATE %s @ F%d t=%.2fs q=%d pax=%d\n",
      msg.elevator_id,
      msg.floor,
      msg.time_s,
      msg.queue_count,
      msg.has_persons ? msg.persons : UNKNOWN_PERSONS_SENTINEL);

  JsonDocument resp;
  resp["status"] = "updated";
  sendJsonResponse(HTTP_STATUS_OK, resp);
}

static unsigned long last_wifi_retry_ms = 0;
static bool was_wifi_connected = false;

static bool connectToWiFi(bool verbose_scan) {
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.setSleep(false);
  WiFi.disconnect(false);
  delay(WIFI_DISCONNECT_SETTLE_DELAY_MS);
  WiFi.setTxPower(WIFI_TX_POWER_LEVEL);

  if (verbose_scan) {
    Serial.printf(
        "[WIFI] Compiled SSID: '%s' (password length: %u)\n",
        WIFI_SSID,
        static_cast<unsigned>(std::strlen(WIFI_PASSWORD)));
    Serial.println("[WIFI] Scanning 2.4GHz networks...");
    Serial.flush();
    int found = WiFi.scanNetworks();
    Serial.printf("[WIFI] Scan found %d networks:\n", found);
    for (int i = 0; i < found; ++i) {
      Serial.printf(
          "  - '%s' (RSSI %d, ch %d, enc %d)\n",
          WiFi.SSID(i).c_str(),
          static_cast<int>(WiFi.RSSI(i)),
          static_cast<int>(WiFi.channel(i)),
          static_cast<int>(WiFi.encryptionType(i)));
    }
    WiFi.scanDelete();
    Serial.flush();
  }

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  WiFi.setTxPower(WIFI_TX_POWER_LEVEL);
  Serial.printf("[WIFI] Connecting to '%s'", WIFI_SSID);

  uint16_t attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < WIFI_MAX_CONNECT_ATTEMPTS) {
    delay(WIFI_CONNECT_RETRY_DELAY_MS);
    Serial.print(".");
    attempts++;
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    was_wifi_connected = true;
    Serial.print("WiFi Connected! ESP32-S3 Base URL: http://");
    Serial.println(WiFi.localIP());
    Serial.flush();
    return true;
  }

  was_wifi_connected = false;
  Serial.printf(
      "[WIFI] Attempt failed (status=%d).\n",
      static_cast<int>(WiFi.status()));
  Serial.flush();
  return false;
}

static void printWiFiStatus() {
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("[WIFI] Connected. ESP32-S3 Base URL: http://");
    Serial.println(WiFi.localIP());
  } else {
    Serial.printf(
        "[WIFI] Not connected yet (status=%d). Background retry is active.\n",
        static_cast<int>(WiFi.status()));
  }
  Serial.flush();
}

/**
 * Built-in Serial loopback self-test invoked by sending "TEST" over USB Serial.
 */
static void runSerialSelfTest() {
  Serial.println("[SELF-TEST] Running onboard SmartDestinationDispatch test...");
  ElevatorSpec specs[SELF_TEST_ELEVATOR_COUNT];
  specs[0] = ElevatorSpec{};
  std::strncpy(specs[0].id, "E1", MAX_ID_LENGTH - 1);
  specs[0].is_range = true;
  specs[0].min_floor = SELF_TEST_E1_MIN_FLOOR;
  specs[0].max_floor = SELF_TEST_E1_MAX_FLOOR;
  specs[0].initial_floor = SELF_TEST_LOBBY_FLOOR;

  specs[1] = ElevatorSpec{};
  std::strncpy(specs[1].id, "E2", MAX_ID_LENGTH - 1);
  specs[1].is_range = true;
  specs[1].min_floor = SELF_TEST_E2_MIN_FLOOR;
  specs[1].max_floor = SELF_TEST_E2_MAX_FLOOR;
  specs[1].initial_floor = SELF_TEST_E2_INITIAL_FLOOR;

  BuildingMetaSpec meta{};
  meta.has_lobby_floor = true;
  meta.lobby_floor = SELF_TEST_LOBBY_FLOOR;
  meta.is_office = true;

  // Allocate temporarily on heap (and free immediately) to avoid ~68 KB static .bss DRAM
  SmartDestinationDispatchAllocator* test_alloc =
      new (std::nothrow) SmartDestinationDispatchAllocator();
  if (test_alloc == nullptr) {
    Serial.println("[SELF-TEST] Out of heap memory.");
    return;
  }
  test_alloc->initialize(specs, SELF_TEST_ELEVATOR_COUNT, meta);

  RequestMsg req{};
  std::strncpy(req.request_id, "SELF_R1", MAX_ID_LENGTH - 1);
  req.time_s = SELF_TEST_REQUEST_TIME_S;
  req.src = SELF_TEST_REQUEST_SRC;
  req.dst = SELF_TEST_REQUEST_DST;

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
  Serial.setTimeout(SERIAL_READ_TIMEOUT_MS);
  delay(BOOT_SETTLE_DELAY_MS);
  Serial.println("\n=== Smart Elevator ESP32-S3 Allocator (Smart DD) ===");

  allocator = new (std::nothrow) SmartDestinationDispatchAllocator();
  if (allocator == nullptr) {
    Serial.println(
        "[ERROR] Failed to allocate SmartDestinationDispatchAllocator on heap!");
  }

  for (uint8_t round = 1; round <= WIFI_BOOT_MAX_ROUNDS; ++round) {
    Serial.printf(
        "[WIFI] Auto-connect attempt %u/%u...\n", round, WIFI_BOOT_MAX_ROUNDS);
    if (connectToWiFi(false)) {
      break;
    }
    delay(WIFI_BOOT_ROUND_DELAY_MS);
  }
  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf(
        "[WIFI] Still offline; retrying automatically every %lus. Commands: IP, WIFI, TEST.\n",
        static_cast<unsigned long>(WIFI_AUTO_RETRY_INTERVAL_MS / MS_PER_SECOND));
  }
  last_wifi_retry_ms = millis();

  server.on("/health", HTTP_GET, handleHealth);
  server.on("/init", HTTP_POST, handleInit);
  server.on("/allocate", HTTP_POST, handleAllocate);
  server.on("/state", HTTP_POST, handleState);
  server.onNotFound(handleNotFound);
  server.begin();
  Serial.printf(
      "HTTP REST server listening on port %u.\n",
      static_cast<unsigned>(HTTP_SERVER_PORT));
  Serial.println("Ready. Commands: IP | WIFI | TEST");
  Serial.flush();
}

void loop() {
  server.handleClient();

  if (WiFi.status() == WL_CONNECTED) {
    if (!was_wifi_connected) {
      was_wifi_connected = true;
      Serial.print("[WIFI] Connected! ESP32-S3 Base URL: http://");
      Serial.println(WiFi.localIP());
      Serial.flush();
    }
  } else {
    if (was_wifi_connected) {
      was_wifi_connected = false;
      Serial.println("[WIFI] Connection lost. Retrying automatically...");
      Serial.flush();
    }
    if (millis() - last_wifi_retry_ms >= WIFI_AUTO_RETRY_INTERVAL_MS) {
      last_wifi_retry_ms = millis();
      Serial.printf("[WIFI] Background reconnect to '%s'...\n", WIFI_SSID);
      WiFi.disconnect(false);
      WiFi.setTxPower(WIFI_TX_POWER_LEVEL);
      WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
      WiFi.setTxPower(WIFI_TX_POWER_LEVEL);
    }
  }

  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd.equalsIgnoreCase("TEST")) {
      runSerialSelfTest();
    } else if (cmd.equalsIgnoreCase("WIFI")) {
      connectToWiFi(true);
    } else if (cmd.equalsIgnoreCase("IP")) {
      printWiFiStatus();
    }
  }
}