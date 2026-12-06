#!/usr/bin/env python3
"""Anker SOLIX V1 Smart EV Charger simulator (Modbus TCP).

Implements the register map from the Anker Modbus protocol V1.0.0 well enough to develop and
test the Home Assistant integration and the evcc charger against it before a real wallbox
is available. Pure asyncio, no dependencies.

    python3 simulator/v1sim.py --port 5020 --rated 16 --phases 3

A small HTTP endpoint (default :8299) plays the car:
    curl localhost:8299/plug        vehicle connected (state B)
    curl localhost:8299/unplug      vehicle disconnected (state A)
    curl localhost:8299/full        vehicle stops drawing (vehicle paused, state B)
    curl localhost:8299/hungry      vehicle wants energy again
    curl localhost:8299/state       JSON dump
    curl localhost:8299/fault       raise an alarm bit, /clear to clear it

Behaviour (documented or assumed, see docs/registers.md):
- 21000 = 1 starts, 2 stops charging; reads back 0 like the real charger. 21001 = amps x 10; below 6 A charging pauses.
- 21005 = 0 auto / 1 single / 2 three phases. A change while charging pauses ~5 s
  (state B), then resumes on the new phase count; 20087 reports 1 or 3.
- 21003 = communication timeout in seconds. If set and no request arrives for that long,
  the charger falls back to its own max current (fallback_current) - the real behaviour is
  unknown, see --timeout-mode.
- At most two simultaneous clients, like the real device.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components" / "anker_solix_v1"))
import protocol as P  # noqa: E402


def words(s: str, n: int) -> list[int]:
    b = s.encode()[: n * 2].ljust(n * 2, b"\x00")
    return [(b[i] << 8) | b[i + 1] for i in range(0, n * 2, 2)]


def u32w(v: int) -> list[int]:
    v &= 0xFFFFFFFF
    return [v >> 16, v & 0xFFFF]


class Charger:
    def __init__(self, rated: int, phases: int, model: str, timeout_mode: str):
        self.rated = rated  # A
        self.supply_phases = phases  # 1 or 3 (installation)
        self.model = model
        self.timeout_mode = timeout_mode  # "any" request resets, or only "write"
        self.reg: dict[int, int] = {}
        self.plugged = False
        self.wants = True
        self.enabled = False  # start/stop command state
        self.max_current = rated * P.CURRENT_SCALE
        self.phase_setting = P.PHASE_AUTO
        self.active_phases = phases
        self.switch_until = 0.0
        self.timeout = 0
        self.last_contact = time.time()
        self.timed_out = False
        self.fallback_current = rated * P.CURRENT_SCALE
        self.session_start = None
        self.energy_wh = 0.0
        self.last_tick = time.time()
        self.alarm = 0
        self.boost = 0
        self._ident()

    def _ident(self):
        r = self.reg
        r[20000] = 5191
        for i, w in enumerate(words(self.model, 10)):
            r[20001 + i] = w
        for i, w in enumerate(words("AS5191SIM0000001", 12)):
            r[20011 + i] = w
        for i, w in enumerate(words("v1.2.3", 6)):
            r[20023 + i] = w
        for i, w in enumerate(words("HW1.0", 6)):
            r[20029 + i] = w
        rated_w = 230 * self.rated * self.supply_phases
        for a, v in ((20035, rated_w), (20037, 6), (20039, self.rated)):
            r[a], r[a + 1] = u32w(v)

    # --- state machine
    def charging_current(self) -> float:
        if self.timed_out:
            return self.fallback_current / P.CURRENT_SCALE
        return min(self.max_current / P.CURRENT_SCALE, self.rated)

    def is_charging(self) -> bool:
        return (
            self.plugged
            and self.wants
            and self.enabled
            and time.time() >= self.switch_until
            and self.charging_current() >= P.MIN_CHARGE_CURRENT
            and self.alarm == 0
        )

    def tick(self):
        now = time.time()
        dt, self.last_tick = now - self.last_tick, now
        if self.timeout and now - self.last_contact > self.timeout and not self.timed_out:
            self.timed_out = True
            print(f"[sim] communication timeout ({self.timeout}s) -> fallback {self.fallback_current / 10} A")
        r = self.reg
        ch = self.is_charging()
        n = self.active_phases if ch else 0
        cur = self.charging_current() if ch else 0.0
        volts = [230 + random.uniform(-2, 2) for _ in range(3)]
        amps = [cur if i < n else 0.0 for i in range(3)]
        watts = [int(volts[i] * amps[i]) for i in range(3)]
        if ch:
            self.energy_wh += sum(watts) * dt / 3600
            if self.session_start is None:
                self.session_start = now
        for i in range(3):
            r[20053 + i] = int(volts[i] * 10)
            r[20056 + i] = int(volts[i] * 1.732 * 10) if self.supply_phases == 3 else 0
            r[20059 + i] = int(round(amps[i] * 10))  # 0.1 A, as the real charger
            r[20062 + 2 * i], r[20063 + 2 * i] = u32w(watts[i])
            r[20076 + 2 * i], r[20077 + 2 * i] = u32w(watts[i])
            r[20070 + 2 * i], r[20071 + 2 * i] = u32w(0)
        r[20068], r[20069] = u32w(sum(watts))
        dur = int(now - self.session_start) if self.session_start and self.plugged else 0
        r[20082], r[20083] = u32w(dur)
        r[20084], r[20085] = u32w(int(self.energy_wh))
        r[20086] = 1 if (self.enabled and self.plugged) else 0
        r[20087] = (1 if self.active_phases == 1 else 3) if ch else 0  # real charger: 0 unless charging
        r[20088] = 0
        r[20089] = 0
        r[20090] = 0
        if not self.plugged:
            cp, status = 0, 0
        elif ch:
            cp, status = 6, 2
        elif self.alarm:
            cp, status = 7, 8
        else:
            cp = 4 if self.enabled else 3
            status = 4 if (self.enabled and not self.wants) else (3 if self.enabled else 1)
        r[20091] = {0: 11742, 3: 8900, 4: 8900, 6: 5900, 7: 0}.get(cp, 0)  # mV
        r[20092] = cp
        r[20093] = 218 + int(cur * 5)  # 0.1 degC
        r[20094] = 215 + int(cur * 5)
        r[20095] = self.boost
        r[20096] = 100
        r[20097] = status
        r[20098] = 0
        r[20099] = 0
        r[20100] = 1
        for i in range(12):
            r[20041 + i] = self.alarm if i == 0 else 0
        r[21000] = 0  # the real charger (fw 1.0.6.6) does not keep the command: reads 0, also while charging
        r[21001] = self.max_current
        r[21002] = self.boost
        r[21003] = self.timeout
        r[21004] = 0
        r[21005] = self.phase_setting

    def write(self, addr: int, value: int) -> bool:
        self.last_contact = time.time()
        if self.timed_out:
            self.timed_out = False
            print("[sim] communication restored")
        if addr == P.REG_CHARGING_COMMAND and value in (P.CMD_START, P.CMD_STOP):
            self.enabled = value == P.CMD_START
            if not self.enabled:
                self.session_start = None if not self.plugged else self.session_start
        elif addr == P.REG_MAX_CURRENT and 0 <= value <= self.rated * P.CURRENT_SCALE:
            self.max_current = value
        elif addr == P.REG_BOOST and value in (0, 1):
            self.boost = value
        elif addr == P.REG_TIMEOUT and (value == 0 or value >= P.MIN_TIMEOUT):
            self.timeout = value
        elif addr == P.REG_PHASES and value in (0, 1, 2):
            if self.supply_phases == 1 and value == P.PHASE_THREE:
                return False
            self.phase_setting = value
            want = 1 if value == P.PHASE_SINGLE else self.supply_phases
            if want != self.active_phases:
                if self.is_charging():
                    self.switch_until = time.time() + 5
                self.active_phases = want
                print(f"[sim] phases -> {want}")
        else:
            return False
        print(f"[sim] write {addr} = {value}")
        self.tick()
        return True

    def read(self, addr: int, count: int) -> list[int] | None:
        if self.timeout_mode == "any":
            self.last_contact = time.time()
            self.timed_out = False
        self.tick()
        if not all(a in self.reg for a in range(addr, addr + count)):
            return None
        return [self.reg[a] & 0xFFFF for a in range(addr, addr + count)]


class Server:
    MAX_CLIENTS = 2

    def __init__(self, ch: Charger, input_ok: bool, holding_ro: bool = False):
        self.ch = ch
        self.clients = 0
        self.input_ok = input_ok
        self.holding_ro = holding_ro

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        peer = writer.get_extra_info("peername")
        if self.clients >= self.MAX_CLIENTS:
            print(f"[sim] refusing {peer}: already {self.clients} clients")
            writer.close()
            return
        self.clients += 1
        print(f"[sim] client {peer} connected ({self.clients}/{self.MAX_CLIENTS})")
        try:
            while True:
                hdr = await reader.readexactly(7)
                tid, pid, length, unit = struct.unpack(">HHHB", hdr)
                pdu = await reader.readexactly(length - 1)
                resp = self.pdu(pdu)
                writer.write(struct.pack(">HHHB", tid, pid, len(resp) + 1, unit) + resp)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.clients -= 1
            print(f"[sim] client {peer} gone ({self.clients}/{self.MAX_CLIENTS})")
            writer.close()

    def pdu(self, pdu: bytes) -> bytes:
        fc = pdu[0]
        err = lambda code: bytes([fc | 0x80, code])  # noqa: E731
        if fc in (3, 4):
            addr, count = struct.unpack(">HH", pdu[1:5])
            if fc == 4 and not self.input_ok:
                return err(1)
            # like the real charger: the read-only block is input registers only
            if fc == 3 and addr < 21000 and not self.holding_ro:
                return err(2)
            if not 1 <= count <= 125:
                return err(3)
            vals = self.ch.read(addr, count)
            if vals is None:
                return err(2)
            return bytes([fc, count * 2]) + struct.pack(f">{count}H", *vals)
        if fc == 6:
            addr, val = struct.unpack(">HH", pdu[1:5])
            if not 21000 <= addr <= 21005:
                return err(2)
            return pdu[:5] if self.ch.write(addr, val) else err(3)
        if fc == 16:
            addr, count, _n = struct.unpack(">HHB", pdu[1:6])
            vals = struct.unpack(f">{count}H", pdu[6 : 6 + count * 2])
            for i, v in enumerate(vals):
                if not 21000 <= addr + i <= 21005 or not self.ch.write(addr + i, v):
                    return err(2 if not 21000 <= addr + i <= 21005 else 3)
            return pdu[:5]
        return err(1)


async def http_control(ch: Charger, port: int):
    async def handle(reader, writer):
        line = (await reader.readline()).decode(errors="replace")
        path = line.split(" ")[1] if " " in line else "/"
        while (await reader.readline()) not in (b"\r\n", b"\n", b""):
            pass
        if path == "/plug":
            ch.plugged, ch.wants = True, True
            ch.energy_wh, ch.session_start = 0.0, None
        elif path == "/unplug":
            ch.plugged = False
            ch.session_start = None
        elif path == "/full":
            ch.wants = False
        elif path == "/hungry":
            ch.wants = True
        elif path == "/fault":
            ch.alarm = 1
        elif path == "/clear":
            ch.alarm = 0
        ch.tick()
        body = json.dumps({
            "plugged": ch.plugged, "wants": ch.wants, "enabled": ch.enabled,
            "max_current_A": ch.max_current / P.CURRENT_SCALE, "phase_setting": ch.phase_setting,
            "active_phases": ch.active_phases, "charging": ch.is_charging(),
            "power_W": (ch.reg[20068] << 16) | ch.reg[20069], "energy_Wh": round(ch.energy_wh, 1),
            "timeout_s": ch.timeout, "timed_out": ch.timed_out, "cp": ch.reg[20092], "status": ch.reg[20097],
        }) + "\n"
        writer.write(f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n{body}".encode())
        await writer.drain()
        writer.close()
    return await asyncio.start_server(handle, "0.0.0.0", port)


async def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=5020)
    ap.add_argument("--http", type=int, default=8299)
    ap.add_argument("--rated", type=int, default=16, choices=(16, 32), help="rated current per phase (A)")
    ap.add_argument("--phases", type=int, default=3, choices=(1, 3), help="supply phases of the installation")
    ap.add_argument("--model", default="A5191GZ3")
    ap.add_argument("--timeout-mode", choices=("any", "write"), default="any",
                    help="what resets the 21003 communication timeout on the simulated charger")
    ap.add_argument("--no-input-registers", action="store_true", help="answer FC04 with an illegal-function error")
    ap.add_argument("--plugged", action="store_true", help="start with a vehicle connected")
    ap.add_argument("--holding-ro", action="store_true", help="also answer the read-only block as holding registers")
    a = ap.parse_args()
    ch = Charger(a.rated, a.phases, a.model, a.timeout_mode)
    ch.plugged = a.plugged
    ch.tick()
    srv = Server(ch, not a.no_input_registers, a.holding_ro)
    mb = await asyncio.start_server(srv.handle, a.host, a.port)
    hs = await http_control(ch, a.http)
    print(f"[sim] Anker SOLIX V1 simulator: modbus {a.host}:{a.port}, control http://0.0.0.0:{a.http}/ "
          f"(model {a.model}, {a.rated} A, {a.phases}-phase supply)")
    async with mb, hs:
        await asyncio.gather(mb.serve_forever(), hs.serve_forever())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
