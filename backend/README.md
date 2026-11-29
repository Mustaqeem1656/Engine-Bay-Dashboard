# Backend – Engine Bay Guardian (Phase 3)

Receives the ESP32's messages over MQTT and:
1. stores every **event** in a tamper-evident evidence log (SQLite + HMAC hash chain)
2. prints **alerts** in the terminal (and appends them to `alerts.log`)
3. serves a **REST API** + **live WebSocket** for the Phase 4 dashboard (docs at `/docs`)

```
ESP32 (Wokwi) --Wi-Fi--> broker.hivemq.com --> this backend
                                                 |-- ebg.db (events hash-chained, status latest + history)
                                                 |-- terminal alerts + alerts.log
                                                 |-- REST /api/...  +  WebSocket /ws/{device_id}
```

## Files
| File | What it does |
|------|--------------|
| `app/config.py` | Settings from `.env` |
| `app/models.py` | Shapes of the status/event messages (Pydantic validation) |
| `app/mqtt_client.py` | Connects to the broker, subscribes to `ebg/+/status`, `ebg/+/event`, `ebg/+/online` |
| `app/ingest.py` | One message in → validate → store → alert → push to WebSocket. Never crashes on bad input |
| `app/db.py` | SQLite tables and queries |
| `app/hashchain.py` | Canonical JSON, HMAC hash, chain verification |
| `app/alerts.py` | Alert rules + 60 s dedup + 15 s offline watchdog |
| `app/notifiers.py` | `AlertNotifier` interface, `ConsoleNotifier` (coloured terminal + `alerts.log`) |
| `app/sensors.py` | Finds water/gas/temp/battery/current values in a status message |
| `app/api.py`, `app/ws.py` | REST endpoints and WebSocket |
| `app/main.py` | Wires everything together |
| `tools/fake_device.py` | Pretends to be the ESP32, for testing without Wokwi |

## Setup (Windows PowerShell, from this `backend` folder)
Python 3.11–3.13 recommended (very new Python versions may lack pre-built packages).

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt

Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"   # paste the output as SECRET_KEY in .env
```

## Run the server
```powershell
uvicorn app.main:app --reload
```
- API docs (demo from here): http://localhost:8000/docs
- You should see `Connected to broker.hivemq.com:1883, subscribed to ...` (this can take ~10 s).
- Alerts appear as `[ALERT] ...` lines: red = BLOCK/fire/offline, yellow = diagnosis/override,
  green = back to SAFE. They are also appended to `alerts.log`.

## Test without Wokwi: fake device
In a **second** PowerShell window (venv activated, in `backend`):
```powershell
python tools\fake_device.py --scenario all       # normal, flood, gas, rodent, offline (~70 s)
python tools\fake_device.py --scenario gas --device-id ebg-myfake01
```
Then open `http://localhost:8000/api/devices` and the report link it prints.

## Run the tests
```powershell
python -m pytest -v
```
The tests need no internet: MQTT is switched off and messages are fed straight to the ingest function.

## Endpoints
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/devices` | Devices, last seen, online/offline |
| GET | `/api/devices/{id}/status` | Latest full status |
| GET | `/api/devices/{id}/events?since=&type=&limit=` | Evidence-log rows |
| GET | `/api/devices/{id}/history?from=&to=` | Status every 10 s + every state change |
| GET | `/api/devices/{id}/verify` | Re-check hash chain → `{ok, records_checked, first_broken_id}` |
| GET | `/api/devices/{id}/report?from=&to=` | Evidence report JSON (for the insurance PDF) |
| WS | `/ws/{id}` | Live push of every status, event and online change |

Times are ISO 8601, e.g. `2026-11-29T10:00:00Z`.

### Demo: show tamper detection
1. Run the fake device, then call `/verify` → `ok: true`.
2. Stop the server, open `ebg.db` in [DB Browser for SQLite](https://sqlitebrowser.org/),
   change any `detail` in `events`, and save.
3. Start the server and call `/verify` again → `ok: false`, `first_broken_id` = the row you edited.

## Update the Wokwi project
1. Open your project on wokwi.com.
2. Replace the contents of the `.ino` tab with `firmware/sketch.ino` from this repo. `diagram.json` is unchanged.
3. In the **Library Manager**, add **PubSubClient** (`firmware/libraries.txt` lists every library).
4. Start the simulation. The Serial monitor shows exactly the same output as before. Within a few
   seconds, the backend terminal starts receiving `ebg/ebg-76ce574a/...` messages and
   `GET /api/devices` lists `ebg-76ce574a`.
5. Open the dashboard (`frontend/README.md`) and tick **Live backend**.
