"""REST API + WebSocket for the Phase 4 dashboard. Try it at http://localhost:8000/docs"""
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from . import sensors
from .db import Database, parse_raw

router = APIRouter()


class DeviceInfo(BaseModel):
    device_id: str
    online: bool
    state: str | None
    reason: str | None
    first_seen: str | None
    last_seen: str | None
    last_status_at: str | None


class VerifyResult(BaseModel):
    ok: bool
    records_checked: int
    first_broken_id: int | None


def _db(request: Request) -> Database:
    return request.app.state.db


def _iso(dt: datetime | None) -> str | None:
    """Query datetimes -> the same UTC text format used in the database."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def _is_online(dev: dict, timeout_s: float) -> bool:
    if dev.get("online_flag") != 1 or not dev.get("last_status_at"):
        return False
    age = datetime.now(timezone.utc) - datetime.fromisoformat(dev["last_status_at"])
    return age.total_seconds() <= timeout_s


def _require_device(db: Database, device_id: str) -> None:
    if db.get_device(device_id) is None:
        raise HTTPException(404, f"Unknown device {device_id!r}")


@router.get("/api/devices", response_model=list[DeviceInfo], tags=["devices"])
def list_devices(request: Request):
    """All devices ever seen, with last-seen time and online/offline."""
    timeout = request.app.state.settings.offline_timeout_s
    return [{**d, "online": _is_online(d, timeout)} for d in _db(request).list_devices()]


@router.get("/api/devices/{device_id}/status", tags=["devices"])
def latest_status(device_id: str, request: Request) -> dict[str, Any]:
    """The most recent status message (full sensor snapshot) plus server receive time."""
    row = _db(request).latest_status(device_id)
    if row is None:
        raise HTTPException(404, f"No status for {device_id!r}")
    return {**parse_raw(row), "received_at": row["received_at"]}


@router.get("/api/devices/{device_id}/events", tags=["evidence"])
def list_events(device_id: str, request: Request,
                since: datetime | None = Query(None, description="Only events received after this time (UTC)"),
                type: str | None = Query(None, description="Event name, e.g. CRANK_DENIED"),
                limit: int = Query(100, ge=1, le=1000, description="Most recent N matching events")):
    """Evidence-log rows (oldest first), including prev_hash/hash."""
    _require_device(_db(request), device_id)
    return _db(request).events(device_id, since=_iso(since), event_type=type, limit=limit)


@router.get("/api/devices/{device_id}/history", tags=["devices"])
def status_history(device_id: str, request: Request,
                   from_: datetime | None = Query(None, alias="from"),
                   to: datetime | None = None):
    """Downsampled status (every 10 s + every state/reason change), for charts."""
    _require_device(_db(request), device_id)
    rows = _db(request).history(device_id, since=_iso(from_), until=_iso(to))
    return [{"received_at": r["received_at"], "state": r["state"], "reason": r["reason"],
             "data": parse_raw(r)} for r in rows]


@router.get("/api/devices/{device_id}/verify", response_model=VerifyResult, tags=["evidence"])
def verify(device_id: str, request: Request):
    """Recompute the whole hash chain. ok=false + first_broken_id if any row was edited or deleted."""
    _require_device(_db(request), device_id)
    return _db(request).verify(device_id, request.app.state.settings.secret_key)


@router.get("/api/devices/{device_id}/report", tags=["evidence"])
def evidence_report(device_id: str, request: Request,
                    from_: datetime | None = Query(None, alias="from"),
                    to: datetime | None = None):
    """Evidence report for an insurance claim (Phase 4 renders it as a PDF)."""
    db = _db(request)
    _require_device(db, device_id)
    since, until = _iso(from_), _iso(to)
    # >= for the report's start time (events() uses > for polling)
    events = [e for e in db.events(device_id, until=until) if since is None or e["received_at"] >= since]

    max_water = None
    for row in db.history(device_id, since=since, until=until) + events:
        found = sensors.extract(parse_raw(row)).get("water")
        if found and isinstance(found[0], (int, float)) and (max_water is None or found[0] > max_water[0]):
            max_water = found

    # Every crank attempt during a BLOCK is logged: refused (CRANK_DENIED), or let through
    # by an emergency override (CRANK_ALLOWED with state BLOCK; only allowed for water/wiring).
    crank_events = [e for e in events if e["event"] == "CRANK_DENIED"
                    or (e["event"] == "CRANK_ALLOWED" and e["state"] == "BLOCK")]
    overrides = [e for e in events if e["event"] == "OVERRIDE_START"]
    refused_overrides = [e for e in events if e["event"] == "CRANK_DENIED"
                         and (e["detail"] or "").startswith("Override refused")]

    def brief(e):
        return {k: e[k] for k in ("id", "received_at", "boot_id", "seq", "t_ms",
                                  "event", "state", "detail", "hash")}

    return {
        "device_id": device_id,
        "generated_at": _iso(datetime.now(timezone.utc)),
        "period": {"from": since, "to": until},
        "chain_verification": db.verify(device_id, request.app.state.settings.secret_key),
        "summary": {
            "event_count": len(events),
            "max_water_depth": None if max_water is None else {"value": max_water[0], "unit": max_water[1]},
            "crank_attempted_during_block": bool(crank_events),
            "crank_attempts_during_block": len(crank_events),
            "override_count": len(overrides),
            "refused_override_count": len(refused_overrides),
        },
        "crank_attempts": [brief(e) for e in crank_events],
        "overrides": [brief(e) for e in overrides],
        "timeline": [brief(e) for e in events],
        "note": "max_water_depth comes from stored status samples (every 10 s and on every state change).",
    }


@router.websocket("/ws/{device_id}")
async def live_feed(websocket: WebSocket, device_id: str):
    """Pushes every status (1/s), event and online change for this device as JSON."""
    manager = websocket.app.state.ws
    await manager.connect(device_id, websocket)
    try:
        while True:
            await websocket.receive_text()  # we don't expect input; this just waits for disconnect
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(device_id, websocket)
