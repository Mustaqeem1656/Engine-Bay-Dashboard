# Engine Bay Guardian

College automotive-electronics project. An ESP32 watches a parked car's engine bay and decides
SAFE / WARN / BLOCK before every engine start. The owner is an ECE student who must be able to
explain every part in a viva, so keep code simple and explained.

## Layout (three independent folders)
- `firmware/` – ESP32 sketch for the Wokwi simulator (`sketch.ino`, `diagram.json`,
  `libraries.txt`, `README.md` with the JSON format and every event type).
- `backend/` – Python FastAPI server: MQTT ingest, SQLite evidence log (HMAC hash chain),
  terminal alerts, REST + WebSocket. Own `requirements.txt`, `.env.example`, `README.md`, tests.
- `frontend/` – `index.html`: 3D digital-twin dashboard (demo mode with a JS copy of the firmware logic,
  plus Live mode over the backend WebSocket `/ws/{device_id}`).

Data flow: ESP32 → MQTT (`broker.hivemq.com:1883`, topics `ebg/<device_id>/{status,event,online}`)
→ backend → SQLite / terminal alerts / WebSocket → frontend.

The backend and frontend talk **only** over HTTP/WebSocket. The backend must not serve
frontend files or import from `frontend/`.

## Firmware rules (strict)
1. **Never change safety logic, thresholds or decision rules.** All 21 Wokwi demo scenarios must keep passing.
2. **Don't change pins or parts** in `diagram.json`.
3. **Types before functions:** the Arduino build inserts function prototypes at the top of the file,
   so every struct/enum goes in the TYPES section, before the first function.
4. **The network is non-blocking and never affects safety:** no `while` loops waiting for Wi-Fi/MQTT,
   reconnect at most every 5 s, and the SAFE/WARN/BLOCK decision runs the same with no network.
5. Existing Serial output stays unchanged. MQTT messages = the Serial JSON + `device_id`, `boot_id`, `seq`.
6. Network code lives in the NETWORK sections of `sketch.ino` and runs in its own FreeRTOS task on core 0;
   the safety loop (core 1) only copies JSON into buffers under `netLock`.

## Backend rules
- Alerts go to the terminal only (`ConsoleNotifier` + `alerts.log`), behind the `AlertNotifier` interface.
  No Telegram or other channels.
- Ingest must never crash on bad input. Duplicates are keyed on `(device_id, boot_id, seq)`.
- Tests: `cd backend; .\venv\Scripts\python -m pytest`. They must not need the internet.
- Backend field names follow the firmware JSON exactly (`app/sensors.py`, `tools/fake_device.py`).
- Don't add features that weren't asked for.
