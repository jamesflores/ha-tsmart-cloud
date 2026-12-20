"""Water heater entity (read-only): tank temperature, setpoint, mode."""
from __future__ import annotations

from homeassistant.components.water_heater import (STATE_ECO, WaterHeaterEntity,
                                                   WaterHeaterEntityFeature)
from homeassistant.const import STATE_OFF, UnitOfTemperature

from .const import WORK_MODES
from .entity import TsmartEntity

MODE_TO_NAME = {k: (STATE_ECO if v == "eco" else v) for k, v in WORK_MODES.items()}


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([TsmartWaterHeater(entry.runtime_data)])


class TsmartWaterHeater(TsmartEntity, WaterHeaterEntity):
    _attr_name = None
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = 1.0
    # Read-only: no controls are offered.
    _attr_supported_features = WaterHeaterEntityFeature(0)

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "water_heater")

    def _mode_name(self, n) -> str:
        return MODE_TO_NAME.get(n, f"mode_{n}")

    @property
    def current_temperature(self):
        return self._v("waterTankTemp")

    @property
    def target_temperature(self):
        return self._v("targetTemperature")

    @property
    def min_temp(self):
        return self._v("targetTempMin") or 30

    @property
    def max_temp(self):
        return self._v("targetTempMax") or 60

    @property
    def current_operation(self):
        if not self._v("powerSwitch"):
            return STATE_OFF
        return self._mode_name(self._v("workMode"))

    @property
    def operation_list(self):
        modes = [STATE_OFF, *MODE_TO_NAME.values()]
        cur = self._v("workMode")
        if cur is not None and cur not in MODE_TO_NAME:
            modes.append(self._mode_name(cur))
        return modes

    @property
    def extra_state_attributes(self):
        return {"work_mode_raw": self._v("workMode"), "error_codes": self._v("errorCode")}
