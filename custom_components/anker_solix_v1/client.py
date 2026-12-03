"""Async Modbus TCP client for the Anker SOLIX V1 (thin wrapper around pymodbus)."""

from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Literal

from pymodbus.client import AsyncModbusTcpClient

from . import protocol as P

_LOGGER = logging.getLogger(__name__)

RegisterFc = Literal["holding", "input"]


class V1Error(Exception):
    """Communication or protocol error."""


def _unit_kw(method) -> str:
    """pymodbus renamed `slave=` to `device_id=` in 3.10; support both."""
    try:
        params = inspect.signature(method).parameters
    except (TypeError, ValueError):
        return "device_id"
    return "device_id" if "device_id" in params else "slave"


class V1Client:
    """One connection to one charger. The V1 accepts at most two clients at a time."""

    def __init__(self, host: str, port: int = P.DEFAULT_PORT, unit_id: int = P.DEFAULT_UNIT_ID,
                 register_fc: RegisterFc | None = None, timeout: float = 5.0) -> None:
        self.host, self.port, self.unit_id = host, port, unit_id
        self.register_fc: RegisterFc | None = register_fc
        self._client = AsyncModbusTcpClient(host, port=port, timeout=timeout, retries=1)
        self._kw = _unit_kw(self._client.read_holding_registers)
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        if self._client.connected:
            return
        if not await self._client.connect():
            raise V1Error(f"cannot connect to {self.host}:{self.port}")

    def close(self) -> None:
        self._client.close()

    async def _read(self, fc: RegisterFc, address: int, count: int) -> list[int]:
        await self.connect()
        fn = self._client.read_holding_registers if fc == "holding" else self._client.read_input_registers
        try:
            res = await fn(address, count=count, **{self._kw: self.unit_id})
        except Exception as err:  # pymodbus raises ConnectionException, ModbusIOException, ...
            self._client.close()
            raise V1Error(f"read {address}+{count}: {err}") from err
        if res.isError() or len(getattr(res, "registers", []) or []) != count:
            raise V1Error(f"read {address}+{count} ({fc}) failed: {res}")
        return list(res.registers)

    async def read_ro(self, address: int, count: int) -> list[int]:
        """Read the read-only block; detects holding vs input registers on first use."""
        async with self._lock:
            if self.register_fc:
                return await self._read(self.register_fc, address, count)
            last: Exception | None = None
            for fc in ("holding", "input"):
                try:
                    regs = await self._read(fc, address, count)  # type: ignore[arg-type]
                except V1Error as err:
                    last = err
                    continue
                self.register_fc = fc  # type: ignore[assignment]
                _LOGGER.debug("V1 %s: read-only registers answer as %s registers", self.host, fc)
                return regs
            raise last or V1Error("no answer")

    async def read_rw(self, address: int, count: int) -> list[int]:
        async with self._lock:
            return await self._read("holding", address, count)

    async def write(self, address: int, value: int) -> None:
        async with self._lock:
            await self.connect()
            try:
                res = await self._client.write_register(address, int(value), **{self._kw: self.unit_id})
            except Exception as err:
                self._client.close()
                raise V1Error(f"write {address}={value}: {err}") from err
            if res.isError():
                raise V1Error(f"write {address}={value} refused: {res}")

    async def identity(self) -> P.Identity:
        return P.parse_identity(await self.read_ro(P.IDENT_START, P.IDENT_COUNT))

    async def snapshot(self) -> dict:
        live = P.parse_live(await self.read_ro(P.LIVE_START, P.LIVE_COUNT))
        alarms = P.parse_alarms(await self.read_ro(P.ALARM_START, P.ALARM_COUNT))
        ctrl = P.parse_control(await self.read_rw(P.CTRL_START, P.CTRL_COUNT))
        return {**live, **ctrl, "alarms": alarms}


async def probe(host: str, port: int, unit_id: int = P.DEFAULT_UNIT_ID, timeout: float = 3.0) -> tuple[P.Identity, RegisterFc]:
    """Connect, read the identity, close. Raises V1Error if it is not a V1."""
    c = V1Client(host, port, unit_id, timeout=timeout)
    try:
        ident = await c.identity()
    finally:
        c.close()
    if not ident.is_v1:
        raise V1Error(f"{host}:{port} is '{ident.model}', not an Anker SOLIX V1")
    return ident, c.register_fc or "holding"


async def scan(hosts: list[str], port: int, concurrency: int = 64, timeout: float = 0.5) -> list[tuple[str, P.Identity, RegisterFc]]:
    """Find V1 chargers among hosts: TCP connect on the Modbus port, then read the identity."""
    sem = asyncio.Semaphore(concurrency)
    found: list[tuple[str, P.Identity, RegisterFc]] = []

    async def one(h: str) -> None:
        async with sem:
            try:
                _r, w = await asyncio.wait_for(asyncio.open_connection(h, port), timeout)
            except (OSError, asyncio.TimeoutError):
                return
            w.close()
            try:
                ident, fc = await probe(h, port, timeout=2.0)
            except V1Error:
                return
            found.append((h, ident, fc))

    await asyncio.gather(*(one(h) for h in hosts))
    return found
