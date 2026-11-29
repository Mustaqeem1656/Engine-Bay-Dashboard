"""Ingest -> API, end to end, with MQTT disabled (no internet needed)."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.notifiers import ConsoleNotifier
from conftest import DEV, SECRET, event_msg, send, status_msg


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, mqtt_enabled=False, secret_key=SECRET,
                    db_path=str(tmp_path / "api.db"), alerts_log_path=str(tmp_path / "alerts.log"))


@pytest.fixture
def client(settings, tmp_path):
    app = create_app(settings, notifier=ConsoleNotifier(log_path=str(tmp_path / "alerts.log"), color=False))
    with TestClient(app) as c:
        yield c


def ingest(client, msg, **kw):
    return send(client.app.state.ingestor, msg, **kw)


def test_event_appears_in_events(client):
    ingest(client, event_msg(1, event="CRANK_DENIED"))
    ingest(client, event_msg(2, event="DIAGNOSIS", state="WARN", detail="Rodent + current: chewed wire?"))
    r = client.get(f"/api/devices/{DEV}/events")
    assert r.status_code == 200
    assert [e["event"] for e in r.json()] == ["CRANK_DENIED", "DIAGNOSIS"]
    assert [e["event"] for e in client.get(f"/api/devices/{DEV}/events?type=DIAGNOSIS").json()] == ["DIAGNOSIS"]
    assert len(client.get(f"/api/devices/{DEV}/events?limit=1").json()) == 1


def test_latest_status_appears(client):
    ingest(client, status_msg(1))
    ingest(client, status_msg(2, state="BLOCK", reason="Fuel gas leak detected", gas_ppm=6002))
    body = client.get(f"/api/devices/{DEV}/status").json()
    assert body["seq"] == 2 and body["state"] == "BLOCK" and body["gas_ppm"] == 6002 and body["modules"]["gas"] == "SAFE"
    assert "received_at" in body


def test_devices_list_and_online(client):
    ingest(client, status_msg(1))
    devs = client.get("/api/devices").json()
    assert devs[0]["device_id"] == DEV and devs[0]["online"] is True and devs[0]["state"] == "SAFE"
    ingest(client, b"false", kind="online")
    assert client.get("/api/devices").json()[0]["online"] is False


def test_unknown_device_404(client):
    assert client.get("/api/devices/ebg-nobody/status").status_code == 404
    assert client.get("/api/devices/ebg-nobody/verify").status_code == 404


def test_verify_endpoint_detects_edit_and_delete(client, settings):
    for i in range(1, 6):
        ingest(client, event_msg(i, detail=f"attempt {i}"))
    assert client.get(f"/api/devices/{DEV}/verify").json() == \
        {"ok": True, "records_checked": 5, "first_broken_id": None}

    with sqlite3.connect(settings.db_path) as other:
        other.execute("UPDATE events SET state='SAFE' WHERE id=4")
    r = client.get(f"/api/devices/{DEV}/verify").json()
    assert r["ok"] is False and r["first_broken_id"] == 4


def test_verify_endpoint_detects_delete(client, settings):
    for i in range(1, 6):
        ingest(client, event_msg(i))
    with sqlite3.connect(settings.db_path) as other:
        other.execute("DELETE FROM events WHERE id=2")
    assert client.get(f"/api/devices/{DEV}/verify").json()["first_broken_id"] == 3


def test_history_endpoint(client):
    ingest(client, status_msg(1))
    ingest(client, status_msg(2, state="WARN", reason="Water rising"))
    rows = client.get(f"/api/devices/{DEV}/history").json()
    assert [r["state"] for r in rows] == ["SAFE", "WARN"]
    assert rows[0]["data"]["water_depth_cm"] == 0.0


def test_report(client):
    ingest(client, status_msg(1, water_depth_cm=12.0))
    ingest(client, event_msg(2, event="STATE_CHANGE", state="BLOCK", detail="WARN -> BLOCK: Water near intake level"))
    ingest(client, status_msg(3, state="BLOCK", reason="Water near intake level", water_depth_cm=35.5))
    ingest(client, event_msg(4, event="CRANK_DENIED", detail="Water near intake level"))
    ingest(client, event_msg(5, event="OVERRIDE_START", detail="Driver overrode: Water near intake level"))
    ingest(client, event_msg(6, event="CRANK_ALLOWED", detail="OVERRIDE"))          # state BLOCK
    ingest(client, event_msg(7, event="CRANK_DENIED", detail="Override refused: fire/gas risk"))
    ingest(client, event_msg(8, event="CRANK_ALLOWED", state="SAFE", detail="NORMAL"))  # not during BLOCK
    ingest(client, status_msg(9, water_depth_cm=0.0))
    rep = client.get(f"/api/devices/{DEV}/report").json()
    s = rep["summary"]
    assert s["max_water_depth"] == {"value": 35.5, "unit": "cm"}
    assert s["crank_attempted_during_block"] is True
    assert s["crank_attempts_during_block"] == 3
    assert s["override_count"] == 1 and s["refused_override_count"] == 1
    assert rep["chain_verification"]["ok"] is True
    assert [e["seq"] for e in rep["crank_attempts"]] == [4, 6, 7]
    assert len(rep["timeline"]) == 6


def test_report_without_block_cranks(client):
    ingest(client, status_msg(1))
    ingest(client, event_msg(2, event="CRANK_ALLOWED", state="SAFE", detail="NORMAL"))
    s = client.get(f"/api/devices/{DEV}/report").json()["summary"]
    assert s["crank_attempted_during_block"] is False and s["max_water_depth"] == {"value": 0.0, "unit": "cm"}


def test_websocket_pushes_status_and_events(client):
    with client.websocket_connect(f"/ws/{DEV}") as ws:
        ingest(client, status_msg(1))
        ingest(client, event_msg(2))
        first, second = ws.receive_json(), ws.receive_json()
    assert first["type"] == "status" and first["seq"] == 1
    assert second["type"] == "event" and second["event"] == "CRANK_DENIED" and "hash" in second


def test_cors_allows_localhost(client):
    r = client.get("/api/devices", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
    r = client.get("/api/devices", headers={"Origin": "http://evil.example.com"})
    assert "access-control-allow-origin" not in r.headers


def test_docs_work(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
