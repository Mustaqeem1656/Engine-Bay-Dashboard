import json
import sqlite3

from app.db import Database
from app.hashchain import GENESIS, canonical_json

SECRET = "test-secret"


def _event(seq, event="CRANK_DENIED", device="ebg-test0001"):
    body = {"type": "event", "device_id": device, "boot_id": 7, "seq": seq,
            "t_ms": seq * 1000, "event": event, "state": "BLOCK", "detail": f"detail {seq}"}
    return {"device_id": device, "boot_id": 7, "seq": seq, "t_ms": seq * 1000,
            "received_at": f"2026-11-29T10:00:{seq:02d}.000+00:00", "event": event,
            "state": "BLOCK", "detail": f"detail {seq}", "raw_json": json.dumps(body)}


def _db_with_events(tmp_path, n=5):
    path = str(tmp_path / "chain.db")
    db = Database(path)
    for i in range(1, n + 1):
        db.store_event(_event(i), SECRET)
    return db, path


def test_canonical_json_is_order_independent():
    assert canonical_json({"b": 1, "a": [1, 2]}) == canonical_json({"a": [1, 2], "b": 1}) == '{"a":[1,2],"b":1}'


def test_valid_chain_verifies(tmp_path):
    db, _ = _db_with_events(tmp_path)
    rows = db.events("ebg-test0001")
    assert rows[0]["prev_hash"] == GENESIS
    assert all(rows[i]["prev_hash"] == rows[i - 1]["hash"] for i in range(1, len(rows)))
    assert db.verify("ebg-test0001", SECRET) == {"ok": True, "records_checked": 5, "first_broken_id": None}


def test_edited_row_is_detected(tmp_path):
    db, path = _db_with_events(tmp_path)
    with sqlite3.connect(path) as other:  # "attacker" edits the file directly
        other.execute("UPDATE events SET detail='nothing happened' WHERE id=3")
    result = db.verify("ebg-test0001", SECRET)
    assert result["ok"] is False and result["first_broken_id"] == 3


def test_deleted_row_is_detected(tmp_path):
    db, path = _db_with_events(tmp_path)
    with sqlite3.connect(path) as other:
        other.execute("DELETE FROM events WHERE id=2")
    result = db.verify("ebg-test0001", SECRET)
    assert result["ok"] is False and result["first_broken_id"] == 3  # row after the gap


def test_wrong_secret_fails(tmp_path):
    db, _ = _db_with_events(tmp_path)
    assert db.verify("ebg-test0001", "guessed-key")["first_broken_id"] == 1


def test_chains_are_per_device(tmp_path):
    db, _ = _db_with_events(tmp_path, n=2)
    db.store_event(_event(1, device="ebg-other002"), SECRET)
    assert db.events("ebg-other002")[0]["prev_hash"] == GENESIS
    assert db.verify("ebg-test0001", SECRET)["ok"] and db.verify("ebg-other002", SECRET)["ok"]


def test_duplicate_event_stored_once(tmp_path):
    db, _ = _db_with_events(tmp_path, n=1)
    assert db.store_event(_event(1), SECRET) is None
    assert len(db.events("ebg-test0001")) == 1
    assert db.verify("ebg-test0001", SECRET)["ok"]
