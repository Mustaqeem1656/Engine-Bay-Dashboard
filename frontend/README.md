# Frontend – Phase 4 (not built yet)

The 3D digital-twin dashboard for Engine Bay Guardian. **No code yet.** This file describes
what it will be and exactly how it will talk to the backend.

## What it will show
- A 3D model of the engine bay, with each module (water, rodent/wiring, CNG gas, fire, battery,
  cross-check) coloured SAFE / WARN / BLOCK, live.
- Live gauges: water depth, gas ppm, temperature, battery voltage, current.
- An event timeline (crank denied, overrides, diagnoses …).
- History charts.
- An "Evidence report" page: the timeline + chain-verification result, exportable as PDF.

## How it talks to the backend
The frontend is a separate app. It never imports backend code and the backend never serves
its files. They only talk over HTTP and WebSocket. The backend allows CORS from
`http://localhost:<any port>`.

Backend base URL: `http://localhost:8000` (interactive docs at `/docs`).

| Use in the dashboard        | Call                                                   |
|-----------------------------|--------------------------------------------------------|
| Device picker, online dot   | `GET /api/devices`                                     |
| Initial 3D state on load    | `GET /api/devices/{id}/status`                         |
| Live updates (1/s + events) | `WS  ws://localhost:8000/ws/{id}`                      |
| Event timeline              | `GET /api/devices/{id}/events?since=&type=&limit=`     |
| History charts              | `GET /api/devices/{id}/history?from=&to=`              |
| "Log verified ✅" badge     | `GET /api/devices/{id}/verify`                         |
| Evidence report → PDF       | `GET /api/devices/{id}/report?from=&to=`               |

**Pattern:** REST once on page load (to get the current picture), then WebSocket for
everything after that. Messages on the WebSocket are the firmware's JSON plus `received_at`
(`type` is `status`, `event` or `online`).
