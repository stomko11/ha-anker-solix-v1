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
    c = entry.runtime_data
    async_add_entities([V1PhaseSelect(c), V1Phase1p3pSelect(c)])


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


class V1Phase1p3pSelect(V1Entity, SelectEntity):
    """Phases for evcc: options "1" and "3" only.

    evcc's Home Assistant charger reads this select as a number, so "auto" (21005 = 0, the
    charger's own strategy) would make it fail; it reads as "3" here. Choosing an option
    writes fixed single- or three-phase.
    """

    _domain = "select"
    _attr_icon = "mdi:sine-wave"
    _attr_options = ["1", "3"]

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "phases_1p3p")

    @property
    def current_option(self) -> str | None:
        raw = (self.coordinator.data or {}).get("phase_setting_raw")
        return None if raw is None else ("1" if raw == P.PHASE_SINGLE else "3")

    async def async_select_option(self, option: str) -> None:
        await write(self.coordinator, P.REG_PHASES, P.PHASE_SINGLE if option == "1" else P.PHASE_THREE)
