#!/usr/bin/env python3
"""Day-one check for a real Anker SOLIX V1: answers the questions the Modbus document leaves open.

Read-only by default:
    python3 tools/day1-check.py 192.168.1.50

    - holding or input registers for the read-only block
    - 32-bit word order (rated power must be plausible)
    - max current scaling (compare with the value in the Anker app)
    - identity, firmware, live values, control registers, alarms
    - whether the charger announces itself over mDNS (_anker_power._udp)

With a car connected and you next to it, the write tests (each one restores the old value):
    python3 tools/day1-check.py 192.168.1.50 --write
        max current 6 A and back, phases fixed 3 -> 1 -> previous, start/stop
    python3 tools/day1-check.py 192.168.1.50 --write --timeout-test
        sets the communication timeout to 15 s, then only reads for 25 s: does reading count
        as communication, or does the charger fall back?

Writes a JSON report next to the script (day1-report-<serial>.json) to attach to issues.
Needs: pip install "pymodbus>=3.6"
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "anker_solix_v1"))
import protocol as P  # noqa: E402

from pymodbus.client import AsyncModbusTcpClient  # noqa: E402

report: dict = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "checks": {}}


def ok(name: str, good: bool | None, detail="") -> None:
    mark = {True: "OK  ", False: "FAIL", None: "INFO"}[good]
    print(f"[{mark}] {name}: {detail}")
    report["checks"][name] = {"ok": good, "detail": detail}


class C:
    def __init__(self, host, port, unit):
        self.c = AsyncModbusTcpClient(host, port=port, timeout=5, retries=1)
        self.unit = unit
        fn = self.c.read_holding_registers
        import inspect
        self.kw = "device_id" if "device_id" in inspect.signature(fn).parameters else "slave"

    async def read(self, fc, addr, n):
        f = self.c.read_holding_registers if fc == "holding" else self.c.read_input_registers
        r = await f(addr, count=n, **{self.kw: self.unit})
        if r.isError():
            raise RuntimeError(str(r))
        return list(r.registers)

    async def write(self, addr, v):
        r = await self.c.write_register(addr, v, **{self.kw: self.unit})
        if r.isError():
            raise RuntimeError(str(r))


async def main(a) -> int:
    c = C(a.host, a.port, a.unit)
    if not await c.c.connect():
        ok("connect", False, f"no Modbus TCP on {a.host}:{a.port} - is it enabled in the Anker app (Integrations)?")
        return 1
    ok("connect", True, f"{a.host}:{a.port}")

    fc = None
    for f in ("holding", "input"):
        try:
            regs = await c.read(f, P.IDENT_START, P.IDENT_COUNT)
            fc = f
            break
        except Exception as e:  # noqa: BLE001
            report["checks"][f"identity_{f}"] = str(e)
    if not fc:
        ok("register type", False, "identity block answers neither as holding nor as input registers")
        return 1
    ok("register type", True, f"read-only block answers as {fc} registers")
    report["register_fc"] = fc
    report["raw_identity"] = regs
    ident = P.parse_identity(regs)
    report["identity"] = ident.__dict__
    ok("model", ident.is_v1, f"{ident.model} sn {ident.serial} sw {ident.software} hw {ident.hardware}")

    # word order: rated power must look like 7400 / 11000 / 22000 W
    hi_lo = P.s32(regs, 35)
    lo_hi = (regs[36] << 16) | regs[35]
    plausible = lambda w: 3000 <= w <= 23000  # noqa: E731
    if plausible(hi_lo):
        ok("32-bit word order", True, f"high word first (rated power {hi_lo} W)")
    elif plausible(lo_hi):
        ok("32-bit word order", False, f"LOW word first (rated power {lo_hi} W) - protocol.u32 must be swapped")
    else:
        ok("32-bit word order", None, f"rated power unclear: {hi_lo} / {lo_hi} W (raw {regs[35]:#06x} {regs[36]:#06x})")
    ok("current limits", None, f"min output {ident.min_output_current}, max output {ident.max_output_current} (document lists odd units)")

    live = P.parse_live(await c.read(fc, P.LIVE_START, P.LIVE_COUNT))
    report["live"] = live
    ok("live values", None, f"status {live['status']}, CP {live['cp_state']} (raw {live['cp_raw']}), "
       f"{live['power']} W, {live['current_l1']}/{live['current_l2']}/{live['current_l3']} A, "
       f"{live['voltage_l1']}/{live['voltage_l2']}/{live['voltage_l3']} V, phases {live['phase_mode']}")
    v_ok = all(180 <= live[f"voltage_l{i}"] <= 260 for i in (1, 2, 3)) or 180 <= live["voltage_l1"] <= 260
    ok("voltage scaling (/10)", v_ok, f"L1 {live['voltage_l1']} V")
    alarms = P.parse_alarms(await c.read(fc, P.ALARM_START, P.ALARM_COUNT))
    ok("alarms", not alarms, f"active bits {alarms}" if alarms else "none")

    ctrl_raw = await c.read("holding", P.CTRL_START, P.CTRL_COUNT)
    report["raw_control"] = ctrl_raw
    ctrl = P.parse_control(ctrl_raw)
    report["control"] = ctrl
    ok("control registers", True, f"command {ctrl['command']}, max current raw {ctrl_raw[1]} -> {ctrl['max_current']} A "
       f"(compare with the app!), boost {ctrl['boost_set']}, timeout {ctrl['timeout']} s, phases {ctrl['phase_setting']}")
    try:
        await c.read("input", P.CTRL_START, 1)
        ok("control registers as input", None, "also readable with FC04")
    except Exception:  # noqa: BLE001
        pass

    # mDNS
    if shutil.which("dns-sd"):
        try:
            out = subprocess.run(["dns-sd", "-B", "_anker_power._udp", "local"], capture_output=True, text=True, timeout=6).stdout
        except subprocess.TimeoutExpired as e:
            out = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        ok("mDNS _anker_power._udp", None, "seen: " + (" | ".join(l.strip() for l in out.splitlines() if "Add" in l) or "nothing (scan fallback will be used)"))
    elif shutil.which("avahi-browse"):
        out = subprocess.run(["avahi-browse", "-trp", "_anker_power._udp"], capture_output=True, text=True, timeout=10).stdout
        ok("mDNS _anker_power._udp", None, out.strip() or "nothing (scan fallback will be used)")

    if a.write:
        print("\n--- write tests (car connected, you next to it) ---")
        old_cur, old_ph = ctrl_raw[1], ctrl_raw[5]
        await c.write(P.REG_MAX_CURRENT, 60)
        await asyncio.sleep(2)
        r = await c.read("holding", P.REG_MAX_CURRENT, 1)
        ok("write max current 6 A", r[0] == 60, f"readback {r[0]}")
        await c.write(P.REG_MAX_CURRENT, old_cur)
        for want, label, expect in ((P.PHASE_THREE, "three", 3), (P.PHASE_SINGLE, "single", 1)):
            await c.write(P.REG_PHASES, want)
            await asyncio.sleep(10)
            lv = P.parse_live(await c.read(fc, P.LIVE_START, P.LIVE_COUNT))
            ok(f"phases -> {label}", lv["phase_mode"] == expect, f"20087 = {lv['phase_mode']}, status {lv['status']}, "
               f"{lv['current_l1']}/{lv['current_l2']}/{lv['current_l3']} A")
        await c.write(P.REG_PHASES, old_ph)
        await c.write(P.REG_CHARGING_COMMAND, P.CMD_STOP)
        await asyncio.sleep(5)
        lv = P.parse_live(await c.read(fc, P.LIVE_START, P.LIVE_COUNT))
        ok("stop", lv["status"] != "charging", f"status {lv['status']}, {lv['power']} W")
        await c.write(P.REG_CHARGING_COMMAND, P.CMD_START)
        await asyncio.sleep(10)
        lv = P.parse_live(await c.read(fc, P.LIVE_START, P.LIVE_COUNT))
        ok("start", None, f"status {lv['status']}, {lv['power']} W (may stay paused if the car is full)")

    if a.timeout_test:
        print("\n--- timeout test: 15 s, reads only ---")
        old_to = ctrl_raw[3]
        await c.write(P.REG_MAX_CURRENT, 70)
        await c.write(P.REG_TIMEOUT, 15)
        t0 = time.time()
        seen = []
        while time.time() - t0 < 25:
            await asyncio.sleep(3)
            cr = await c.read("holding", P.CTRL_START, P.CTRL_COUNT)
            lv = P.parse_live(await c.read(fc, P.LIVE_START, P.LIVE_COUNT))
            seen.append((round(time.time() - t0), cr[1], lv["status"], lv["current_l1"]))
        changed = any(s[1] != 70 or s[2] != seen[0][2] for s in seen)
        ok("timeout with reads only", None, ("charger REACTED -> reads do not count, evcc needs the watchdog: "
            if changed else "nothing changed -> reads keep the connection alive: ") + str(seen))
        await c.write(P.REG_TIMEOUT, old_to if old_to >= P.MIN_TIMEOUT else 60)
        await c.write(P.REG_MAX_CURRENT, ctrl_raw[1])

    c.c.close()
    out = Path(__file__).with_name(f"day1-report-{(ident.serial or 'v1')[-6:]}.json")
    out.write_text(json.dumps(report, indent=2, default=str))
    print(f"\nreport: {out}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("host")
    ap.add_argument("--port", type=int, default=502)
    ap.add_argument("--unit", type=int, default=1)
    ap.add_argument("--write", action="store_true", help="run the write tests (car connected)")
    ap.add_argument("--timeout-test", action="store_true", help="test what the communication timeout reacts to")
    sys.exit(asyncio.run(main(ap.parse_args())))
