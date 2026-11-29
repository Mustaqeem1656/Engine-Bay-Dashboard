"""SQLite storage.

Tables
  events          every event, hash-chained per device (the evidence log)
  status_latest   one row per device, overwritten every second
  status_history  downsampled status: every 10 s, or whenever state/reason changes
  devices         first/last seen, online flag

One connection shared by the MQTT thread and the API threads, guarded by a lock.
"""
import json
import sqlite3
import threading
from datetime import datetime

from .hashchain import GENESIS, chain_record, compute_hash, verify_chain

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   TEXT    NOT NULL,
    boot_id     INTEGER NOT NULL,
    seq         INTEGER NOT NULL,
    t_ms        INTEGER NOT NULL,
    received_at TEXT    NOT NULL,
    event       TEXT    NOT NULL,
    state       TEXT,
    detail      TEXT,
    raw_json    TEXT    NOT NULL,
    prev_hash   TEXT    NOT NULL,
    hash        TEXT    NOT NULL,
    UNIQUE (device_id, boot_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_events_device ON events (device_id, id);

CREATE TABLE IF NOT EXISTS status_latest (
    device_id   TEXT PRIMARY KEY,
    boot_id     INTEGER, seq INTEGER, t_ms INTEGER,
    received_at TEXT, state TEXT, reason TEXT, raw_json TEXT
);

CREATE TABLE IF NOT EXISTS status_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   TEXT NOT NULL,
    boot_id     INTEGER, seq INTEGER, t_ms INTEGER,
    received_at TEXT, state TEXT, reason TEXT, raw_json TEXT,
    UNIQUE (device_id, boot_id, seq)
);
CREATE INDEX IF NOT EXISTS idx_history_device ON status_history (device_id, received_at);

CREATE TABLE IF NOT EXISTS devices (
    device_id      TEXT PRIMARY KEY,
    first_seen     TEXT,
    last_seen      TEXT,     -- last message from the device itself
    last_status_at TEXT,
    online_flag    INTEGER   -- last value on the .../online topic (1/0)
);
"""


def _dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]


class Database:
    def __init__(self, path: str):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.lock = threading.Lock()

    def close(self) -> None:
        self.conn.close()

    # ---------- writes ----------
    def _touch_device(self, device_id: str, now: str, status: bool) -> None:
        self.conn.execute(
            """INSERT INTO devices (device_id, first_seen, last_seen, last_status_at, online_flag)
               VALUES (?, ?, ?, ?, 1)
               ON CONFLICT(device_id) DO UPDATE SET
                 last_seen = excluded.last_seen,
                 last_status_at = COALESCE(excluded.last_status_at, devices.last_status_at),
                 online_flag = 1""",
            (device_id, now, now, now if status else None))

    def set_online(self, device_id: str, online: bool, now: str) -> None:
        with self.lock:
            self.conn.execute(
                """INSERT INTO devices (device_id, first_seen, online_flag) VALUES (?, ?, ?)
                   ON CONFLICT(device_id) DO UPDATE SET online_flag = excluded.online_flag""",
                (device_id, now, int(online)))
            self.conn.commit()

    def store_event(self, rec: dict, secret: str) -> dict | None:
        """Append an event to the device's chain. Returns the stored row, or None if duplicate."""
        with self.lock:
            dup = self.conn.execute(
                "SELECT 1 FROM events WHERE device_id=? AND boot_id=? AND seq=?",
                (rec["device_id"], rec["boot_id"], rec["seq"])).fetchone()
            if dup:
                return None
            last = self.conn.execute(
                "SELECT hash FROM events WHERE device_id=? ORDER BY id DESC LIMIT 1",
                (rec["device_id"],)).fetchone()
            prev_hash = last["hash"] if last else GENESIS
            record = chain_record(rec)
            h = compute_hash(secret, prev_hash, record)
            cur = self.conn.execute(
                """INSERT INTO events (device_id, boot_id, seq, t_ms, received_at, event, state,
                                       detail, raw_json, prev_hash, hash)
                   VALUES (:device_id, :boot_id, :seq, :t_ms, :received_at, :event, :state,
                           :detail, :raw_json, :prev_hash, :hash)""",
                {**record, "prev_hash": prev_hash, "hash": h})
            self._touch_device(rec["device_id"], rec["received_at"], status=False)
            self.conn.commit()
            return {**record, "id": cur.lastrowid, "prev_hash": prev_hash, "hash": h}

    def store_status(self, rec: dict, history_interval_s: float) -> bool:
        """Update status_latest (+ status_history if due). Returns False if duplicate."""
        dev = rec["device_id"]
        with self.lock:
            latest = self.conn.execute(
                "SELECT boot_id, seq, state, reason FROM status_latest WHERE device_id=?",
                (dev,)).fetchone()
            if latest and latest["boot_id"] == rec["boot_id"] and latest["seq"] == rec["seq"]:
                return False

            self.conn.execute(
                """INSERT OR REPLACE INTO status_latest
                   (device_id, boot_id, seq, t_ms, received_at, state, reason, raw_json)
                   VALUES (:device_id, :boot_id, :seq, :t_ms, :received_at, :state, :reason, :raw_json)""",
                rec)

            last_hist = self.conn.execute(
                "SELECT received_at FROM status_history WHERE device_id=? ORDER BY id DESC LIMIT 1",
                (dev,)).fetchone()
            changed = latest is None or latest["state"] != rec["state"] or latest["reason"] != rec["reason"]
            due = last_hist is None or (
                datetime.fromisoformat(rec["received_at"])
                - datetime.fromisoformat(last_hist["received_at"])).total_seconds() >= history_interval_s
            if changed or due:
                self.conn.execute(
                    """INSERT OR IGNORE INTO status_history
                       (device_id, boot_id, seq, t_ms, received_at, state, reason, raw_json)
                       VALUES (:device_id, :boot_id, :seq, :t_ms, :received_at, :state, :reason, :raw_json)""",
                    rec)
            self._touch_device(dev, rec["received_at"], status=True)
            self.conn.commit()
            return True

    # ---------- reads ----------
    def list_devices(self) -> list[dict]:
        with self.lock:
            return _dicts(self.conn.execute(
                """SELECT d.*, s.state AS state, s.reason AS reason
                   FROM devices d LEFT JOIN status_latest s USING (device_id)
                   ORDER BY d.device_id"""))

    def get_device(self, device_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM devices WHERE device_id=?", (device_id,)).fetchone()
            return dict(row) if row else None

    def latest_status(self, device_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM status_latest WHERE device_id=?", (device_id,)).fetchone()
            return dict(row) if row else None

    def events(self, device_id: str, since: str | None = None, until: str | None = None,
               event_type: str | None = None, limit: int | None = None) -> list[dict]:
        """Events in chronological order. With a limit, the most recent `limit` matching events."""
        sql = "SELECT * FROM events WHERE device_id=?"
        args: list = [device_id]
        if since:
            sql += " AND received_at > ?"
            args.append(since)
        if until:
            sql += " AND received_at <= ?"
            args.append(until)
        if event_type:
            sql += " AND event = ?"
            args.append(event_type)
        sql += " ORDER BY id DESC"
        if limit:
            sql += " LIMIT ?"
            args.append(limit)
        with self.lock:
            rows = _dicts(self.conn.execute(sql, args))
        return rows[::-1]

    def history(self, device_id: str, since: str | None = None, until: str | None = None) -> list[dict]:
        sql = "SELECT * FROM status_history WHERE device_id=?"
        args: list = [device_id]
        if since:
            sql += " AND received_at >= ?"
            args.append(since)
        if until:
            sql += " AND received_at <= ?"
            args.append(until)
        sql += " ORDER BY id"
        with self.lock:
            return _dicts(self.conn.execute(sql, args))

    def verify(self, device_id: str, secret: str) -> dict:
        with self.lock:
            rows = _dicts(self.conn.execute(
                "SELECT * FROM events WHERE device_id=? ORDER BY id", (device_id,)))
        return verify_chain(rows, secret)


def parse_raw(row: dict) -> dict:
    """The original message JSON of a stored row."""
    return json.loads(row["raw_json"])
