"""Boost: full power for the current charging session."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .controls import write
from .entity import V1Entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([V1BoostButton(entry.runtime_data)])


class V1BoostButton(V1Entity, ButtonEntity):
    _domain = "button"
    _attr_icon = "mdi:rocket-launch"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "boost")

    async def async_press(self) -> None:
        await write(self.coordinator, P.REG_BOOST, 1)
