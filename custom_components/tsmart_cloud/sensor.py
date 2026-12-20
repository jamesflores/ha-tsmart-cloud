"""Temperature and diagnostic sensors."""
from __future__ import annotations

from homeassistant.components.sensor import (SensorDeviceClass, SensorEntity,
                                             SensorEntityDescription, SensorStateClass)
from homeassistant.const import (SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory,
                                 UnitOfTemperature)

from .entity import TsmartEntity


def _temp(key: str, name: str, enabled: bool = True) -> SensorEntityDescription:
    return SensorEntityDescription(
        key=key, name=name, device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_registry_enabled_default=enabled)


SENSORS = [
    _temp("waterTankTemp", "Tank temperature"),
    _temp("upperWaterTankTemp", "Tank top temperature"),
    _temp("lowerWaterTankTemp", "Tank bottom temperature"),
    _temp("ambientTemperature", "Air temperature"),
    _temp("finTemperature", "Evaporator fin temperature"),
    _temp("exhaustTemperature", "Compressor exhaust temperature"),
    _temp("returnAirTemperature", "Return air temperature"),
    _temp("targetTemperature", "Set temperature"),
    _temp("disinfectTemperature", "Disinfect temperature", enabled=False),
    SensorEntityDescription(key="rssi", name="Wi-Fi signal",
                            device_class=SensorDeviceClass.SIGNAL_STRENGTH,
                            native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
                            state_class=SensorStateClass.MEASUREMENT,
                            entity_category=EntityCategory.DIAGNOSTIC),
    SensorEntityDescription(key="expansionValveOpen", name="Expansion valve steps",
                            state_class=SensorStateClass.MEASUREMENT,
                            entity_category=EntityCategory.DIAGNOSTIC),
    SensorEntityDescription(key="workMode", name="Work mode (raw)",
                            entity_category=EntityCategory.DIAGNOSTIC),
    SensorEntityDescription(key="errorCode", name="Error codes",
                            entity_category=EntityCategory.DIAGNOSTIC),
]


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities(TsmartSensor(c, d) for d in SENSORS)


class TsmartSensor(TsmartEntity, SensorEntity):
    def __init__(self, coordinator, description: SensorEntityDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        v = self._v()
        if self._key == "errorCode":
            return ", ".join(str(x) for x in v) if v else "none"
        return v
