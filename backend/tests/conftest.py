import json

import pytest

from app.db import Database
from app.ingest import Ingestor

DEV = "ebg-test0001"
SECRET = "test-secret"


def status_msg(seq, state="SAFE", reason="All checks passed", device=DEV, boot_id=42, **sensors):
    s = {"water_mm": 0, "gas_ppm": 150, "temp_c": 30.0, "battery_v": 12.6, "current_a": 0.02, "rodent": False}
    s.update(sensors)
    return {"type": "status", "device_id": device, "boot_id": boot_id, "seq": seq, "t_ms": seq * 1000,
            "state": state, "reason": reason, "sensors": s,
            "modules": {"water": "SAFE", "gas": "SAFE"}}


def event_msg(seq, event="CRANK_DENIED", state="BLOCK", detail="Start blocked", device=DEV, boot_id=42):
    return {"type": "event", "device_id": device, "boot_id": boot_id, "seq": seq, "t_ms": seq * 1000,
            "event": event, "state": state, "detail": detail}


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
