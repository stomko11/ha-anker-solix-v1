"""Phase setting: automatic (charger decides), fixed single-phase, fixed three-phase."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .controls import write
from .entity import V1Entity

TO_RAW = {v: k for k, v in P.PHASE_SETTING.items()}


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities([V1PhaseSelect(entry.runtime_data)])


class V1PhaseSelect(V1Entity, SelectEntity):
    _domain = "select"
    _attr_icon = "mdi:sine-wave"
    _attr_options = list(P.PHASE_SETTING.values())

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "phase_setting")

    @property
    def current_option(self) -> str | None:
        return (self.coordinator.data or {}).get("phase_setting")

    async def async_select_option(self, option: str) -> None:
        await write(self.coordinator, P.REG_PHASES, TO_RAW[option])
