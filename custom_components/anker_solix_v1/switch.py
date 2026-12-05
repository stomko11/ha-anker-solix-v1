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
        # 21000 reads 0 until a start/stop command has been written (real charger, fw 1.0.6.6)
        cmd = (self.coordinator.data or {}).get("command")
        return None if cmd is None else cmd == P.CMD_START

    async def async_turn_on(self, **kwargs) -> None:
        await write(self.coordinator, P.REG_CHARGING_COMMAND, P.CMD_START)

    async def async_turn_off(self, **kwargs) -> None:
        await write(self.coordinator, P.REG_CHARGING_COMMAND, P.CMD_STOP)
