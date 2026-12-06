"""Protocol decoding and an end-to-end round trip against the simulator (no Home Assistant needed)."""

from __future__ import annotations

import asyncio
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "custom_components" / "anker_solix_v1"))
import protocol as P  # noqa: E402

from pymodbus.client import AsyncModbusTcpClient  # noqa: E402


def test_string_and_u32():
    regs = [(ord("A") << 8) | ord("5"), (ord("1") << 8) | ord("9"), (ord("1") << 8), 0]
    assert P.string(regs) == "A5191"
    assert P.u32([0x0001, 0x0002], 0) == 65538
    assert P.s32([0xFFFF, 0xFFFF], 0) == -1
    assert P.s16(0xFFF6) == -10


def test_phase_current_scale():
    """Real charger, 3 phases at 14 A: 9110 W at 225.5 V, registers read 134."""
    regs = [0] * P.LIVE_COUNT
    for a in (20059, 20060, 20061):
        regs[a - P.LIVE_START] = 134
    live = P.parse_live(regs)
    assert live["current_l1"] == live["current_l3"] == 13.4


def test_enabled_state():
    charging = {"cp_raw": 6, "pwm_enabled": True, "status": "charging", "command": 0}       # C2
    stopped = {**charging, "cp_raw": 5, "pwm_enabled": False, "status": "completed"}     # C1: car still asks
    paused = {**charging, "cp_raw": 3, "pwm_enabled": False, "status": "completed"}      # B1
    unplugged = {**paused, "cp_raw": 0}
    assert P.enabled_state(charging, None) == (True, None)      # after restart, 21000 reads 0
    assert P.enabled_state(stopped, None) == (False, None)      # C1 is not "enabled"
    assert P.enabled_state(paused, None) == (False, None)
    assert P.enabled_state(charging, False) == (False, False)   # evcc stopped, car still drawing
    assert P.enabled_state(paused, True) == (True, True)        # started, car not drawing yet
    assert P.enabled_state(unplugged, True) == (False, None)    # unplug ends the command


def test_evcc_state():
    # same mapping as evcc/template/anker-solix-v1.yaml: 0 A, 3/4 B, 5/6/8/9 C, everything else F
    assert [P.evcc_state(x) for x in (0, 3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 99)] == \
        ["A", "B", "B", "C", "C", "F", "C", "C", "F", "F", "F", "F"]
    assert P.evcc_state(None) is None


def test_iec_state():
    assert [P.iec_state(x) for x in (0, 3, 4, 5, 6, 7, 8, 10, 11, 99)] == ["A", "B", "B", "C", "C", "F", "D", "E", "F", None]


def test_alarm_bits():
    assert P.parse_alarms([0b101, 0, 0x8000] + [0] * 9) == [0, 2, 47]


def test_parse_control():
    c = P.parse_control([1, 160, 0, 60, 0, 2])
    assert c["max_current"] == 16.0 and c["timeout"] == 60 and c["phase_setting"] == "3"


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture()
def sim():
    mb, http = _free_port(), _free_port()
    proc = subprocess.Popen([sys.executable, "-u", str(ROOT / "simulator" / "v1sim.py"), "--host", "127.0.0.1",
                             "--port", str(mb), "--http", str(http), "--plugged"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", mb), 0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield mb, f"http://127.0.0.1:{http}"
    proc.terminate()
    proc.wait(5)


def test_round_trip(sim):
    port, http = sim

    async def run():
        c = AsyncModbusTcpClient("127.0.0.1", port=port)
        await c.connect()
        ident = P.parse_identity((await c.read_input_registers(P.IDENT_START, count=P.IDENT_COUNT, device_id=1)).registers)
        assert ident.is_v1
        await c.write_register(P.REG_MAX_CURRENT, 100, device_id=1)
        await c.write_register(P.REG_CHARGING_COMMAND, P.CMD_START, device_id=1)
        live = P.parse_live((await c.read_input_registers(P.LIVE_START, count=P.LIVE_COUNT, device_id=1)).registers)
        assert live["status"] == "charging" and live["current_l3"] == 10.0 and live["phase_mode"] == 3
        assert (await c.read_holding_registers(P.LIVE_START, count=1, device_id=1)).isError()  # RO = input only
        await c.write_register(P.REG_PHASES, P.PHASE_SINGLE, device_id=1)
        live = P.parse_live((await c.read_input_registers(P.LIVE_START, count=P.LIVE_COUNT, device_id=1)).registers)
        assert live["status"] != "charging"  # pause while switching (20087 is 0 while not charging)
        urllib.request.urlopen(http + "/unplug").read()
        live = P.parse_live((await c.read_input_registers(P.LIVE_START, count=P.LIVE_COUNT, device_id=1)).registers)
        assert P.iec_state(live["cp_raw"]) == "A" and live["power"] == 0
        bad = await c.write_register(P.REG_MAX_CURRENT, 999, device_id=1)
        assert bad.isError()
        c.close()

    asyncio.run(run())


def test_two_client_limit(sim):
    port, _ = sim
    a, b = socket.create_connection(("127.0.0.1", port)), socket.create_connection(("127.0.0.1", port))
    time.sleep(0.2)
    third = socket.create_connection(("127.0.0.1", port))
    third.settimeout(1)
    assert third.recv(1) == b""  # closed by the simulator
    for s in (a, b, third):
        s.close()


def test_energy_accumulator():
    a = P.EnergyAccumulator()
    assert a.update(1500, 600) == 0          # first reading: running session not booked twice
    assert a.update(2500, 900) == 1000
    assert a.update(2500, 900) == 1000       # no change
    assert a.update(300, 60) == 1300         # new session, counter restarted
    assert a.update(800, 200) == 1800
    assert a.update(5000, 30) == 6800        # new session already past the old value (clock restarted)
    assert a.update(None) == 6800
    b = P.EnergyAccumulator(6800, 5000, 30)  # restored after a restart, same session continues
    assert b.update(5400, 120) == 7200
