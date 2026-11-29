"""Test helpers. Messages have exactly the firmware's JSON shape (firmware/README.md)."""
import json

import pytest

from app.db import Database
from app.ingest import Ingestor

DEV = "ebg-test0001"
SECRET = "test-secret"


def status_msg(seq, state="SAFE", reason="All clear", device=DEV, boot_id=42, **fields):
    s = {"type": "status", "t_ms": seq * 1000, "state": state,
         "water_depth_cm": 0.0, "water_rise_cm_min": 0.0, "intake_wet": False, "water_sensor_fault": False,
         "gas_ppm": 120, "motion_events_window": 0, "harness_critical": "OK", "harness_aux": "OK",
         "temp_c": 24.0, "temp_rise_c_min": 0.0, "smoke_pct": 0, "current_ma": 30,
         "drain_active": False, "short_active": False, "battery_v": 12.7, "battery_soc_pct": 100,
         "battery_rate_v_min": 0.0, "minutes_to_flat": -1,
         "latched": {"water": False, "harness": False, "gas": False, "fire": False},
         "modules": {"water": "SAFE", "rodent": "SAFE", "gas": "SAFE", "fire": "SAFE",
                     "battery": "SAFE", "crosscheck": "SAFE"},
         "diagnosis": "", "reason": reason,
         "device_id": device, "boot_id": boot_id, "seq": seq}
    s.update(fields)
    return s


def event_msg(seq, event="CRANK_DENIED", state="BLOCK", detail="Fuel gas leak detected", device=DEV, boot_id=42):
    return {"type": "event", "t_ms": seq * 1000, "event": event, "state": state, "detail": detail,
            "device_id": device, "boot_id": boot_id, "seq": seq}


def send(ingestor, msg, kind=None, device=DEV):
    kind = kind or msg["type"]
    payload = msg if isinstance(msg, (bytes, str)) else json.dumps(msg)
    if isinstance(payload, str):
        payload = payload.encode()
    return ingestor.handle(f"ebg/{device}/{kind}", payload)


class Recorder:
    """Stands in for the WebSocket broadcaster."""
    def __init__(self):
        self.sent = []

    def __call__(self, device_id, msg):
        self.sent.append((device_id, msg))


@pytest.fixture
def db(tmp_path):
    d = Database(str(tmp_path / "test.db"))
    yield d
    d.close()


@pytest.fixture
def ingestor(db):
    return Ingestor(db, SECRET, publish=Recorder())
