"""Find the key sensor values inside a status message, for alerts and reports.

ALIGN WITH FIRMWARE: the candidate key names below must match the field names in
firmware/README.md. The status JSON may be nested (e.g. {"sensors": {...}});
we search all levels. Missing values are simply skipped.
"""
from typing import Any

# label: [(json key, unit), ...]  first match wins
SENSOR_KEYS: dict[str, list[tuple[str, str]]] = {
    "water":   [("water_mm", "mm"), ("water_depth_mm", "mm"), ("water_cm", "cm")],
    "gas":     [("gas_ppm", "ppm"), ("cng_ppm", "ppm")],
    "temp":    [("temp_c", "°C"), ("engine_temp_c", "°C")],
    "battery": [("battery_v", "V"), ("batt_v", "V")],
    "current": [("current_a", "A"), ("starter_current_a", "A")],
    "rodent":  [("rodent", "")],
}


def _flatten(obj: Any, out: dict) -> dict:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, dict):
                _flatten(v, out)
            else:
                out.setdefault(k, v)
    return out


def extract(status: dict | None) -> dict[str, tuple[Any, str]]:
    """{"gas": (6002, "ppm"), ...} for every sensor found."""
    flat = _flatten(status or {}, {})
    found = {}
    for label, candidates in SENSOR_KEYS.items():
        for key, unit in candidates:
            if key in flat and flat[key] is not None:
                found[label] = (flat[key], unit)
                break
    return found


def fmt(value: Any, unit: str) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        text = f"{value:,}"
    elif isinstance(value, float):
        text = f"{value:,.1f}" if abs(value) >= 1 else f"{value:.2f}"
    else:
        text = str(value)
    return f"{text} {unit}".strip()
