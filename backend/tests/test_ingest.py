import json

import pytest

from conftest import DEV, SECRET, event_msg, send, status_msg


def test_event_is_stored_and_broadcast(ingestor, db):
    assert send(ingestor, event_msg(1)) == "stored"
    rows = db.events(DEV)
    assert len(rows) == 1 and rows[0]["event"] == "CRANK_DENIED"
    assert json.loads(rows[0]["raw_json"])["seq"] == 1
    assert ingestor.publish.sent[0][1]["event"] == "CRANK_DENIED"


def test_duplicate_event_stored_once(ingestor, db):
    assert send(ingestor, event_msg(5)) == "stored"
    assert send(ingestor, event_msg(5)) == "duplicate"
    assert len(db.events(DEV)) == 1
    assert len(ingestor.publish.sent) == 1  # duplicates are not re-broadcast


def test_same_seq_after_reboot_is_a_new_event(ingestor, db):
    send(ingestor, event_msg(1, boot_id=1))
    send(ingestor, event_msg(1, boot_id=2))
    assert len(db.events(DEV)) == 2
    assert db.verify(DEV, SECRET)["ok"]


def test_duplicate_status_ignored(ingestor, db):
    assert send(ingestor, status_msg(3)) == "stored"
    assert send(ingestor, status_msg(3)) == "duplicate"


@pytest.mark.parametrize("topic,payload", [
    ("ebg/ebg-test0001/event", b"not json at all"),
    ("ebg/ebg-test0001/event", b"[1, 2, 3]"),
    ("ebg/ebg-test0001/event", b"\xff\xfe\x00garbage"),
    ("ebg/ebg-test0001/event", json.dumps({"type": "event", "event": "X"}).encode()),      # missing fields
    ("ebg/ebg-test0001/status", json.dumps({**status_msg(1), "seq": "abc"}).encode()),    # wrong type
    ("ebg/ebg-test0001/status", json.dumps({**status_msg(1), "boot_id": -1}).encode()),
    ("ebg/ebg-test0001/status", json.dumps(event_msg(1)).encode()),                        # event on status topic
    ("ebg/ebg-OTHER/event", json.dumps(event_msg(1)).encode()),                            # device id mismatch
    ("ebg/ebg-test0001/online", b"maybe"),
    ("ebg/ebg-test0001/unknown", b"{}"),
    ("wrong/topic", b"{}"),
    ("ebg/bad device!/event", b"{}"),
])
def test_malformed_messages_rejected_without_crash(ingestor, db, topic, payload):
    assert ingestor.handle(topic, payload) == "rejected"
    assert db.events(DEV) == [] and db.latest_status(DEV) is None
    # still works afterwards
    assert send(ingestor, event_msg(1)) == "stored"


def test_history_downsampling(db):
    from app.ingest import Ingestor
    clock = {"t": 0}
    ing = Ingestor(db, SECRET, history_interval_s=10,
                   now=lambda: f"2026-11-29T10:{clock['t'] // 60:02d}:{clock['t'] % 60:02d}.000+00:00")
    for second in range(25):                      # 25 s of SAFE, one status per second
        clock["t"] = second
        state = "BLOCK" if second == 13 else "SAFE"
        send(ing, status_msg(second + 1, state=state))
    secs = [int(r["received_at"][17:19]) for r in db.history(DEV)]
    # first row, every 10 s, and both state changes (13 = BLOCK, 14 = back to SAFE)
    assert secs == [0, 10, 13, 14, 24]
    assert db.latest_status(DEV)["seq"] == 25


def test_online_flag(ingestor, db):
    assert send(ingestor, b"false", kind="online") == "stored"
    assert db.get_device(DEV)["online_flag"] == 0


# The exact example lines from firmware/README.md, plus the 3 fields the Phase 3
# firmware appends before the closing brace (see withMeta() in sketch.ino).
README_STATUS = ('{"type":"status","t_ms":541400,"state":"BLOCK","water_depth_cm":0.0,"water_rise_cm_min":0.0,'
                 '"intake_wet":false,"water_sensor_fault":false,"gas_ppm":0,"motion_events_window":0,'
                 '"harness_critical":"OK","harness_aux":"OK","temp_c":20.0,"temp_rise_c_min":0.0,"smoke_pct":20,'
                 '"current_ma":200,"drain_active":true,"short_active":false,"battery_v":12.70,"battery_soc_pct":100,'
                 '"battery_rate_v_min":0.000,"minutes_to_flat":-1,"latched":{"water":false,"harness":false,'
                 '"gas":false,"fire":false},"modules":{"water":"SAFE","rodent":"SAFE","gas":"SAFE","fire":"WARN",'
                 '"battery":"WARN","crosscheck":"BLOCK"},"diagnosis":"Smoke + current: electrical fire",'
                 '"reason":"Smoke + current: electrical fire"}')
README_EVENT = '{"type":"event","t_ms":541200,"event":"DIAGNOSIS","state":"WARN","detail":"Smoke + current: electrical fire"}'


def with_meta(line, seq):
    return line[:-1] + f',"device_id":"{DEV}","boot_id":3735928559,"seq":{seq}}}'


def test_real_firmware_lines_are_accepted(ingestor, db):
    assert ingestor.handle(f"ebg/{DEV}/event", with_meta(README_EVENT, 1).encode()) == "stored"
    assert ingestor.handle(f"ebg/{DEV}/status", with_meta(README_STATUS, 2).encode()) == "stored"
    latest = json.loads(db.latest_status(DEV)["raw_json"])
    assert latest["state"] == "BLOCK" and latest["current_ma"] == 200 and latest["modules"]["crosscheck"] == "BLOCK"
    ev = db.events(DEV)[0]
    assert ev["event"] == "DIAGNOSIS" and ev["detail"] == "Smoke + current: electrical fire" and ev["boot_id"] == 3735928559
