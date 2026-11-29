# Frontend: Engine Bay Guardian 3D twin

A photoreal Koenigsegg Jesko in a real workshop. Click the bonnet or engine cover: the cover opens,
then the camera moves into the engine bay and the six Engine Bay Guardian monitors appear.
Works on its own (built-in simulator) or with live data from the backend over WebSocket.

## Run it (Windows PowerShell, from this `frontend` folder)
```powershell
npm install          # first time only
npm run dev          # opens on http://localhost:5173
```
Live data: start the backend (`uvicorn app.main:app --reload` in `backend/`), then in the page open
**Simulate sensors → Live backend**. The URL must end in your device ID (`ws://localhost:8000/ws/<device_id>`).

Production build: `npm run build` → static files in `dist/`.
Debug timeline: open `http://localhost:5173/#debug`, then `window.__ebg.log` in the browser console
shows when each animation step started and finished.

## Tech stack
| Piece | What it does |
|---|---|
| React + Vite | UI and dev server/build |
| three.js + React Three Fiber | WebGL 3D rendering, written as React components |
| @react-three/drei | GLB loading, HDRI environment with projected ground, orbit controls, contact shadows |
| @react-three/postprocessing | Ambient occlusion (N8AO), bloom, ACES tone mapping, anti-aliasing |

## Files
| File | What it does |
|---|---|
| `src/three/prepareModel.js` | Replaces the model's flat materials with PBR ones, hinges both covers, splits the engine into identifiable parts |
| `src/three/director.js` | Camera shots + the step-by-step animation sequencer (cover opens → pause → camera moves) |
| `src/three/Scene.jsx` | Workshop HDRI, turntable, car, click handling, open/close sequences |
| `src/three/Sensors.jsx` | Our sensors on the car (LED shows SAFE/WARN/BLOCK) and the harness sense wires |
| `src/three/Effects.jsx` | Flood water, gas and smoke clouds, engine heat glow, part highlighting |
| `src/sim/engine.js` | JS copy of the firmware's decision logic (same thresholds) |
| `src/sim/monitors.js` | The six monitors and the four engine parts shown in the panel |
| `src/App.jsx` | Panels, simulator drawer, live WebSocket, customisation |

## Model inspection (what the downloaded GLB really contains)
- 197k vertices, 71 meshes, 33 materials, **no textures and no animations**: all materials were re-made in code.
- Front bonnet (`Boneet_31`) and rear engine clamshell (`Boneet 2_33`) are separate objects, with pivots at the
  origin, so hinges are created in code. The engine is mid/rear-mounted under the clamshell.
- The engine (`Engine_12`) is **one merged mesh of ~2,800 pieces with no names**. It is split at load time by
  position and shape into: engine assembly, cooling, air intake ducting, exhaust outlets. Only parts that could be
  clearly identified are labelled; chassis, suspension and firewall stay unlabelled.
- The sensors, harness sense wires and battery monitor module are **our** hardware, added to the scene.

## Credits
- Car: "Koenigsegg Jesko Absolut" by **Endercraft17**, [Sketchfab](https://sketchfab.com/3d-models/koenigsegg-jesko-absolut-model-bba699ac8a1545fbacbc91c8dcbf5762), CC BY 4.0. Changes: materials replaced, compressed with meshopt.
- HDRI: "Auto Service" by [Poly Haven](https://polyhaven.com/a/auto_service), CC0.
