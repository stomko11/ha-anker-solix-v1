"""Polling coordinator for one Anker SOLIX V1."""

from __future__ import annotations

import logging
import time
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import protocol as P
from .client import V1Client, V1Error
from .const import CONF_KEEPALIVE, CONF_READ_ONLY, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class V1Coordinator(DataUpdateCoordinator[dict]):
    """Reads live data, alarms and the control registers every scan interval."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: V1Client, identity: P.Identity) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {client.host}",
                         update_interval=timedelta(seconds=interval))
        self.client = client
        self.identity = identity
        self.read_only: bool = entry.options.get(CONF_READ_ONLY, False)
        self.keepalive: bool = entry.options.get(CONF_KEEPALIVE, True)
        # user-set cap for the charging current (A); restored by the "current limit" number
        self.current_limit: float = float(self.max_current)
        self.raw_last: dict | None = None
        self._last_write = 0.0
        # last start/stop written by Home Assistant. 21000 does not keep the command on the
        # real charger (reads 0 while charging), so "enabled" cannot come from the register.
        self.commanded: bool | None = None

    @property
    def max_current(self) -> int:
        """Highest settable current (A) from the identity block, 16 A or 32 A."""
        v = self.identity.max_output_current
        return v if v in (16, 32) else (32 if self.identity.rated_power_w > 11500 else 16)

    async def _async_update_data(self) -> dict:
        try:
            data = await self.client.snapshot()
        except V1Error as err:
            raise UpdateFailed(str(err)) from err
        self.raw_last = data
        data["enabled"] = self._enabled(data)
        await self._keepalive(data)
        return data

    def _enabled(self, data: dict) -> bool:
        enabled, self.commanded = P.enabled_state(data, self.commanded)
        return enabled

    async def _keepalive(self, data: dict) -> None:
        """Re-write the current limit every half communication timeout (21003).

        A controller that only writes on change (evcc through Home Assistant, automations)
        would otherwise let the timeout expire and the charger fall back to its own limit.
        If Home Assistant stops, the charger still falls back after the timeout - on purpose.
        """
        if self.read_only:
            return
        # safety: never let the charger run above the user's current limit, whoever set it
        cur = data.get("max_current")
        if cur is not None and cur > self.current_limit + 0.05:
            _LOGGER.warning("charging current %.1f A above the limit %.1f A - setting it to the limit", cur, self.current_limit)
            try:
                await self.client.write(P.REG_MAX_CURRENT, round(self.current_limit * P.CURRENT_SCALE))
                self._last_write = time.monotonic()
                data["max_current"] = self.current_limit
            except V1Error as err:
                _LOGGER.warning("limit write failed: %s", err)
        timeout = data.get("timeout") or 0
        if not self.keepalive or timeout < P.MIN_TIMEOUT:
            return
        if time.monotonic() - self._last_write < timeout / 2 - self.update_interval.total_seconds():
            return
        try:
            await self.client.write(P.REG_MAX_CURRENT, round(min(data["max_current"], self.current_limit) * P.CURRENT_SCALE))
            self._last_write = time.monotonic()
        except V1Error as err:
            _LOGGER.warning("keepalive write failed: %s", err)

    async def async_write(self, address: int, value: int) -> None:
        if self.read_only:
            raise V1Error("integration is in read-only mode")
        if address == P.REG_MAX_CURRENT:
            value = min(value, round(self.current_limit * P.CURRENT_SCALE))
        try:
            await self.client.write(address, value)
            self._last_write = time.monotonic()
            if address == P.REG_CHARGING_COMMAND:
                self.commanded = value == P.CMD_START
        finally:
            await self.async_refresh()
