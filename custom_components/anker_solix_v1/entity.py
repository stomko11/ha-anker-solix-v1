"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import V1Coordinator


OBJECT_PREFIX = "anker_v1"


class V1Entity(CoordinatorEntity[V1Coordinator]):
    """Entity IDs are fixed English ids (sensor.anker_v1_power, ...), not derived from the
    translated name, so evcc's Home Assistant charger template can refer to them. A second
    charger gets ids ending in _2 from Home Assistant."""

    _attr_has_entity_name = True
    _domain: str = ""

    def __init__(self, coordinator: V1Coordinator, key: str) -> None:
        super().__init__(coordinator)
        if self._domain:
            self.entity_id = f"{self._domain}.{OBJECT_PREFIX}_{key}"
        ident = coordinator.identity
        uid = coordinator.config_entry.unique_id or coordinator.client.host
        self._attr_unique_id = f"{uid}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, uid)},
            manufacturer=MANUFACTURER,
            model="SOLIX V1 Smart EV Charger",
            model_id=ident.model or None,
            name="Anker SOLIX V1",
            serial_number=ident.serial or None,
            sw_version=ident.software or None,
            hw_version=ident.hardware or None,
            configuration_url="https://www.ankersolix.com/",
        )
