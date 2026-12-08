# ESP32 Smart Elevator Allocator Firmware (`firmware/`)

This folder contains the standalone C++ implementation of **`SmartDestinationDispatchAlgorithm`** (Minimum Marginal Cost Insertion with exact trapezoidal/triangular kinematics, LOOK directional rollout, capacity enforcement, destination grouping, and `BuildingMetadata` awareness) written for the **ESP32 microcontroller** (PlatformIO / Arduino framework).

> **Verification status.** The firmware has been compiled with PlatformIO for both **ESP32-C6** (`esp32-c6-devkitm-1`: RAM `13.7%` / `44,940 B`, Flash `82.8%` / `1,085,925 B`) and classic **ESP32** (`esp32dev`: RAM `15.4%` / `50,312 B`, Flash `76.4%` / `1,001,857 B`), and verified live on a physical **ESP32-C6** board over 2.4 GHz WiFi:
> - **Bit-exact parity (Ariel Tower, 45 requests, 140 rows, 5 retries):** Byte-for-byte identical `output.csv` to Python `SmartDestinationDispatchAlgorithm` (`SHA-256: 86390e62...66e12f5`).
> - **On-chip latency (Destination Dispatch Tower, 4 cars, 45 requests):** `250–1,034 µs` per `allocate()` call (mean `756 µs`, median `822 µs`, P95 `991 µs`).
> - **Automated CI & design bounds:** Automated `pytest` runs still test the HTTP/JSON bridge via the Python mock server (`RunningESP32MockServer`) rather than compiling C++ in CI. Known C++ differences from Python: uses `float` instead of `double`, caps tracked active passengers at `MAX_ACTIVE_PASSENGERS = 64` per car and served floors at `MAX_FLOORS_PER_ELEVATOR = 64`, and relies on the PC client (`ContractValidator`) to reject extra JSON keys before sending.

To avoid ESP32 `dram0_0_seg` static `.bss` overflow and Arduino `loopTask` stack overflow, `SmartDestinationDispatchAllocator` (holding `ShadowElevator` state and rollout scratchpads) is allocated **once on the heap during `setup()`** with zero per-request heap allocation/fragmentation, `handleInit()` uses a short-lived RAII heap buffer (`std::unique_ptr`) for parsing incoming `ElevatorSpec` entries, and the `loopTask` stack size is raised to 16 KB (`-DARDUINO_LOOP_STACK_SIZE=16384`).

---

## 1. WiFi HTTP/JSON REST Protocol (`CONTRACT.md` messages)

| Endpoint | Method | Payload | Response |
|---|---|---|---|
| `/health` | `GET` | None | `{"status":"ok","mode":"esp32_hardware","algorithm":"smart_dd",...}` |
| `/init` | `POST` | `SimulationConfig` JSON | `{"status":"initialized","elevators":N}` |
| `/allocate` | `POST` | `Request` JSON | `Response` JSON: `{"request_id":"R1","elevator_id":"E1"}` (zero extra keys) |
| `/state` | `POST` | `ElevatorState` JSON | `{"status":"updated"}` |

---

## 2. Hardware and WiFi Notes

- **Use a 2.4 GHz WiFi / Mobile Hotspot**: Standard ESP32 boards support **2.4 GHz WiFi only** (not 5 GHz) and cannot log into university Captive Portals / WPA2-Enterprise (`eduroam`). For classroom demos, turn on a **2.4 GHz Mobile Hotspot** (iPhone: enable *Maximize Compatibility*; Android: select *2.4 GHz band*) and connect **both your laptop and the ESP32** to it.
- **Supported Boards & USB Serial (Windows)**:
  - **ESP32-C6 (`esp32-c6-devkitm-1`)**: Uses native USB Serial/JTAG (no external UART bridge driver needed on Windows 10/11); build with `-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1` so `Serial` prints over the native USB COM port.
  - **Classic ESP32 DevKit (`esp32dev`)**: If Windows does not assign a COM port when plugging in the board, install the **CP2102** (Silicon Labs) or **CH340** USB-to-UART driver matching your board.

---

## 3. Quick-Start: Flashing with PlatformIO (Recommended)

1. Install the **PlatformIO IDE** extension in VS Code (or [PlatformIO CLI](https://platformio.org/)).
2. Set your 2.4 GHz WiFi / Hotspot credentials in [platformio.ini](platformio.ini) under `build_flags`:
   ```ini
   build_flags =
       -DCORE_DEBUG_LEVEL=1
       -DARDUINO_LOOP_STACK_SIZE=16384
       -DWIFI_SSID=\"YourHotspotName\"
       -DWIFI_PASSWORD=\"YourHotspotPassword\"
   ```
3. Plug your ESP32 board into USB, then build, flash, and open the Serial Monitor:
   ```bash
   cd firmware
   pio run -t upload
   pio device monitor -b 115200
   ```
4. Read the assigned IP address and live allocation telemetry printed in the Serial Monitor:
   ```text
   WiFi Connected! ESP32 Base URL: http://192.168.10.6
   HTTP REST server listening on port 80.
   [ESP32] INIT building='Destination Dispatch Tower (4 Cars)' elevators=4
   [ESP32] ALLOC R1 (F0->F11 @ 6.29s) -> E1 (250 us)
   ```
   *(Never commit personal WiFi credentials in `platformio.ini` to Git.)*
5. **Verify in Browser**: Open `http://<ESP32_IP>/health` in your browser and confirm you see `{"status":"ok","mode":"esp32_hardware","algorithm":"smart_dd",...}`.
6. *(Optional Offline Self-Test)*: Type `TEST` in the Serial Monitor to test `SmartDestinationDispatchAllocator` locally on the ESP32 even without WiFi.

---

## 4. Alternative: Flashing with Arduino IDE

1. Install **ESP32 board support** (*esp32 by Espressif Systems*) in Arduino Boards Manager.
2. Install **ArduinoJson (v7.x)** via Arduino Library Manager.
3. Copy all files from `firmware/include/` (`config.h`, `models.h`, `kinematics.h`, `smart_dd.h`) and `firmware/src/` (`smart_dd.cpp`, `main.cpp`) into one sketch folder named `smart_elevator_esp32/`, rename `main.cpp` to `smart_elevator_esp32.ino`, set `WIFI_SSID` and `WIFI_PASSWORD` in `config.h`, select **ESP32 Dev Module**, and click **Upload**.

---

## 5. Connecting the PC Simulator & Web GUI to the ESP32

### Option A: Real ESP32 Hardware over WiFi
With `.venv` active and `output/requests.csv` generated:
```bash
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/esp32_output.csv --algorithm esp32 --esp32-url http://<ESP32_IP>
```
Or in the **Web GUI** (`python main.py web`): select **ESP32 Remote (WiFi HTTP)**, paste `http://<ESP32_IP>`, and click **Run Simulation**.

### Option B: PC Loopback / Mock ESP32 Mode (No Hardware Connected)
Test the complete WiFi HTTP/JSON protocol locally using two terminals (with `.venv` active in both):
```bash
# Terminal 1: Start local loopback ESP32 HTTP server
python main.py esp32-mock --host 127.0.0.1 --port 8081

# Terminal 2: Run CLI simulation against http://127.0.0.1:8081
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/esp32_mock_output.csv --algorithm esp32 --esp32-url http://127.0.0.1:8081
```

---

## 6. Note on Optional BLE Transport Extension

Because `SmartDestinationDispatchAllocator` (`include/smart_dd.h` & `src/smart_dd.cpp`) is completely decoupled from `WebServer` (`src/main.cpp`), swapping WiFi HTTP for **Bluetooth Low Energy (BLE Nordic UART Service / GATT Characteristics)** only requires forwarding newline-delimited `CONTRACT.md` JSON frames from a `BLECharacteristicCallbacks::onWrite` handler into the same `allocator.initialize()` / `allocator.allocate()` / `allocator.updateState()` methods.
