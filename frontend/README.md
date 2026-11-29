# Frontend: 3D digital-twin dashboard

`index.html` is a single, self-contained page: a 3D model of the car and engine bay plus a panel
for the six monitors (water, wiring, animals, gas, fire, battery). It has two modes:

| Mode | Where the data comes from |
|---|---|
| **Demo** (default) | A built-in JavaScript copy of the firmware's decision logic, driven by the sliders and scenario buttons. Works with no backend. |
| **Live backend** (tick the box) | The real car (Wokwi or `fake_device.py`), through the backend's WebSocket |

The frontend never imports backend code, and the backend never serves these files. They talk
only over HTTP and WebSocket. The backend allows CORS from `http://localhost:<any port>`.

## Open it
Serve the folder from `localhost` (so the browser allows the REST call as well as the WebSocket):
```powershell
cd frontend
python -m http.server 5500
```
Then open http://localhost:5500. Opening `index.html` directly from disk also works for the
WebSocket, but the first REST snapshot is blocked (the browser sends origin `null`).

## Live mode
1. Start the backend (`backend/README.md`) and the car (Wokwi, or `python tools\fake_device.py`).
2. In the dashboard, check that the URL box is `ws://localhost:8000/ws/<device_id>`.
   The default is the firmware's ID, `ebg-76ce574a`. For the fake device, use the ID it prints.
3. Tick **Live backend**. The page:
   - calls `GET /api/devices/{id}/status` once, to show the latest status straight away
   - then listens on `WS /ws/{id}`, which pushes every status (1/s), every event, and online/offline
4. START / SERVICE / override buttons are disabled in Live mode. Press them in Wokwi instead.

Every WebSocket message is the firmware's own JSON (`type` = `status`, `event` or `online`), plus
`device_id`, `boot_id`, `seq` and the backend's `received_at`. The dashboard reads the same
fields as the firmware prints: `water_depth_cm`, `gas_ppm`, `latched.*`, `modules.*`, …

## Backend endpoints (for later features, e.g. the evidence-report PDF)
| Use | Call |
|---|---|
| Device picker, online dot | `GET /api/devices` |
| Current state on load | `GET /api/devices/{id}/status` |
| Live updates | `WS ws://localhost:8000/ws/{id}` |
| Event timeline | `GET /api/devices/{id}/events?since=&type=&limit=` |
| History charts | `GET /api/devices/{id}/history?from=&to=` |
| "Log verified" badge | `GET /api/devices/{id}/verify` |
| Evidence report → PDF | `GET /api/devices/{id}/report?from=&to=` |
