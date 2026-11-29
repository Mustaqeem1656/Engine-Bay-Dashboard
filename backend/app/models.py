"""Shapes of the MQTT messages the ESP32 sends.

Only the fields the backend relies on are declared. Everything else in the
firmware's JSON (sensor values, module states, ...) is kept as-is
(extra="allow"), so the backend doesn't break when the firmware adds a field.
"""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DEVICE_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


class BaseMsg(BaseModel):
    model_config = ConfigDict(extra="allow", strict=False)

    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    boot_id: int = Field(ge=0, le=0xFFFFFFFF)  # random per boot
    seq: int = Field(ge=0)                      # +1 per published message
    t_ms: int = Field(ge=0)                     # millis() on the device


class StatusMsg(BaseMsg):
    type: Literal["status"]
    state: str = Field(min_length=1)  # SAFE / WARN / BLOCK
    reason: str = ""


class EventMsg(BaseMsg):
    type: Literal["event"]
    event: str = Field(min_length=1)  # e.g. CRANK_DENIED
    state: str | None = None
    detail: Any = None
