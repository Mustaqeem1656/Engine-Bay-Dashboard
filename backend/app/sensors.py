"""The key sensor values in a status message, for alerts and reports.

Field names match the firmware's status JSON (see firmware/README.md, "Serial output").
"""
from typing import Any

# label shown in alerts: (status JSON key, unit)
KEY_SENSORS: dict[str, tuple[str, str]] = {
    "water":   ("water_depth_cm", "cm"),
    "gas":     ("gas_ppm", "ppm"),
    "temp":    ("temp_c", "°C"),
    "smoke":   ("smoke_pct", "%"),
    "current": ("current_ma", "mA"),
    "battery": ("battery_v", "V"),
}


def extract(status: dict | None) -> dict[str, tuple[Any, str]]:
    """{"gas": (6002, "ppm"), ...} for every key sensor present in the status."""
    status = status or {}
    return {label: (status[key], unit) for label, (key, unit) in KEY_SENSORS.items()
            if status.get(key) is not None}


def fmt(value: Any, unit: str) -> str:
    if isinstance(value, bool):
        text = "yes" if value else "no"
    elif isinstance(value, int):
        text = f"{value:,}"
    elif isinstance(value, float):
        text = f"{value:,.2f}" if unit == "V" else f"{value:,.1f}"
    else:
        text = str(value)
    return f"{text} {unit}".strip()
