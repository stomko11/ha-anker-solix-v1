"""Polling coordinator for one Anker SOLIX V1."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import protocol as P
from .client import V1Client, V1Error
from .const import CONF_READ_ONLY, CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, DOMAIN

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
        self.raw_last: dict | None = None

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
        return data

    async def async_write(self, address: int, value: int) -> None:
        if self.read_only:
            raise V1Error("integration is in read-only mode")
        try:
            await self.client.write(address, value)
        finally:
            await self.async_refresh()
