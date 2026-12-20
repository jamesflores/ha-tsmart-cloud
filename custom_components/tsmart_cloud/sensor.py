"""Temperature and diagnostic sensors."""
from __future__ import annotations

from homeassistant.components.sensor import (SensorDeviceClass, SensorEntity,
                                             SensorEntityDescription, SensorStateClass)
from homeassistant.const import (SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory,
                                 UnitOfEnergy, UnitOfTemperature)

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
    SensorEntityDescription(key="waterTankCapacity", name="Hot water level (raw)",
                            icon="mdi:water-percent", state_class=SensorStateClass.MEASUREMENT,
                            entity_category=EntityCategory.DIAGNOSTIC),
    SensorEntityDescription(key="dayTimer", name="Heating schedule", icon="mdi:timer-outline"),
    SensorEntityDescription(key="electricityPriceStage", name="Electricity price stage",
                            icon="mdi:cash-clock", entity_category=EntityCategory.DIAGNOSTIC),
    SensorEntityDescription(key="workMode", name="Work mode (raw)",
                            entity_category=EntityCategory.DIAGNOSTIC),
    SensorEntityDescription(key="errorCode", name="Error codes",
                            entity_category=EntityCategory.DIAGNOSTIC),
]


HOT_WATER_PERCENT = SensorEntityDescription(
    key="hot_water_percent", name="Hot water remaining", native_unit_of_measurement="%",
    state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0)

ENERGY_TODAY = SensorEntityDescription(
    key="energy_today", name="Energy today", device_class=SensorDeviceClass.ENERGY,
    state_class=SensorStateClass.TOTAL_INCREASING,
    native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR, suggested_display_precision=2)
ENERGY_YESTERDAY = SensorEntityDescription(
    key="energy_yesterday", name="Energy yesterday", device_class=SensorDeviceClass.ENERGY,
    native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR, suggested_display_precision=2)


def decode_day_timer(v):
    """'1,10,00,1,15,00' -> ('10:00–15:00', details). Format: on,HH,MM,on,HH,MM."""
    parts = str(v or "").split(",")
    if len(parts) != 6:
        return None, {}
    a, h1, m1, b, h2, m2 = parts
    start, end = f"{int(h1):02d}:{int(m1):02d}", f"{int(h2):02d}:{int(m2):02d}"
    details = {"start": start, "start_enabled": a != "0", "end": end, "end_enabled": b != "0",
               "raw": v}
    if a == "0" and b == "0":
        return "Off", details
    if a != "0" and b != "0":
        return f"{start}–{end}", details
    return (f"from {start}" if a != "0" else f"until {end}"), details


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    entities = [TsmartSensor(c, d) for d in SENSORS]
    entities.append(TsmartHotWaterPercent(c, HOT_WATER_PERCENT))
    entities += [TsmartEnergySensor(c.energy, ENERGY_TODAY, "today"),
                 TsmartEnergySensor(c.energy, ENERGY_YESTERDAY, "yesterday")]
    async_add_entities(entities)


class TsmartSensor(TsmartEntity, SensorEntity):
    def __init__(self, coordinator, description: SensorEntityDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        v = self._v()
        if self._key == "errorCode":
            return ", ".join(str(x) for x in v) if v else "none"
        if self._key == "dayTimer":
            return decode_day_timer(v)[0]
        return v

    @property
    def extra_state_attributes(self):
        if self._key == "dayTimer":
            return decode_day_timer(self._v())[1]
        if self._key == "waterTankCapacity":
            v = self._v()
            return {"scale": "0-5 (as the app's gauge)",
                    "percent": round(v * 20) if isinstance(v, (int, float)) else None}
        return None


class TsmartHotWaterPercent(TsmartEntity, SensorEntity):
    """The app's 0-5 hot water gauge as 0-100 %, with a battery-style icon."""

    def __init__(self, coordinator, description: SensorEntityDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        v = self._v("waterTankCapacity")
        if not isinstance(v, (int, float)):
            return None
        return max(0, min(100, round(v * 20)))

    @property
    def icon(self):
        pct = self.native_value
        if pct is None:
            return "mdi:battery-unknown"
        if pct <= 5:
            return "mdi:battery-outline"
        if pct >= 95:
            return "mdi:battery"
        return f"mdi:battery-{max(10, min(90, int(round(pct / 10.0)) * 10))}"

    @property
    def extra_state_attributes(self):
        return {"level": self._v("waterTankCapacity"), "scale": "app gauge 0-5, 5 = full"}


class TsmartEnergySensor(TsmartEntity, SensorEntity):
    """The heater's own kWh figure from TSmart (not a plug measurement)."""

    def __init__(self, coordinator, description: SensorEntityDescription, field: str) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._field = field

    @property
    def native_value(self):
        v = (self.coordinator.data or {}).get(self._field)
        return float(v) if isinstance(v, (int, float)) else None

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data or {}
        if self._field == "today":
            return {"date": d.get("today_date"), "hourly_kwh": d.get("hourly"),
                    "source": "TSmart cloud (heater's own figure)"}
        return {"source": "TSmart cloud (heater's own figure)"}
