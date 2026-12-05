"""Sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import protocol as P
from .entity import V1Entity


@dataclass(frozen=True, kw_only=True)
class V1SensorDescription(SensorEntityDescription):
    value: Callable[[dict], Any]
    ro_only: bool = False  # shown only in read-only mode (otherwise the control entity shows it)


def _f(key: str, scale: float = 1) -> Callable[[dict], Any]:
    return lambda d: None if d.get(key) is None else round(d[key] * scale, 3)


V = UnitOfElectricPotential.VOLT
A = UnitOfElectricCurrent.AMPERE
W = UnitOfPower.WATT
DIAG = EntityCategory.DIAGNOSTIC

SENSORS: tuple[V1SensorDescription, ...] = (
    V1SensorDescription(key="status", device_class=SensorDeviceClass.ENUM,
                        options=list(P.CHARGING_STATUS.values()), value=lambda d: d.get("status")),
    # A/B/C/D/E/F as evcc expects (status sensor of its Home Assistant charger)
    V1SensorDescription(key="charge_state", device_class=SensorDeviceClass.ENUM, options=["A", "B", "C", "D", "E", "F"],
                        value=lambda d: P.iec_state(d.get("cp_raw"))),
    V1SensorDescription(key="cp_state", device_class=SensorDeviceClass.ENUM, entity_category=DIAG,
                        options=sorted(set(P.CP_STATES.values())), value=lambda d: d.get("cp_state")),
    V1SensorDescription(key="power", device_class=SensorDeviceClass.POWER, native_unit_of_measurement=W,
                        state_class=SensorStateClass.MEASUREMENT, value=_f("power")),
    *(V1SensorDescription(key=f"current_l{i}", device_class=SensorDeviceClass.CURRENT, native_unit_of_measurement=A,
                          state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=1,
                          value=_f(f"current_l{i}")) for i in (1, 2, 3)),
    *(V1SensorDescription(key=f"voltage_l{i}", device_class=SensorDeviceClass.VOLTAGE, native_unit_of_measurement=V,
                          state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0,
                          value=_f(f"voltage_l{i}")) for i in (1, 2, 3)),
    *(V1SensorDescription(key=f"voltage_{k}", device_class=SensorDeviceClass.VOLTAGE, native_unit_of_measurement=V,
                          state_class=SensorStateClass.MEASUREMENT, entity_registry_enabled_default=False,
                          value=_f(f"voltage_{k}")) for k in ("l1_l2", "l2_l3", "l3_l1")),
    *(V1SensorDescription(key=f"power_l{i}", device_class=SensorDeviceClass.POWER, native_unit_of_measurement=W,
                          state_class=SensorStateClass.MEASUREMENT, entity_registry_enabled_default=False,
                          value=_f(f"power_l{i}")) for i in (1, 2, 3)),
    V1SensorDescription(key="session_energy", device_class=SensorDeviceClass.ENERGY,
                        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR, state_class=SensorStateClass.TOTAL_INCREASING,
                        suggested_display_precision=2, value=_f("session_energy", 0.001)),
    V1SensorDescription(key="session_duration", device_class=SensorDeviceClass.DURATION,
                        native_unit_of_measurement=UnitOfTime.SECONDS, suggested_unit_of_measurement=UnitOfTime.MINUTES,
                        value=_f("session_duration")),
    V1SensorDescription(key="active_phases", state_class=SensorStateClass.MEASUREMENT, value=lambda d: d.get("phase_mode")),
    V1SensorDescription(key="relay1_temp", device_class=SensorDeviceClass.TEMPERATURE, entity_category=DIAG,
                        native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT,
                        value=_f("relay1_temp")),
    V1SensorDescription(key="relay2_temp", device_class=SensorDeviceClass.TEMPERATURE, entity_category=DIAG,
                        native_unit_of_measurement=UnitOfTemperature.CELSIUS, state_class=SensorStateClass.MEASUREMENT,
                        value=_f("relay2_temp")),
    V1SensorDescription(key="charging_mode", device_class=SensorDeviceClass.ENUM, entity_category=DIAG,
                        options=list(P.CHARGING_MODE.values()), value=lambda d: d.get("charging_mode")),
    V1SensorDescription(key="ocpp", device_class=SensorDeviceClass.ENUM, entity_category=DIAG,
                        options=list(P.OCPP_STATUS.values()), value=lambda d: d.get("ocpp")),
    V1SensorDescription(key="mqtt", device_class=SensorDeviceClass.ENUM, entity_category=DIAG,
                        options=list(P.MQTT_STATUS.values()), value=lambda d: d.get("mqtt")),
    V1SensorDescription(key="alarms", entity_category=DIAG, state_class=SensorStateClass.MEASUREMENT,
                        value=lambda d: len(d.get("alarms") or [])),
    V1SensorDescription(key="led_brightness", native_unit_of_measurement=PERCENTAGE, entity_category=DIAG,
                        entity_registry_enabled_default=False, value=_f("led_brightness")),
    V1SensorDescription(key="comm_timeout", device_class=SensorDeviceClass.DURATION, entity_category=DIAG,
                        native_unit_of_measurement=UnitOfTime.SECONDS, value=_f("timeout"), ro_only=True),
    V1SensorDescription(key="max_current_setting", device_class=SensorDeviceClass.CURRENT, native_unit_of_measurement=A,
                        value=_f("max_current"), ro_only=True),
    V1SensorDescription(key="phase_setting", device_class=SensorDeviceClass.ENUM,
                        options=list(P.PHASE_SETTING.values()), value=lambda d: d.get("phase_setting"), ro_only=True),
)


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    c = entry.runtime_data
    async_add_entities([*(V1Sensor(c, d) for d in SENSORS if c.read_only or not d.ro_only), V1TotalEnergy(c)])


class V1Sensor(V1Entity, SensorEntity):
    _domain = "sensor"
    entity_description: V1SensorDescription

    def __init__(self, coordinator, description: V1SensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        return self.entity_description.value(self.coordinator.data or {})

    @property
    def extra_state_attributes(self):
        if self.entity_description.key == "alarms":
            return {"active_bits": (self.coordinator.data or {}).get("alarms") or []}
        if self.entity_description.key == "cp_state":
            return {"raw": (self.coordinator.data or {}).get("cp_raw")}
        return None


class V1TotalEnergy(V1Entity, RestoreSensor):
    """Lifetime charged energy built from the session counter (see protocol.EnergyAccumulator).

    total_increasing kWh, so it works in the Energy dashboard and with Utility Meter helpers
    for daily / monthly values. Survives restarts (last session value kept as attribute).
    """

    _domain = "sensor"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "total_energy")
        self._acc = P.EnergyAccumulator()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_sensor_data()
        state = await self.async_get_last_state()
        if last is not None and last.native_value is not None:
            try:
                total = float(last.native_value) * 1000
            except (TypeError, ValueError):
                total = 0.0
            attrs = state.attributes if state is not None else {}
            session = attrs.get("last_session_wh")
            duration = attrs.get("last_session_duration_s")
            self._acc = P.EnergyAccumulator(total, None if session is None else float(session),
                                            None if duration is None else float(duration))
        self._handle_coordinator_update()

    @callback
    def _handle_coordinator_update(self) -> None:
        d = self.coordinator.data or {}
        self._acc.update(d.get("session_energy"), d.get("session_duration"))
        super()._handle_coordinator_update()

    @property
    def native_value(self) -> float:
        return round(self._acc.total_wh / 1000, 3)

    @property
    def extra_state_attributes(self) -> dict:
        return {"last_session_wh": self._acc.last_session_wh, "last_session_duration_s": self._acc.last_duration_s}
