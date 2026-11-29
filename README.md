# Engine Bay Guardian

An ESP32 (simulated in Wokwi) watches a parked car's engine bay for water, rodents/wiring damage,
CNG gas leaks, fire risk and battery problems, and decides **SAFE / WARN / BLOCK** before every
engine start.

```
ESP32 (Wokwi) --Wi-Fi--> MQTT broker --> backend (FastAPI)
                                           |-- SQLite evidence log (hash-chained)
                                           |-- terminal alerts
                                           |-- REST API + WebSocket --> frontend (Phase 4)
```

| Folder | What it is |
|--------|------------|
| [`firmware/`](firmware/) | ESP32 sketch, Wokwi circuit |
| [`backend/`](backend/) | Python server: MQTT ingest, evidence log, alerts, API. See its README to run it |
| [`frontend/`](frontend/) | 3D digital twin (React + three.js): Koenigsegg Jesko in a workshop, engine bay with the six monitors. See its README to run it |
