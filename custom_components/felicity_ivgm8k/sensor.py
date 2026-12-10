"""Sensores del Felicity IVGM 8K."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import IvgmConfigEntry
from .const import DOMAIN, MANUFACTURER, MODEL
from .coordinator import IvgmCoordinator
from .registers import REGISTERS

_UNITS = {
    "W": UnitOfPower.WATT,
    "kWh": UnitOfEnergy.KILO_WATT_HOUR,
    "V": UnitOfElectricPotential.VOLT,
    "mV": UnitOfElectricPotential.MILLIVOLT,
    "A": UnitOfElectricCurrent.AMPERE,
    "Hz": UnitOfFrequency.HERTZ,
    "°C": UnitOfTemperature.CELSIUS,
    "%": PERCENTAGE,
}
_DEVICE_CLASSES = {
    "power": SensorDeviceClass.POWER,
    "energy": SensorDeviceClass.ENERGY,
    "voltage": SensorDeviceClass.VOLTAGE,
    "current": SensorDeviceClass.CURRENT,
    "frequency": SensorDeviceClass.FREQUENCY,
    "temperature": SensorDeviceClass.TEMPERATURE,
    "battery": SensorDeviceClass.BATTERY,
}
_STATE_CLASSES = {
    "measurement": SensorStateClass.MEASUREMENT,
    "total_increasing": SensorStateClass.TOTAL_INCREASING,
}


def _describe(reg: dict[str, Any]) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=reg["key"],
        name=reg["name"],
        native_unit_of_measurement=_UNITS.get(reg["unit"]),
        device_class=_DEVICE_CLASSES.get(reg["device_class"]),
        state_class=_STATE_CLASSES.get(reg["state_class"]),
        entity_registry_enabled_default=reg["core"],
        entity_category=None if reg["core"] else EntityCategory.DIAGNOSTIC,
    )


DESCRIPTIONS = [_describe(r) for r in REGISTERS] + [
    SensorEntityDescription(
        key="total_pv_power", name="Total PV Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER, state_class=SensorStateClass.MEASUREMENT),
    SensorEntityDescription(
        key="total_pv_day_energy", name="Total PV Day Gen Energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY, state_class=SensorStateClass.TOTAL_INCREASING),
]


async def async_setup_entry(hass: HomeAssistant, entry: IvgmConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [IvgmSensor(coordinator, entry, d) for d in DESCRIPTIONS]
    entities.append(IvgmPowerScaleSensor(coordinator, entry))
    async_add_entities(entities)


def _device(entry: IvgmConfigEntry) -> DeviceInfo:
    return DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=f"Felicity {MODEL}",
                      manufacturer=MANUFACTURER, model=MODEL)


class IvgmSensor(CoordinatorEntity[IvgmCoordinator], SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator: IvgmCoordinator, entry: IvgmConfigEntry,
                 description: SensorEntityDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = _device(entry)

    @property
    def native_value(self) -> Any:
        return (self.coordinator.data or {}).get(self.entity_description.key)


class IvgmPowerScaleSensor(CoordinatorEntity[IvgmCoordinator], SensorEntity):
    """Diagnostico: vatios por cuenta de los registros de potencia (1, 10 o desconocida)."""

    _attr_has_entity_name = True
    _attr_name = "Power scale (W per count)"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: IvgmCoordinator, entry: IvgmConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_power_scale"
        self._attr_device_info = _device(entry)

    @property
    def native_value(self) -> int | None:
        return self.coordinator.power_scale
