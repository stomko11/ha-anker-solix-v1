"""Current limit, charging current and communication timeout."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode, RestoreNumber
from homeassistant.const import EntityCategory, UnitOfElectricCurrent, UnitOfTime
import logging

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .controls import write
from .entity import V1Entity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    async_add_entities([V1CurrentLimit(c), V1MaxCurrent(c), V1Timeout(c)])


class V1CurrentLimit(V1Entity, RestoreNumber):
    """User cap for the charging current (e.g. what the wiring allows). Kept by Home Assistant,
    not by the charger: the charging current can never be set above it, and if anyone else
    writes a higher value to 21001 the coordinator pulls it back down."""

    _domain = "number"
    _attr_device_class = NumberDeviceClass.CURRENT
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_native_min_value = P.MIN_CHARGE_CURRENT
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "current_limit")
        self._attr_native_max_value = coordinator.max_current

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_number_data()
        if last is not None and last.native_value is not None:
            self.coordinator.current_limit = min(float(last.native_value), float(self.coordinator.max_current))
        try:
            await self._enforce()
        except HomeAssistantError as err:
            _LOGGER.warning("could not apply the current limit at startup: %s", err)

    @property
    def native_value(self):
        return self.coordinator.current_limit

    async def async_set_native_value(self, value: float) -> None:
        self.coordinator.current_limit = min(float(value), float(self.coordinator.max_current))
        await self._enforce()
        # the charging current slider takes its max from the limit
        self.coordinator.async_update_listeners()

    async def _enforce(self) -> None:
        data = self.coordinator.data or {}
        cur = data.get("max_current")
        if cur is not None and cur > self.coordinator.current_limit + 0.05 and not self.coordinator.read_only:
            await write(self.coordinator, P.REG_MAX_CURRENT, round(self.coordinator.current_limit * P.CURRENT_SCALE))


class V1MaxCurrent(V1Entity, NumberEntity):
    """Charging current (21001) in 0.1 A steps, capped by the current limit.
    Below 6 A the charger pauses, so the slider starts at 6 A."""

    _domain = "number"
    _attr_device_class = NumberDeviceClass.CURRENT
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_native_min_value = P.MIN_CHARGE_CURRENT
    _attr_native_step = 0.1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "max_current")

    @property
    def native_max_value(self) -> float:
        return self.coordinator.current_limit

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get("max_current")

    async def async_set_native_value(self, value: float) -> None:
        value = min(float(value), self.coordinator.current_limit)
        await write(self.coordinator, P.REG_MAX_CURRENT, round(value * P.CURRENT_SCALE))


class V1Timeout(V1Entity, NumberEntity):
    """Communication timeout (21003): how long the charger waits for its controller."""

    _domain = "number"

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
