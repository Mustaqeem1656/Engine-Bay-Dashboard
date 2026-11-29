"""Shapes of the MQTT messages the ESP32 sends (see firmware/README.md, "Serial output").

Only the fields the backend relies on are declared. All the other fields
(water_depth_cm, gas_ppm, latched, modules, ...) are kept as they are (extra="allow"),
so adding a field to the firmware doesn't break the backend.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DEVICE_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
State = Literal["SAFE", "WARN", "BLOCK"]


class BaseMsg(BaseModel):
    model_config = ConfigDict(extra="allow")

    # added by the Phase 3 firmware to every MQTT message
    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    boot_id: int = Field(ge=0, le=0xFFFFFFFF)  # random per boot
    seq: int = Field(ge=0)                      # +1 per message
    # printed by the firmware
    t_ms: int = Field(ge=0)                     # millis() since boot


class StatusMsg(BaseMsg):
    type: Literal["status"]
    state: State
    reason: str = ""


class EventMsg(BaseMsg):
    type: Literal["event"]
    event: str = Field(min_length=1)  # BOOT, STATE_CHANGE, CRANK_DENIED, ...
    state: State | None = None        # overall state when the event was logged
    detail: str = ""
