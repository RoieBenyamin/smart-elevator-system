# ESP32 Smart Elevator Allocator Firmware (`firmware/`)

This folder contains the standalone C++ implementation of **`SmartDestinationDispatchAlgorithm`** (Minimum Marginal Cost Insertion with exact trapezoidal/triangular kinematics, LOOK directional rollout, capacity enforcement, destination grouping, and `BuildingMetadata` awareness) compiled for the **ESP32 microcontroller**.

The firmware exposes the exact `CONTRACT.md` HTTP/JSON endpoints over WiFi so the PC Simulator (`main.py simulate`) and animated Web GUI (`main.py web`) can offload real-time elevator allocation directly to physical ESP32 hardware.

---

## 1. WiFi HTTP/JSON REST Protocol (`CONTRACT.md` Exact)

| Endpoint | Method | Payload | Response |
|---|---|---|---|
| `/health` | `GET` | None | `{"status":"ok","mode":"esp32_hardware","algorithm":"smart_dd",...}` |
| `/init` | `POST` | Exact `SimulationConfig` JSON | `{"status":"initialized","elevators":N}` |
| `/allocate` | `POST` | Exact `Request` JSON | Exact `Response` JSON: `{"request_id":"R1","elevator_id":"E1"}` (zero extra keys) |
| `/state` | `POST` | Exact `ElevatorState` JSON | `{"status":"updated"}` |

---

## 2. Quick-Start: Flashing with PlatformIO (Recommended)

1. Install [PlatformIO CLI](https://platformio.org/) or the PlatformIO VS Code extension.
2. Set your WiFi network credentials in [platformio.ini](platformio.ini) under `build_flags`:
   ```ini
   build_flags =
       -DWIFI_SSID=\"YourNetworkName\"
       -DWIFI_PASSWORD=\"YourWiFiPassword\"
   ```
3. Plug your ESP32 board into USB, then build, flash, and open the Serial Monitor:
   ```bash
   cd firmware
   pio run -t upload
   pio device monitor -b 115200
   ```
4. Read the assigned IP address printed on the Serial Monitor:
   ```text
   WiFi Connected! ESP32 Base URL: http://192.168.1.50
   HTTP REST server listening on port 80.
   ```
5. *(Optional Offline Self-Test)*: Type `TEST` in the Serial Monitor to verify the onboard C++ `SmartDestinationDispatchAllocator` even before connecting WiFi.

---

## 3. Alternative: Flashing with Arduino IDE

1. Install **ESP32 board support** (Espressif Systems) in Arduino Boards Manager.
2. Install **ArduinoJson (v7.x)** via Arduino Library Manager.
3. Open `firmware/src/main.cpp` (with `include/` headers in the sketch folder), edit `WIFI_SSID` and `WIFI_PASSWORD` in `include/config.h`, select **ESP32 Dev Module**, and click **Upload**.

---

## 4. Connecting the PC Simulator & Web GUI to the ESP32

### Option A: Real ESP32 Hardware over WiFi
```bash
# CLI simulation delegating every Request to the ESP32 over WiFi
python main.py simulate \
  --config contracts/examples/example.config.json \
  --requests output/requests.csv \
  --output output/esp32_output.csv \
  --algorithm esp32 \
  --esp32-url http://192.168.1.50
```
Or in the **Web GUI** (`python main.py web`): select **ESP32 Remote Controller (WiFi HTTP)**, paste `http://192.168.1.50`, and click **Run Simulation**.

### Option B: PC Loopback / Mock ESP32 Mode (No Hardware Connected)
Test the complete WiFi HTTP/JSON protocol stack locally before plugging in your chip:
```bash
# Terminal 1: Start local loopback ESP32 HTTP server
python main.py esp32-mock --host 127.0.0.1 --port 8081

# Terminal 2: Run CLI simulation (or Web GUI) against http://127.0.0.1:8081
python main.py simulate \
  --config contracts/examples/example.config.json \
  --requests output/requests.csv \
  --output output/esp32_mock_output.csv \
  --algorithm esp32 \
  --esp32-url http://127.0.0.1:8081
```

---

## 5. Note on Optional BLE Transport Extension

Because `SmartDestinationDispatchAllocator` (`include/smart_dd.h` & `src/smart_dd.cpp`) is completely decoupled from `WebServer` (`src/main.cpp`), swapping WiFi HTTP for **Bluetooth Low Energy (BLE Nordic UART Service / GATT Characteristics)** only requires forwarding newline-delimited `CONTRACT.md` JSON frames from a `BLECharacteristicCallbacks::onWrite` handler into the exact same `allocator.initialize()` / `allocator.allocate()` / `allocator.updateState()` methods.
