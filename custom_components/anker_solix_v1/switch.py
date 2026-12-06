"""Start / stop charging."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .controls import write
from .entity import V1Entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([V1ChargeSwitch(entry.runtime_data)])


class V1ChargeSwitch(V1Entity, SwitchEntity):
    _domain = "switch"
    _attr_icon = "mdi:ev-station"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "charging_enabled")

    @property
    def is_on(self) -> bool | None:
        # see V1Coordinator._enabled: 21000 alone does not tell (reads 0 while charging)
        return (self.coordinator.data or {}).get("enabled")

    async def async_turn_on(self, **kwargs) -> None:
        await write(self.coordinator, P.REG_CHARGING_COMMAND, P.CMD_START)

    async def async_turn_off(self, **kwargs) -> None:
        await write(self.coordinator, P.REG_CHARGING_COMMAND, P.CMD_STOP)
