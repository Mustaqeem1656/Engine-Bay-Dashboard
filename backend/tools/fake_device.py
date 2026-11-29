"""Pretend to be the ESP32: publish realistic status/event messages to the MQTT broker.

Lets you test the backend and the dashboard's Live mode without Wokwi. The messages have
exactly the firmware's JSON shape, event names and reason texts (firmware/README.md),
plus device_id / boot_id / seq like the Phase 3 firmware.

Usage (from backend/, venv active):
    python tools/fake_device.py --scenario all
    python tools/fake_device.py --scenario gas --device-id ebg-myfake01

The scenarios follow the firmware's demo script, but some waits are shortened
(gas clear hold 30 s -> 5 s, battery drain hold 30 s -> 3 s, sensor warm-up 10 s -> 3 s).
The real decisions are made only by the firmware; this script just replays them.
"""
import argparse
import json
import secrets
import sys
import threading
import time

import paho.mqtt.client as mqtt

ALL_CLEAR = "All clear"
MODULES = ("water", "rodent", "gas", "fire", "battery", "crosscheck")


class FakeDevice:
    def __init__(self, host: str, port: int, device_id: str, prefix: str = "ebg"):
        self.device_id = device_id
        self.topic = f"{prefix}/{device_id}"
        self.boot_id = secrets.randbits(32)   # new random value at every "boot"
        self.seq = 0
        self.t0 = time.monotonic()
        self.state, self.reason, self.diagnosis = "SAFE", ALL_CLEAR, ""
        self.s = {"water_depth_cm": 0.0, "water_rise_cm_min": 0.0, "intake_wet": False,
                  "water_sensor_fault": False, "gas_ppm": 110, "motion_events_window": 0,
                  "harness_critical": "OK", "harness_aux": "OK", "temp_c": 24.0, "temp_rise_c_min": 0.0,
                  "smoke_pct": 0, "current_ma": 30, "drain_active": False, "short_active": False,
                  "battery_v": 12.70, "battery_soc_pct": 100, "battery_rate_v_min": 0.0, "minutes_to_flat": -1}
        self.latched = {"water": False, "harness": False, "gas": False, "fire": False}
        self.modules = {m: "SAFE" for m in MODULES}
        self.pending_events: list[dict] = []

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"{device_id}-{secrets.token_hex(2)}")
        # Last will: the broker publishes this for us if we vanish without saying goodbye.
        self.client.will_set(f"{self.topic}/online", "false", qos=1, retain=True)
        self.connected = threading.Event()
        self.client.on_connect = lambda c, u, f, rc, p: rc.is_failure or self.connected.set()
        self.host, self.port = host, port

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
        msg = {"type": kind, "t_ms": int((time.monotonic() - self.t0) * 1000), **body,
               "device_id": self.device_id, "boot_id": self.boot_id, "seq": self.seq}
        self.client.publish(f"{self.topic}/{kind}", json.dumps(msg, separators=(",", ":")), qos=0)
        if kind == "event":
            print(f"  seq {self.seq:4d}  EVENT  {msg['event']:<21} {msg['state']:<5} {msg['detail']}")
        else:
            print(f"  seq {self.seq:4d}  status {self.state:<5} {self.reason}")

    def event(self, name: str, detail: str = "", state: str | None = None) -> None:
        self.pending_events.append({"event": name, "state": state or self.state, "detail": detail})

    def decide(self, state: str, reason: str) -> None:
        """Like the firmware's decide(): STATE_CHANGE on a new state, REASON_CHANGE on a new reason."""
        if state != self.state:
            self.event("STATE_CHANGE", f"{self.state} -> {state}: {reason}", state)
        elif reason != self.reason:
            self.event("REASON_CHANGE", reason, state)
        self.state, self.reason = state, reason

    def tick(self, seconds: int = 1) -> None:
        """Like the firmware: events go out as they happen, the status once per second."""
        for _ in range(seconds):
            for ev in self.pending_events:
                self._publish("event", ev)
            self.pending_events.clear()
            self._publish("status", {"state": self.state, **self.s, "latched": dict(self.latched),
                                     "modules": dict(self.modules), "diagnosis": self.diagnosis,
                                     "reason": self.reason})
            time.sleep(1)

    def boot(self) -> None:
        self.event("BOOT", "Engine Bay Guardian phase 2")
        self.modules["gas"] = "WARN"
        self.decide("WARN", "Gas sensor warming up")
        self.tick(3)
        self.modules["gas"] = "SAFE"
        self.decide("SAFE", ALL_CLEAR)
        self.tick()


# ----- scenarios -----
def normal_start(d: FakeDevice) -> None:
    print("\n== Normal start ==")
    d.tick(2)
    d.event("CRANK_ALLOWED", "NORMAL")
    d.tick(2)
    d.event("CRANK_END", "")
    d.tick(2)


def flood(d: FakeDevice) -> None:
    print("\n== Flood with latch, emergency override and service reset ==")
    for depth in (4.0, 9.5, 15.5, 22.0, 31.0, 35.0):
        d.s["water_depth_cm"], d.s["water_rise_cm_min"] = depth, 6.0
        if depth >= 30:
            d.latched["water"], d.modules["water"] = True, "BLOCK"
            d.decide("BLOCK", "Water near intake level")
        elif depth >= 15:
            d.modules["water"] = "WARN"
            d.decide("WARN", "Water at underbody")
        d.tick()
    d.event("CRANK_DENIED", "Water near intake level")
    d.tick()
    for depth in (20.0, 8.0, 0.0):          # water drains, but the latch keeps it BLOCKed
        d.s["water_depth_cm"], d.s["water_rise_cm_min"] = depth, -12.0
        d.decide("BLOCK", "Flood exposure: inspect intake")
        d.tick()
    d.s["water_rise_cm_min"] = 0.0
    d.event("OVERRIDE_START", "Driver overrode: Flood exposure: inspect intake")
    d.event("CRANK_ALLOWED", "OVERRIDE")    # water may be overridden for an emergency escape
    d.tick(2)
    d.event("CRANK_END", "")
    d.tick()
    d.latched["water"], d.modules["water"] = False, "SAFE"
    d.event("SERVICE_RESET", "Latch cleared after inspection")
    d.decide("SAFE", ALL_CLEAR)
    d.tick(2)


def gas_leak(d: FakeDevice) -> None:
    print("\n== CNG gas leak with refused override ==")
    for ppm in (600, 1500, 3200, 6002):
        d.s["gas_ppm"] = ppm
        if ppm >= 5000:
            d.latched["gas"], d.modules["gas"] = True, "BLOCK"
            d.decide("BLOCK", "Fuel gas leak detected")
        elif ppm >= 1000:
            d.modules["gas"] = "WARN"
            d.decide("WARN", "Gas traces detected")
        d.tick()
    d.event("CRANK_DENIED", "Override refused: fire/gas risk")   # SERVICE held + START
    d.tick()
    d.event("CRANK_DENIED", "Fuel gas leak detected")            # plain START
    d.tick()
    d.s["gas_ppm"] = 90                                          # bonnet opened, gas vents
    d.decide("BLOCK", "Gas clearing: wait")
    d.tick(5)
    d.latched["gas"], d.modules["gas"] = False, "SAFE"
    d.event("GAS_CLEARED", "Gas below warn level for hold time")
    d.decide("SAFE", ALL_CLEAR)
    d.tick(2)


def rodent_cross_check(d: FakeDevice) -> None:
    print("\n== Rodent + current cross-check ==")
    d.s["current_ma"] = 200                  # parked current: should be tens of mA
    d.tick(3)
    d.s["drain_active"], d.modules["battery"] = True, "WARN"
    d.decide("WARN", "Abnormal battery drain")
    d.tick()
    d.event("MOTION", "Movement detected in engine bay")
    d.s["motion_events_window"], d.modules["rodent"] = 1, "WARN"
    d.diagnosis, d.modules["crosscheck"] = "Rodent + current: chewed wire?", "BLOCK"
    d.event("DIAGNOSIS", d.diagnosis)        # logged before the new overall state
    d.decide("BLOCK", d.diagnosis)
    d.tick(2)
    d.event("CRANK_DENIED", "Override refused: fire/gas risk")   # no override for a likely short
    d.tick(2)
    d.s["current_ma"], d.s["drain_active"], d.modules["battery"] = 30, False, "SAFE"
    d.diagnosis, d.modules["crosscheck"] = "", "SAFE"
    d.decide("WARN", "Animal may be in bay")
    d.tick(3)


def go_offline(d: FakeDevice) -> None:
    print("\n== Device goes offline ==")
    d.tick(3)
    print("  ...dropping the connection without a goodbye. The broker publishes the last will,")
    print("  and the backend's 15 s watchdog notices the silence.")
    d.vanish()


SCENARIOS = {"normal": normal_start, "flood": flood, "gas": gas_leak,
             "rodent": rodent_cross_check, "offline": go_offline}


def main() -> None:
    from pathlib import Path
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
    d.boot()
    names = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    for name in names:
        SCENARIOS[name](d)
    if "offline" not in names:
        d.goodbye()
    print(f"\nDone. Device id: {args.device_id}  ->  http://localhost:8000/api/devices/{args.device_id}/report")


if __name__ == "__main__":
    main()
