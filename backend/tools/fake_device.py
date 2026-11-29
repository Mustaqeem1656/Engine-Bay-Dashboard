"""Pretend to be the ESP32: publish realistic status/event messages to the MQTT broker.

Lets you test the backend without Wokwi. Same JSON shape as the firmware
(type, device_id, boot_id, seq, t_ms, state, reason, ...).

Usage (from backend/, venv active):
    python tools/fake_device.py --scenario all
    python tools/fake_device.py --scenario gas --device-id ebg-1a2b3c4d

NOTE: the sensor numbers and some event names (CRANK_REQUEST, CRANK_ALLOWED,
SERVICE_RESET, OVERRIDE_REQUEST, OVERRIDE_DENIED) only *look* realistic. The
real thresholds and the full event list are in firmware/sketch.ino / README.md.
"""
import argparse
import json
import secrets
import sys
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt

SAFE_REASON = "All checks passed"


class FakeDevice:
    def __init__(self, host: str, port: int, device_id: str, prefix: str = "ebg"):
        self.device_id = device_id
        self.topic = f"{prefix}/{device_id}"
        self.boot_id = secrets.randbits(32)   # new random value at every "boot"
        self.seq = 0
        self.t0 = time.monotonic()
        self.state, self.reason = "SAFE", SAFE_REASON
        self.sensors = {"water_mm": 0, "gas_ppm": 150, "temp_c": 31.0,
                        "battery_v": 12.6, "current_a": 0.02, "rodent": False}
        self.modules = {m: "SAFE" for m in ("water", "rodent", "gas", "fire", "battery", "cross")}
        self.pending_events: list[dict] = []

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"{device_id}-{secrets.token_hex(2)}")
        # Last will: the broker publishes this for us if we vanish without saying goodbye.
        self.client.will_set(f"{self.topic}/online", "false", qos=1, retain=True)
        self.host, self.port = host, port
        self.connected = threading.Event()
        self.client.on_connect = lambda c, u, f, rc, p: rc.is_failure or self.connected.set()

    # ----- connection -----
    def connect(self) -> None:
        print(f"Connecting to {self.host}:{self.port} as {self.device_id} (boot_id {self.boot_id}) ...")
        self.client.connect(self.host, self.port, keepalive=15)
        self.client.loop_start()
        if not self.connected.wait(20):
            sys.exit("Could not connect to the broker within 20 s - check your internet connection.")
        print("Connected.")
        self.client.publish(f"{self.topic}/online", "true", qos=1, retain=True).wait_for_publish(5)

    def goodbye(self) -> None:
        self.client.publish(f"{self.topic}/online", "false", qos=1, retain=True).wait_for_publish(5)
        self.client.disconnect()
        self.client.loop_stop()

    def vanish(self) -> None:
        """Drop the TCP connection without a proper MQTT DISCONNECT -> the broker sends our last will."""
        self.client.loop_stop()
        sock = self.client.socket()
        if sock:
            sock.close()

    # ----- messages -----
    def _publish(self, kind: str, body: dict) -> None:
        self.seq += 1
        msg = {"type": kind, **body, "device_id": self.device_id, "boot_id": self.boot_id,
               "seq": self.seq, "t_ms": int((time.monotonic() - self.t0) * 1000)}
        self.client.publish(f"{self.topic}/{kind}", json.dumps(msg, separators=(",", ":")), qos=0)
        if kind == "event":
            print(f"  seq {self.seq:4d}  EVENT  {msg['event']:<16} {msg.get('state') or '':<5} {msg.get('detail')}")

    def event(self, name: str, detail: str, state: str | None = None) -> None:
        self.pending_events.append({"event": name, "state": state or self.state, "detail": detail})

    def set_state(self, state: str, reason: str) -> None:
        if state != self.state:
            self.event("STATE_CHANGE", reason, state)
        self.state, self.reason = state, reason

    def tick(self, seconds: int = 1) -> None:
        """Send one status per second; any queued events go right after the status."""
        for _ in range(seconds):
            self._publish("status", {"state": self.state, "reason": self.reason,
                                     "sensors": dict(self.sensors), "modules": dict(self.modules)})
            print(f"  seq {self.seq:4d}  status {self.state:<5} {self.reason}")
            for ev in self.pending_events:
                self._publish("event", ev)
            self.pending_events.clear()
            time.sleep(1)


# ----- scenarios -----
def normal_start(d: FakeDevice) -> None:
    print("\n== Normal start ==")
    d.tick(3)
    d.event("CRANK_REQUEST", "Driver pressed start")
    d.tick()
    d.event("CRANK_ALLOWED", "All modules SAFE")
    d.tick(3)


def flood(d: FakeDevice) -> None:
    print("\n== Flood with latch and service reset ==")
    d.tick(2)
    for depth in (40, 90, 140, 190, 240, 290, 330, 360):
        d.sensors["water_mm"] = depth
        if depth >= 300:
            d.modules["water"] = "BLOCK"
            d.set_state("BLOCK", f"Water depth {depth} mm above safe limit (latched)")
        elif depth >= 150:
            d.modules["water"] = "WARN"
            d.set_state("WARN", "Water rising near air intake")
        d.tick()
    d.event("CRANK_DENIED", "Start refused: flood latch active", "BLOCK")
    d.tick()
    for depth in (250, 120, 30, 0):   # water drains, but the latch keeps BLOCK
        d.sensors["water_mm"] = depth
        d.reason = "Flood latch: service inspection required"
        d.tick()
    d.event("SERVICE_RESET", "Technician cleared flood latch")
    d.modules["water"] = "SAFE"
    d.set_state("SAFE", SAFE_REASON)
    d.tick(3)


def gas_leak(d: FakeDevice) -> None:
    print("\n== Gas leak with refused override ==")
    d.tick(2)
    for ppm in (400, 1200, 2600, 4300, 6002):
        d.sensors["gas_ppm"] = ppm
        if ppm >= 5000:
            d.modules["gas"] = "BLOCK"
            d.set_state("BLOCK", f"Fuel gas leak detected ({ppm:,} ppm)")
        elif ppm >= 1000:
            d.modules["gas"] = "WARN"
            d.set_state("WARN", f"Gas level elevated ({ppm:,} ppm)")
        d.tick()
    d.event("CRANK_DENIED", "Start refused: gas leak", "BLOCK")
    d.tick()
    d.event("OVERRIDE_REQUEST", "Driver requested override", "BLOCK")
    d.tick()
    d.event("OVERRIDE_DENIED", "Override not allowed for a gas leak", "BLOCK")
    d.tick(2)
    for ppm in (3000, 900, 200):      # bonnet opened, gas vents
        d.sensors["gas_ppm"] = ppm
        if ppm < 1000:
            d.modules["gas"] = "SAFE"
            d.set_state("SAFE", SAFE_REASON)
        else:
            d.modules["gas"] = "WARN"
            d.set_state("WARN", f"Gas level elevated ({ppm:,} ppm)")
        d.tick()
    d.tick(2)


def rodent_cross_check(d: FakeDevice) -> None:
    print("\n== Rodent + current cross-check ==")
    d.tick(2)
    d.sensors["rodent"] = True
    d.modules["rodent"] = "WARN"
    d.set_state("WARN", "Rodent activity detected in engine bay")
    d.tick(2)
    d.event("OVERRIDE_START", "Driver override at WARN (rodent activity)", "WARN")
    d.tick()
    for amps in (0.4, 1.1, 1.8):      # abnormal current draw while parked
        d.sensors["current_a"] = amps
        d.tick()
    d.modules["cross"] = "BLOCK"
    d.event("DIAGNOSIS", "Rodent activity + 1.8 A parked current draw: likely chewed wiring", "BLOCK")
    d.set_state("BLOCK", "Cross-check: wiring damage suspected")
    d.tick()
    d.event("CRANK_DENIED", "Start refused: wiring damage suspected", "BLOCK")
    d.tick(3)


def go_offline(d: FakeDevice) -> None:
    print("\n== Device goes offline ==")
    d.tick(3)
    print("  ...dropping the connection (no goodbye). The broker sends the last will now,")
    print("  and the backend's 15 s watchdog will also notice the silence.")
    d.vanish()


SCENARIOS = {"normal": normal_start, "flood": flood, "gas": gas_leak,
             "rodent": rodent_cross_check, "offline": go_offline}


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app.config import Settings
    s = Settings()

    p = argparse.ArgumentParser(description="Fake Engine Bay Guardian device")
    p.add_argument("--scenario", choices=[*SCENARIOS, "all"], default="all")
    p.add_argument("--device-id", default="ebg-fake" + secrets.token_hex(2),
                   help="default: a new random ebg-fakeXXXX each run")
    p.add_argument("--host", default=s.mqtt_host)
    p.add_argument("--port", type=int, default=s.mqtt_port)
    args = p.parse_args()

    d = FakeDevice(args.host, args.port, args.device_id, s.mqtt_topic_prefix)
    d.connect()
    names = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    for name in names:
        SCENARIOS[name](d)
    if "offline" not in names:
        d.goodbye()
    print(f"\nDone. Device id: {args.device_id}  ->  http://localhost:8000/api/devices/{args.device_id}/report")


if __name__ == "__main__":
    main()
