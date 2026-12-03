"""Max current and communication timeout."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfElectricCurrent, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .controls import write
from .entity import V1Entity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    async_add_entities([V1MaxCurrent(c), V1Timeout(c)])


class V1MaxCurrent(V1Entity, NumberEntity):
    _domain = "number"
    """Charging current limit. Below 6 A the charger pauses, so the slider starts at 6 A."""

    _attr_device_class = NumberDeviceClass.CURRENT
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_native_min_value = P.MIN_CHARGE_CURRENT
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "max_current")
        self._attr_native_max_value = coordinator.max_current

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get("max_current")

    async def async_set_native_value(self, value: float) -> None:
        await write(self.coordinator, P.REG_MAX_CURRENT, round(value * P.CURRENT_SCALE))


class V1Timeout(V1Entity, NumberEntity):
    _domain = "number"
    """Communication timeout (21003): how long the charger waits for its controller."""

    _attr_device_class = NumberDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_native_min_value = P.MIN_TIMEOUT
    _attr_native_max_value = 3600
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "comm_timeout")

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get("timeout")

    async def async_set_native_value(self, value: float) -> None:
        await write(self.coordinator, P.REG_TIMEOUT, int(value))
