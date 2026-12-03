"""Binary sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .entity import V1Entity


@dataclass(frozen=True, kw_only=True)
class V1BinaryDescription(BinarySensorEntityDescription):
    value: Callable[[dict], bool | None]


BINARY: tuple[V1BinaryDescription, ...] = (
    V1BinaryDescription(key="vehicle_connected", device_class=BinarySensorDeviceClass.PLUG,
                        value=lambda d: None if d.get("cp_raw") is None else P.iec_state(d["cp_raw"]) not in ("A", "F", None)),
    V1BinaryDescription(key="charging", device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
                        value=lambda d: d.get("status") == "charging"),
    V1BinaryDescription(key="pwm_enabled", entity_category=EntityCategory.DIAGNOSTIC,
                        value=lambda d: d.get("pwm_enabled")),
    V1BinaryDescription(key="boost_active", value=lambda d: d.get("boost")),
    V1BinaryDescription(key="load_balancing", entity_category=EntityCategory.DIAGNOSTIC,
                        value=lambda d: d.get("load_balancing")),
    V1BinaryDescription(key="solar_balancing", entity_category=EntityCategory.DIAGNOSTIC,
                        value=lambda d: d.get("solar_balancing")),
    V1BinaryDescription(key="problem", device_class=BinarySensorDeviceClass.PROBLEM,
                        value=lambda d: bool(d.get("alarms")) or d.get("status") == "error"),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(V1Binary(entry.runtime_data, d) for d in BINARY)


class V1Binary(V1Entity, BinarySensorEntity):
    _domain = "binary_sensor"
    entity_description: V1BinaryDescription

    def __init__(self, coordinator, description: V1BinaryDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self):
        return self.entity_description.value(self.coordinator.data or {})
