"""Tamper-evident hash chain for the evidence log.

Each event row stores:
    prev_hash = hash of the previous event of the same device ("GENESIS" for the first)
    hash      = HMAC-SHA256(SECRET_KEY, prev_hash + canonical_json(record))

Changing any stored field changes that row's hash -> mismatch.
Deleting a row breaks the link: the next row's prev_hash no longer matches.
Without SECRET_KEY nobody can recompute valid hashes after editing.
"""
import hashlib
import hmac
import json
from typing import Any, Iterable, Mapping

GENESIS = "GENESIS"

# The columns that are protected by the hash (everything except id/prev_hash/hash).
CHAIN_FIELDS = ("device_id", "boot_id", "seq", "t_ms", "received_at",
                "event", "state", "detail", "raw_json")


def canonical_json(obj: Any) -> str:
    """Same data -> always the same text: sorted keys, no spaces."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def chain_record(row: Mapping[str, Any]) -> dict:
    return {k: row[k] for k in CHAIN_FIELDS}


def compute_hash(secret: str, prev_hash: str, record: Mapping[str, Any]) -> str:
    message = (prev_hash + canonical_json(record)).encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def verify_chain(rows: Iterable[Mapping[str, Any]], secret: str) -> dict:
    """rows: one device's events in insertion (id) order."""
    expected_prev = GENESIS
    checked = 0
    for row in rows:
        checked += 1
        recomputed = compute_hash(secret, row["prev_hash"], chain_record(row))
        if row["prev_hash"] != expected_prev or not hmac.compare_digest(recomputed, row["hash"]):
            return {"ok": False, "records_checked": checked, "first_broken_id": row["id"]}
        expected_prev = row["hash"]
    return {"ok": True, "records_checked": checked, "first_broken_id": None}
