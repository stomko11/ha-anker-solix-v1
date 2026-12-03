"""Anker SOLIX V1 Smart EV Charger - local Modbus TCP integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .client import V1Client, V1Error
from .const import CONF_READ_ONLY, CONF_REGISTER_FC, CONF_UNIT_ID
from .coordinator import V1Coordinator

PLATFORMS_RO = [Platform.SENSOR, Platform.BINARY_SENSOR]
PLATFORMS_RW = [*PLATFORMS_RO, Platform.SWITCH, Platform.NUMBER, Platform.SELECT, Platform.BUTTON]

type V1ConfigEntry = ConfigEntry[V1Coordinator]


def _platforms(entry: ConfigEntry) -> list[Platform]:
    return PLATFORMS_RO if entry.options.get(CONF_READ_ONLY, False) else PLATFORMS_RW


async def async_setup_entry(hass: HomeAssistant, entry: V1ConfigEntry) -> bool:
    client = V1Client(entry.data[CONF_HOST], entry.data[CONF_PORT], entry.data.get(CONF_UNIT_ID, 1),
                      register_fc=entry.data.get(CONF_REGISTER_FC))
    try:
        identity = await client.identity()
    except V1Error as err:
        client.close()
        raise ConfigEntryNotReady(str(err)) from err
    coordinator = V1Coordinator(hass, entry, client, identity)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: V1ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, _platforms(entry))
    if ok:
        entry.runtime_data.client.close()
    return ok
