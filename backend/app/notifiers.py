"""How alerts are delivered.

AlertNotifier is the interface: anything with a send(alert) method.
ConsoleNotifier is the only channel: a coloured line in the terminal + a line in alerts.log.
Another channel (SMS, e-mail, ...) could be added later as a new AlertNotifier subclass.
"""
import os
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone

RED, YELLOW, GREEN = "red", "yellow", "green"
_ANSI = {RED: "\033[91m", YELLOW: "\033[93m", GREEN: "\033[92m"}
_RESET = "\033[0m"


@dataclass
class Alert:
    level: str          # RED / YELLOW / GREEN
    device_id: str
    text: str           # e.g. "🔴 BLOCK – Fuel gas leak detected. Do NOT start the car."
    values: dict = field(default_factory=dict)   # {"gas": "6,002 ppm", ...}
    time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class AlertNotifier(ABC):
    @abstractmethod
    def send(self, alert: Alert) -> None: ...


class ConsoleNotifier(AlertNotifier):
    def __init__(self, log_path: str | None = None, stream=None, color: bool | None = None):
        self.log_path = log_path
        self._stream = stream      # None -> sys.stdout at send time
        self._color = color        # None -> auto (only on a real terminal, and not if NO_COLOR is set)
        if os.name == "nt":
            os.system("")          # turns on ANSI colour support in the Windows console

    @staticmethod
    def format(alert: Alert) -> str:
        ts = alert.time.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
        line = f"[ALERT] {ts} {alert.device_id} {alert.text}"
        if alert.values:
            line += " | " + ", ".join(f"{k} {v}" for k, v in alert.values.items())
        return line

    def send(self, alert: Alert) -> None:
        line = self.format(alert)
        stream = self._stream or sys.stdout
        color = self._color
        if color is None:
            color = "NO_COLOR" not in os.environ and getattr(stream, "isatty", lambda: False)()
        out = f"{_ANSI.get(alert.level, '')}{line}{_RESET}" if color else line
        try:
            print(out, file=stream, flush=True)
        except UnicodeEncodeError:  # old console code page without emoji support
            print(out.encode("ascii", "replace").decode("ascii"), file=stream, flush=True)
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
