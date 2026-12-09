# ESP32 Smart Elevator Allocator Firmware (`firmware/`)

This folder contains the standalone C++ implementation of **`SmartDestinationDispatchAlgorithm`** (Minimum Marginal Cost Insertion with exact trapezoidal/triangular kinematics, LOOK directional rollout, capacity enforcement, destination grouping, `departed_floor` motion tracking, and `BuildingMetadata` awareness) written for **ESP32-C6** and classic **ESP32** microcontrollers (PlatformIO / Arduino framework).

> **Verification Status & Memory Footprints**
> - **Latest PlatformIO compilation (zero compiler warnings):**
>   - **ESP32-C6 (`esp32-c6-devkitm-1`, default env):** RAM **`13.7%`** (`44,940 B / 327,680 B`), Flash **`82.7%`** (`1,084,119 B / 1,310,720 B`)
>   - **Classic ESP32 (`esp32dev`):** RAM **`15.4%`** (`50,312 B / 327,680 B`), Flash **`76.3%`** (`1,000,381 B / 1,310,720 B`)
> - **Physical ESP32-C6 hardware-in-the-loop verification (commit `c09cb2e`, over 2.4 GHz WiFi):**
>   - **Bit-exact parity (Ariel Tower, 45 requests, 140 rows, 5 retries):** Byte-for-byte identical `output.csv` to Python `SmartDestinationDispatchAlgorithm` (`SHA-256: 86390e62...66e12f5`).
>   - **On-chip allocation latency (Destination Dispatch Tower, 4 cars, 45 requests):** `250–1,034 µs` per `allocate()` call (mean `756 µs`, median `822 µs`, P95 `991 µs`).
>   - Subsequent Phase-4 shadow-reconciliation, `departed_floor`, and strict validation refinements were mirrored 1-to-1 in C++ and verified by clean PlatformIO compilation for both `esp32c6` and `esp32dev` above.
> - **Automated CI & design bounds:** Automated `pytest` / GitHub Actions runs test the HTTP/JSON bridge via the Python mock server (`RunningESP32MockServer`) rather than compiling C++ in CI. Known C++ differences from Python: uses 32-bit `float` instead of 64-bit `double`, caps tracked active passengers at `MAX_ACTIVE_PASSENGERS = 64` per car, elevators at `MAX_ELEVATORS = 12`, and served floors at `MAX_FLOORS_PER_ELEVATOR = 64`, and relies on the PC client (`ContractValidator`) for `additionalProperties: false` schema rejection.

### Memory & Watchdog Architecture
To prevent ESP32 `dram0_0_seg` static `.bss` overflow and Arduino `loopTask` stack overflow while keeping **zero per-request heap fragmentation**:
- `SmartDestinationDispatchAllocator` (~68 KB, holding `ShadowElevator` state and reusable rollout scratchpads) is allocated **once on the heap during `setup()`** via `new (std::nothrow)` and checked for `nullptr`.
- `handleInit()` parses incoming `ElevatorSpec` entries inside a short-lived RAII buffer (`std::unique_ptr`), caps HTTP bodies at `MAX_HTTP_BODY_BYTES = 16384`, and never calls blocking `delay()` inside request handlers (Watchdog Timer safe).
- `SET_LOOP_TASK_STACK_SIZE(16384)` (and `-DARDUINO_LOOP_STACK_SIZE=16384` in [platformio.ini](platformio.ini)) ensures a 16 KB `loopTask` stack across both PlatformIO and Arduino IDE builds.

---

## 1. Supported Hardware, Toolchain & Required Libraries

| Component | Supported Options |
|---|---|
| **Microcontroller Boards** | **ESP32-C6 DevKitM-1** (`esp32c6`, default) or **Classic ESP32 DevKit** (`esp32dev`) |
| **Toolchain** | **PlatformIO** (`espressif32 @ 9.0.0`, Arduino ESP32 `4.0.0`) — recommended; or **Arduino IDE 2.x** with *esp32 by Espressif Systems* |
| **Required Libraries** | `bblanchon/ArduinoJson @ ^7.3.0` (tested on `7.4.3`), plus built-in Arduino ESP32 `WiFi` and `WebServer` libraries |
| **Wiring / USB** | Standard USB data cable (not charge-only). **ESP32-C6** uses native USB Serial/JTAG (no extra driver on Windows 10/11; built with `-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1`). **Classic ESP32** requires the **CP2102** (Silicon Labs) or **CH340** USB-to-UART driver if Windows does not assign a COM port. |
| **WiFi Network** | **2.4 GHz WiFi only** (WPA2-Personal or 2.4 GHz Mobile Hotspot — iPhone: enable *Maximize Compatibility*; Android: select *2.4 GHz band*). ESP32 cannot authenticate through university Captive Portals or WPA2-Enterprise (`eduroam`). Connect **both** your PC and ESP32 to the same 2.4 GHz network. |

---

## 2. Step-by-Step Setup & Flashing (PlatformIO — Recommended)

### Step 1 — Configure WiFi Credentials Safely (Never Committed to Git)
WiFi credentials live in `firmware/include/secrets.h`, which is **strictly gitignored** (see [.gitignore](../.gitignore)). Copy the tracked template [include/secrets.h.example](include/secrets.h.example):

```bash
# From the repository root:
cp firmware/include/secrets.h.example firmware/include/secrets.h
```
*(Windows PowerShell: `Copy-Item firmware\include\secrets.h.example firmware\include\secrets.h`)*

Edit `firmware/include/secrets.h` with your 2.4 GHz WiFi / Hotspot credentials:
```cpp
#ifndef SMART_ELEVATOR_SECRETS_H
#define SMART_ELEVATOR_SECRETS_H

#define WIFI_SSID "Your24GHzHotspotName"
#define WIFI_PASSWORD "YourHotspotPassword"

#endif  // SMART_ELEVATOR_SECRETS_H
```
Verify Git will **never** commit your password:
```bash
git check-ignore -v firmware/include/secrets.h
```

### Step 2 — Build, Flash, and Open Serial Monitor
Install the **PlatformIO IDE** extension in VS Code (or [PlatformIO CLI](https://platformio.org/)), plug in your ESP32 board over USB, and run:

```bash
cd firmware

# For ESP32-C6 (default environment):
pio run -e esp32c6 -t upload

# OR for Classic ESP32 DevKit:
pio run -e esp32dev -t upload

# Open Serial Monitor at 115200 baud:
pio device monitor -b 115200
```

### Step 3 — Expected Serial Monitor Output & Offline Self-Test
After pressing Reset (`RST`/`EN`) on the board, you should see:
```text
Connecting to WiFi: Your24GHzHotspotName
....
WiFi Connected! ESP32 Base URL: http://192.168.10.6
HTTP REST server listening on port 80.
[ESP32] INIT building='Destination Dispatch Tower (4 Cars)' elevators=4
[ESP32] ALLOC R1 (F0->F11 @ 6.29s) -> E1 (250 us)
[ESP32] ALLOC R2 (F0->F17 @ 6.96s) -> E2 (289 us)
```

*(Optional Offline Self-Test)*: Even without WiFi, type `TEST` and press Enter in the Serial Monitor to run the built-in Ariel Tower self-test on-chip and verify `PASS` (`E1` for `5->15` and `E2` for `0->18`).

---

## 3. Alternative: Flashing with Arduino IDE 2.x

1. Install **esp32 by Espressif Systems** (`v3.x / v4.x`) in **Tools → Board → Boards Manager**.
2. Install **ArduinoJson (v7.x)** via **Sketch → Include Library → Manage Libraries**.
3. Create a sketch folder named `smart_elevator_esp32/` and copy all files from `firmware/include/` (`config.h`, `secrets.h`, `models.h`, `kinematics.h`, `smart_dd.h`) and `firmware/src/` (`smart_dd.cpp`, `main.cpp`) into it, renaming `main.cpp` to `smart_elevator_esp32.ino`.
4. Select your board (**ESP32C6 Dev Module** with **USB CDC On Boot: Enabled**, or **ESP32 Dev Module**). Note: `main.cpp` already includes `SET_LOOP_TASK_STACK_SIZE(16384)`, so the 16 KB stack is applied automatically in Arduino IDE.
5. Click **Upload**, open **Serial Monitor** at `115200` baud, and read the printed `http://<ESP32_IP>` URL.

---

## 4. WiFi HTTP/JSON REST API Reference (`CONTRACT.md` Payloads)

All endpoints listen on **port 80** (`http://<ESP32_IP>`), accept/return `application/json`, reject bodies > 16 KB (`413`), and return JSON `404` for unknown routes.

### 4.1 `GET /health` — Health & Telemetry Check
```bash
curl -s http://<ESP32_IP>/health
```
Response (`200 OK`):
```json
{
  "status": "ok",
  "mode": "esp32_hardware",
  "algorithm": "smart_dd",
  "initialized": false,
  "elevators": 0,
  "free_heap_bytes": 198432
}
```

### 4.2 `POST /init` — Initialize Fleet (`SimulationConfig`)
```bash
curl -s -X POST http://<ESP32_IP>/init \
  -H "Content-Type: application/json" \
  -d @../contracts/examples/example.config.json
```
Response (`200 OK`):
```json
{
  "status": "initialized",
  "elevators": 2
}
```
*(Validates strict integer fields, Rule #1 unique IDs, Rule #2 subset floors, Rule #3 initial floor, Rule #4 range order, Rule #5 `min <= mean`, and Rule #7 `lobby_floor`.)*

### 4.3 `POST /allocate` — Real-Time Online Allocation (`Request` -> `Response`)
```bash
curl -s -X POST http://<ESP32_IP>/allocate \
  -H "Content-Type: application/json" \
  -d '{"request_id":"R1","time_s":3.10,"src":0,"dst":15}'
```
Response (`200 OK`, strictly matching `CONTRACT.md` `Response` with **zero extra keys**):
```json
{
  "request_id": "R1",
  "elevator_id": "E2"
}
```

### 4.4 `POST /state` — Closed-Loop State Sync (`ElevatorState`)
```bash
curl -s -X POST http://<ESP32_IP>/state \
  -H "Content-Type: application/json" \
  -d '{"elevator_id":"E2","time_s":12.50,"floor":10,"queue":[15],"persons":1,"load_kg":75.0}'
```
Response (`200 OK`):
```json
{
  "status": "updated"
}
```

---

## 5. Connecting the PC Simulator & Web GUI

### Option A: Physical ESP32 Hardware over WiFi
From the repository root (with `.venv` activated and `output/requests.csv` generated):
```bash
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/esp32_output.csv --algorithm esp32 --esp32-url http://<ESP32_IP>
```
Or in the **Web GUI** (`python main.py web` → `http://127.0.0.1:8000`): select **ESP32 Remote (WiFi HTTP)**, paste `http://<ESP32_IP>`, and click **Run Simulation**.

### Option B: PC Loopback / Mock ESP32 Mode (No Hardware Needed)
Test the exact HTTP/JSON protocol locally using **two terminals** (both with `.venv` active):
```bash
# Terminal 1: Start local loopback ESP32 HTTP server
python main.py esp32-mock --host 127.0.0.1 --port 8081

# Terminal 2: Run CLI simulation against http://127.0.0.1:8081
python main.py simulate --config contracts/examples/example.config.json --requests output/requests.csv --output output/esp32_mock_output.csv --algorithm esp32 --esp32-url http://127.0.0.1:8081
```

---

## 6. Troubleshooting Guide

| Symptom | Likely Cause | Fix |
|---|---|---|
| `This chip is ESP32-C6, not ESP32. Wrong chip argument?` | Flashed with `-e esp32dev` onto an ESP32-C6 (or vice versa) | Pass the matching environment: `pio run -e esp32c6 -t upload` (default) or `pio run -e esp32dev -t upload`. |
| Serial Monitor opens blank on ESP32-C6 | Native USB CDC not enabled or board wasn't reset after opening monitor | Verify `-DARDUINO_USB_MODE=1 -DARDUINO_USB_CDC_ON_BOOT=1` in [platformio.ini](platformio.ini), then press the board's `RST` button while monitor is open. |
| No COM port detected on Windows (Classic ESP32) | Missing USB-to-UART driver or charge-only cable | Install CP2102 or CH340 driver and swap to a verified USB data cable. |
| Board hangs on `Connecting to WiFi...` | 5 GHz WiFi band, wrong password in `secrets.h`, or university captive portal (`eduroam`) | Switch to a **2.4 GHz Mobile Hotspot** (iPhone: *Maximize Compatibility*), update `firmware/include/secrets.h`, and re-flash. |
| PC gets `Connection refused` / timeout on `http://<ESP32_IP>` | PC and ESP32 are on different subnets or AP client isolation is enabled | Connect both laptop and ESP32 to the same 2.4 GHz hotspot and confirm `curl http://<ESP32_IP>/health` returns HTTP `200`. |
| HTTP `413 Payload Too Large` on `/init` | Config JSON exceeds `MAX_HTTP_BODY_BYTES` (16 KB) | Remove verbose `notes` fields or increase `MAX_HTTP_BODY_BYTES` in [include/config.h](include/config.h). |
| Linker error `dram0_0_seg overflowed` (custom edits) | Large buffer placed in static `.bss` instead of heap | Keep `SmartDestinationDispatchAllocator` heap-allocated in `setup()` (`new (std::nothrow)`), never as a static global. |

---

## 7. Note on Optional BLE Transport Extension

Because `SmartDestinationDispatchAllocator` ([include/smart_dd.h](include/smart_dd.h) & [src/smart_dd.cpp](src/smart_dd.cpp)) is decoupled from `WebServer` ([src/main.cpp](src/main.cpp)), swapping WiFi HTTP for **Bluetooth Low Energy (BLE Nordic UART Service / GATT Characteristics)** only requires forwarding newline-delimited `CONTRACT.md` JSON frames from a `BLECharacteristicCallbacks::onWrite` handler into the same `allocator->initialize()`, `allocator->allocate()`, and `allocator->updateState()` methods.
