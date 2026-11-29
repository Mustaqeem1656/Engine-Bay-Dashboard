"""Alert rules: decides WHEN to alert. The notifier decides HOW.

Triggers (event names from firmware/README.md)
  - overall state goes into BLOCK (STATE_CHANGE event, or a status showing BLOCK)  red
  - FIRE_ALERT, CRANK_DENIED events                                               red
  - DIAGNOSIS, OVERRIDE_START events                                              yellow
  - device offline: online=false (last will) or no status for 15 s                red
  - back to SAFE after a BLOCK                                                    green
Dedup: the same (device, reason) is sent at most once per 60 s.

Timing detail: the firmware logs an event the moment it decides, but the status
with the new sensor values comes up to 1 s later. So alerts caused by an event
wait for the next status (max 2 s) and then show those fresh values.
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
PENDING_MAX_WAIT_S = 2.0


@dataclass
class DeviceState:
    state: str | None = None
    reason: str = ""
    was_blocked: bool = False
    block_reason: str = ""
    last_status: dict = field(default_factory=dict)
    last_status_at: float | None = None
    offline: bool = False
    pending: list = field(default_factory=list)   # (created_at, level, text, key)


def reason_from_state_change(detail: str) -> str:
    """Firmware STATE_CHANGE detail looks like 'WARN -> BLOCK: Fuel gas leak detected'."""
    return detail.split(": ", 1)[1] if ": " in detail else detail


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

    def _dev(self, device_id: str) -> DeviceState:
        return self._devices.setdefault(device_id, DeviceState())

    # ----- inputs -----
    def on_status(self, device_id: str, status: dict) -> None:
        with self._lock:
            ds = self._dev(device_id)
            ds.last_status = status
            ds.last_status_at = self.clock()
            ds.offline = False
            self._flush_pending(device_id, ds)          # now we have fresh sensor values
            self._observe_state(device_id, ds, status.get("state"), status.get("reason") or "", defer=False)

    def on_event(self, device_id: str, event: dict) -> None:
        with self._lock:
            ds = self._dev(device_id)
            name, detail = event.get("event"), event.get("detail") or ""
            if name == "STATE_CHANGE":
                self._observe_state(device_id, ds, event.get("state"), reason_from_state_change(detail), defer=True)
            elif name in EVENT_RULES:
                level, title, advice = EVENT_RULES[name]
                self._alert(device_id, ds, level, f"{title} – {detail or name}. {advice}",
                            key=f"{name}:{detail}", defer=True)

    def on_online(self, device_id: str, online: bool) -> None:
        with self._lock:
            ds = self._dev(device_id)
            if not online and not ds.offline:
                ds.offline = True
                self._alert(device_id, ds, RED, "📴 OFFLINE – device lost its connection (last will).",
                            key="OFFLINE", defer=False)

    def tick(self) -> None:
        """Called every second by the server: offline watchdog + overdue pending alerts."""
        with self._lock:
            now = self.clock()
            for device_id, ds in self._devices.items():
                if ds.pending and now - ds.pending[0][0] >= PENDING_MAX_WAIT_S:
                    self._flush_pending(device_id, ds)
                if ds.last_status_at is not None and not ds.offline \
                        and now - ds.last_status_at > self.offline_timeout_s:
                    ds.offline = True
                    self._alert(device_id, ds, RED,
                                f"📴 OFFLINE – no status for {self.offline_timeout_s:.0f} s.",
                                key="OFFLINE", defer=False)

    # ----- rules -----
    def _observe_state(self, device_id: str, ds: DeviceState, state: str | None, reason: str,
                       defer: bool) -> None:
        if not state:
            return
        changed = state != ds.state
        ds.state, ds.reason = state, reason
        if not changed:
            return
        if state == "BLOCK":
            ds.was_blocked, ds.block_reason = True, reason
            self._alert(device_id, ds, RED, f"🔴 BLOCK – {reason or 'Unsafe condition'}. Do NOT start the car.",
                        key=f"BLOCK:{reason}", defer=defer)
        elif state == "SAFE" and ds.was_blocked:
            ds.was_blocked = False
            self._alert(device_id, ds, GREEN, "🟢 SAFE again – all checks passed, the car can be started.",
                        key=f"RECOVERY:{ds.block_reason}", defer=defer)  # a different BLOCK's recovery isn't suppressed

    def _alert(self, device_id: str, ds: DeviceState, level: str, text: str, key: str, defer: bool) -> None:
        now = self.clock()
        last = self._last_sent.get((device_id, key))
        if last is not None and now - last < self.dedup_s:
            return                                   # same alert within 60 s: suppressed
        self._last_sent[(device_id, key)] = now
        if defer:
            ds.pending.append((now, level, text, key))
        else:
            self._send(device_id, ds, level, text)

    def _flush_pending(self, device_id: str, ds: DeviceState) -> None:
        for _, level, text, _ in ds.pending:
            self._send(device_id, ds, level, text)
        ds.pending.clear()

    def _send(self, device_id: str, ds: DeviceState, level: str, text: str) -> None:
        values = {label: sensors.fmt(v, unit) for label, (v, unit) in sensors.extract(ds.last_status).items()}
        try:
            self.notifier.send(Alert(level, device_id, text, values))
        except Exception:  # a broken notifier must never break ingest
            log.exception("Notifier failed")
