"""Alert rules: decides WHEN to alert. The notifier decides HOW.

Triggers
  - state goes into BLOCK (STATE_CHANGE event or a status showing BLOCK)   red
  - FIRE_ALERT, CRANK_DENIED events                                        red
  - DIAGNOSIS, OVERRIDE_START events                                       yellow
  - device offline: online=false (last will) or no status for 15 s         red
  - back to SAFE after a BLOCK                                             green
Dedup: the same (device, reason) is sent at most once per 60 s.
"""
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from . import sensors
from .notifiers import GREEN, RED, YELLOW, Alert, AlertNotifier

log = logging.getLogger("ebg.alerts")

EVENT_RULES = {
    "FIRE_ALERT":     (RED,    "🔥 FIRE RISK", "Keep away from the car."),
    "CRANK_DENIED":   (RED,    "⛔ CRANK DENIED", "Someone tried to start the car while it was blocked."),
    "DIAGNOSIS":      (YELLOW, "🩺 DIAGNOSIS", "Inspection recommended."),
    "OVERRIDE_START": (YELLOW, "⚠️ OVERRIDE START", "Engine started with a safety override."),
}


@dataclass
class DeviceState:
    state: str | None = None
    reason: str = ""
    was_blocked: bool = False
    block_reason: str = ""
    last_status: dict = field(default_factory=dict)
    last_status_at: float | None = None
    offline: bool = False


class AlertEngine:
    def __init__(self, notifier: AlertNotifier, dedup_s: float = 60.0, offline_timeout_s: float = 15.0,
                 clock: Callable[[], float] = time.monotonic):
        self.notifier = notifier
        self.dedup_s = dedup_s
        self.offline_timeout_s = offline_timeout_s
        self.clock = clock
        self._devices: dict[str, DeviceState] = {}
        self._last_sent: dict[tuple[str, str], float] = {}
        self._lock = threading.Lock()   # called from the MQTT thread and the watchdog

    # ----- inputs -----
    def on_status(self, device_id: str, status: dict) -> None:
        with self._lock:
            ds = self._devices.setdefault(device_id, DeviceState())
            ds.last_status = status
            ds.last_status_at = self.clock()
            ds.offline = False
            self._observe_state(device_id, ds, status.get("state"), status.get("reason") or "")

    def on_event(self, device_id: str, event: dict) -> None:
        with self._lock:
            ds = self._devices.setdefault(device_id, DeviceState())
            name = event.get("event")
            detail = event.get("detail")
            detail = detail if isinstance(detail, str) else ""
            if name == "STATE_CHANGE":
                self._observe_state(device_id, ds, event.get("state"), detail or ds.reason)
            elif name in EVENT_RULES:
                level, title, advice = EVENT_RULES[name]
                text = f"{title} – {detail or name}. {advice}"
                self._emit(device_id, ds, level, text, key=f"{name}:{detail}")

    def on_online(self, device_id: str, online: bool) -> None:
        with self._lock:
            ds = self._devices.setdefault(device_id, DeviceState())
            if not online and not ds.offline:
                ds.offline = True
                self._emit(device_id, ds, RED, "📴 OFFLINE – device lost its connection (last will).",
                           key="OFFLINE")

    def check_offline(self) -> None:
        """Called every second by the server's watchdog task."""
        with self._lock:
            now = self.clock()
            for device_id, ds in self._devices.items():
                if ds.last_status_at is not None and not ds.offline \
                        and now - ds.last_status_at > self.offline_timeout_s:
                    ds.offline = True
                    self._emit(device_id, ds, RED,
                               f"📴 OFFLINE – no status for {self.offline_timeout_s:.0f} s.", key="OFFLINE")

    # ----- rules -----
    def _observe_state(self, device_id: str, ds: DeviceState, state: str | None, reason: str) -> None:
        if not state:
            return
        changed = state != ds.state
        ds.state, ds.reason = state, reason
        if not changed:
            return
        if state == "BLOCK":
            ds.was_blocked, ds.block_reason = True, reason
            self._emit(device_id, ds, RED, f"🔴 BLOCK – {reason or 'Unsafe condition'}. Do NOT start the car.",
                       key=f"BLOCK:{reason}")
        elif state == "SAFE" and ds.was_blocked:
            ds.was_blocked = False
            self._emit(device_id, ds, GREEN, "🟢 SAFE again – all checks passed, the car can be started.",
                       key=f"RECOVERY:{ds.block_reason}")  # recovery from a different BLOCK isn't suppressed

    def _emit(self, device_id: str, ds: DeviceState, level: str, text: str, key: str) -> bool:
        now = self.clock()
        last = self._last_sent.get((device_id, key))
        if last is not None and now - last < self.dedup_s:
            return False
        self._last_sent[(device_id, key)] = now
        values = {label: sensors.fmt(v, unit) for label, (v, unit) in sensors.extract(ds.last_status).items()}
        try:
            self.notifier.send(Alert(level, device_id, text, values))
        except Exception:  # a broken notifier must never break ingest
            log.exception("Notifier failed")
        return True
