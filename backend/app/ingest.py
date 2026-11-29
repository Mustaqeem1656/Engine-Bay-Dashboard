"""Ingest: one raw MQTT message in -> validated, stored, alerted, broadcast.

This file doesn't know about MQTT or WebSockets, so tests can feed it
messages directly. `handle()` never raises: bad input is logged and dropped.
"""
import json
import logging
import re
from datetime import datetime, timezone
from typing import Callable

from pydantic import ValidationError

from .db import Database
from .hashchain import canonical_json
from .models import DEVICE_ID_PATTERN, EventMsg, StatusMsg

log = logging.getLogger("ebg.ingest")

STORED, DUPLICATE, REJECTED = "stored", "duplicate", "rejected"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Ingestor:
    def __init__(self, db: Database, secret_key: str, topic_prefix: str = "ebg",
                 history_interval_s: float = 10.0, alerts=None,
                 publish: Callable[[str, dict], None] | None = None,
                 now: Callable[[], str] = utc_now_iso):
        self.db = db
        self.secret_key = secret_key
        self.prefix = topic_prefix
        self.history_interval_s = history_interval_s
        self.alerts = alerts                          # AlertEngine (or None)
        self.publish = publish or (lambda dev, msg: None)  # -> WebSocket clients
        self.now = now

    def handle(self, topic: str, payload: bytes) -> str:
        try:
            return self._handle(topic, payload)
        except Exception:  # last safety net: ingest must never crash
            log.exception("Unexpected error while ingesting %s", topic)
            return REJECTED

    def _reject(self, topic: str, why: str) -> str:
        log.warning("Dropped message on %r: %s", topic, why)
        return REJECTED

    def _handle(self, topic: str, payload: bytes) -> str:
        parts = topic.split("/")
        if len(parts) != 3 or parts[0] != self.prefix or not re.match(DEVICE_ID_PATTERN, parts[1]):
            return self._reject(topic, "unexpected topic")
        _, device_id, kind = parts
        now = self.now()

        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            return self._reject(topic, "payload is not UTF-8")

        if kind == "online":
            value = text.strip().lower()
            if value not in ("true", "false"):
                return self._reject(topic, f"online payload must be true/false, got {value[:20]!r}")
            online = value == "true"
            self.db.set_online(device_id, online, now)
            if self.alerts:
                self.alerts.on_online(device_id, online)
            self.publish(device_id, {"type": "online", "device_id": device_id,
                                     "online": online, "received_at": now})
            return STORED

        model = {"status": StatusMsg, "event": EventMsg}.get(kind)
        if model is None:
            return self._reject(topic, f"unknown message kind {kind!r}")
        try:
            data = json.loads(text)
        except ValueError:
            return self._reject(topic, "not valid JSON")
        if not isinstance(data, dict):
            return self._reject(topic, "JSON is not an object")
        try:
            msg = model.model_validate(data)
        except ValidationError as e:
            return self._reject(topic, f"invalid fields: {e.errors()[0]['loc']} {e.errors()[0]['msg']}")
        if msg.device_id != device_id:
            return self._reject(topic, "device_id in payload doesn't match topic")

        common = {"device_id": msg.device_id, "boot_id": msg.boot_id, "seq": msg.seq,
                  "t_ms": msg.t_ms, "received_at": now, "raw_json": text}

        if kind == "status":
            rec = {**common, "state": msg.state, "reason": msg.reason}
            if not self.db.store_status(rec, self.history_interval_s):
                return DUPLICATE
            if self.alerts:
                self.alerts.on_status(device_id, data)
            self.publish(device_id, {**data, "received_at": now})
            return STORED

        detail = msg.detail if msg.detail is None or isinstance(msg.detail, str) else canonical_json(msg.detail)
        row = self.db.store_event({**common, "event": msg.event, "state": msg.state, "detail": detail},
                                  self.secret_key)
        if row is None:
            return DUPLICATE
        if self.alerts:
            self.alerts.on_event(device_id, data)
        self.publish(device_id, {**data, "id": row["id"], "hash": row["hash"], "received_at": now})
        return STORED
