"""Alert rules, checked by capturing what the ConsoleNotifier prints."""
import pytest

from app.alerts import AlertEngine
from app.notifiers import ConsoleNotifier
from conftest import DEV, event_msg, status_msg


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def log_file(tmp_path):
    return tmp_path / "alerts.log"


@pytest.fixture
def engine(clock, log_file):
    return AlertEngine(ConsoleNotifier(log_path=str(log_file), color=False),
                       dedup_s=60, offline_timeout_s=15, clock=clock)


def alerts(capsys):
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith("[ALERT]")]


def test_block_triggers_alert_with_sensor_values(engine, capsys, log_file):
    engine.on_status(DEV, status_msg(1))
    engine.on_status(DEV, status_msg(2, state="BLOCK", reason="Fuel gas leak detected", gas_ppm=6002))
    out = alerts(capsys)
    assert len(out) == 1
    assert DEV in out[0] and "BLOCK – Fuel gas leak detected" in out[0] and "Do NOT start" in out[0]
    assert "gas 6,002 ppm" in out[0]
    assert log_file.read_text(encoding="utf-8").strip() == out[0]


def test_state_change_event_waits_for_fresh_status(engine, capsys):
    # Firmware order: STATE_CHANGE event first, status with the new values up to 1 s later
    engine.on_status(DEV, status_msg(1, state="WARN", reason="Gas traces detected", gas_ppm=4800))
    engine.on_event(DEV, event_msg(2, event="STATE_CHANGE", state="BLOCK",
                                   detail="WARN -> BLOCK: Fuel gas leak detected"))
    assert alerts(capsys) == []                       # waiting for the next status
    engine.on_status(DEV, status_msg(3, state="BLOCK", reason="Fuel gas leak detected", gas_ppm=6002))
    out = alerts(capsys)
    assert len(out) == 1                              # event + status = one alert
    assert "BLOCK – Fuel gas leak detected" in out[0] and "gas 6,002 ppm" in out[0]


def test_pending_alert_sent_after_2s_without_status(engine, clock, capsys):
    engine.on_event(DEV, event_msg(1, event="FIRE_ALERT", detail="Short circuit: fire risk"))
    clock.t += 1
    engine.tick()
    assert alerts(capsys) == []
    clock.t += 1.5
    engine.tick()
    out = alerts(capsys)
    assert len(out) == 1 and "FIRE RISK – Short circuit: fire risk" in out[0]


def test_buffered_burst_keeps_every_alert(engine, capsys):
    # After a reconnect the firmware flushes its offline buffer: several events in a row
    engine.on_event(DEV, event_msg(1, event="STATE_CHANGE", state="BLOCK", detail="SAFE -> BLOCK: Water at air intake"))
    engine.on_event(DEV, event_msg(2, event="CRANK_DENIED", detail="Water at air intake"))
    engine.on_event(DEV, event_msg(3, event="STATE_CHANGE", state="SAFE", detail="BLOCK -> SAFE: All clear"))
    engine.on_status(DEV, status_msg(4))
    out = alerts(capsys)
    assert ["BLOCK" in out[0], "CRANK DENIED" in out[1], "SAFE again" in out[2]] == [True, True, True]


def test_repeat_block_within_60s_is_suppressed(engine, clock, capsys):
    for i, state in enumerate(["SAFE", "BLOCK", "SAFE", "BLOCK", "SAFE", "BLOCK"]):  # flickering sensor
        clock.t += 5
        engine.on_status(DEV, status_msg(i, state=state, reason="Gas" if state == "BLOCK" else ""))
    out = alerts(capsys)
    assert sum("BLOCK" in line for line in out) == 1
    assert sum("SAFE again" in line for line in out) == 1  # recovery also deduped

    clock.t += 61
    engine.on_status(DEV, status_msg(10, state="SAFE"))
    engine.on_status(DEV, status_msg(11, state="BLOCK", reason="Gas"))
    assert sum("BLOCK" in line for line in alerts(capsys)) == 1


def test_different_reason_is_not_suppressed(engine, capsys):
    engine.on_status(DEV, status_msg(1, state="BLOCK", reason="Flood"))
    engine.on_status(DEV, status_msg(2, state="WARN", reason="Water receding"))
    engine.on_status(DEV, status_msg(3, state="BLOCK", reason="Fire risk"))
    assert len(alerts(capsys)) == 2


def test_safe_after_block_sends_recovery(engine, capsys):
    engine.on_status(DEV, status_msg(1, state="BLOCK", reason="Flood"))
    engine.on_status(DEV, status_msg(2, state="WARN", reason="Latched"))
    engine.on_status(DEV, status_msg(3, state="SAFE"))
    out = alerts(capsys)
    assert "SAFE again" in out[-1] and len(out) == 2


def test_recovery_from_a_different_block_is_not_suppressed(engine, clock, capsys):
    engine.on_status(DEV, status_msg(1, state="BLOCK", reason="Flood"))
    engine.on_status(DEV, status_msg(2, state="SAFE"))
    clock.t += 10
    engine.on_status(DEV, status_msg(3, state="BLOCK", reason="Gas leak"))
    engine.on_status(DEV, status_msg(4, state="SAFE"))
    assert sum("SAFE again" in line for line in alerts(capsys)) == 2


def test_safe_without_block_sends_nothing(engine, capsys):
    engine.on_status(DEV, status_msg(1, state="WARN", reason="Water rising"))
    engine.on_status(DEV, status_msg(2, state="SAFE"))
    assert alerts(capsys) == []


@pytest.mark.parametrize("name", ["FIRE_ALERT", "DIAGNOSIS", "CRANK_DENIED", "OVERRIDE_START"])
def test_event_triggers(engine, capsys, name):
    engine.on_event(DEV, event_msg(1, event=name, detail="something"))
    engine.on_status(DEV, status_msg(2, state="BLOCK", reason="x"))
    out = [line for line in alerts(capsys) if "something" in line]
    assert len(out) == 1


def test_other_events_are_quiet(engine, capsys):
    for i, name in enumerate(["BOOT", "SELF_TEST", "MOTION", "REASON_CHANGE", "CRANK_ALLOWED", "CRANK_END",
                              "START_NEEDS_CONFIRM", "SERVICE_RESET", "SERVICE_RESET_REFUSED", "GAS_CLEARED"]):
        engine.on_event(DEV, event_msg(i, event=name, state="SAFE"))
    engine.on_status(DEV, status_msg(99))
    assert alerts(capsys) == []


def test_offline_after_15s_without_status(engine, clock, capsys):
    engine.on_status(DEV, status_msg(1))
    clock.t += 14
    engine.tick()
    assert alerts(capsys) == []
    clock.t += 2
    engine.tick()
    engine.tick()           # only once
    out = alerts(capsys)
    assert len(out) == 1 and "OFFLINE" in out[0]


def test_offline_from_last_will(engine, capsys):
    engine.on_status(DEV, status_msg(1))
    engine.on_online(DEV, False)
    out = alerts(capsys)
    assert len(out) == 1 and "OFFLINE" in out[0]


def test_colour_codes(capsys):
    from app.notifiers import GREEN, RED, Alert
    n = ConsoleNotifier(color=True)
    n.send(Alert(RED, DEV, "x"))
    n.send(Alert(GREEN, DEV, "y"))
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("\033[91m[ALERT]") and out[1].startswith("\033[92m[ALERT]")


def test_broken_notifier_does_not_raise(clock):
    class Broken:
        def send(self, alert):
            raise RuntimeError("boom")
    AlertEngine(Broken(), clock=clock).on_status(DEV, status_msg(1, state="BLOCK", reason="x"))
