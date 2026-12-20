"""Water heater entity: power, setpoint, mode."""
from __future__ import annotations

from homeassistant.components.water_heater import (STATE_ECO, WaterHeaterEntity,
                                                   WaterHeaterEntityFeature)
from homeassistant.const import ATTR_TEMPERATURE, STATE_OFF, UnitOfTemperature

from .const import WORK_MODES
from .entity import TsmartEntity

MODE_TO_NAME = {k: (STATE_ECO if v == "eco" else v) for k, v in WORK_MODES.items()}
NAME_TO_MODE = {v: k for k, v in MODE_TO_NAME.items()}


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([TsmartWaterHeater(entry.runtime_data)])


class TsmartWaterHeater(TsmartEntity, WaterHeaterEntity):
    _attr_name = None
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = 1.0
    _attr_supported_features = (WaterHeaterEntityFeature.TARGET_TEMPERATURE
                                | WaterHeaterEntityFeature.OPERATION_MODE
                                | WaterHeaterEntityFeature.ON_OFF)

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

    async def async_set_temperature(self, **kwargs) -> None:
        if (t := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self.coordinator.async_set(targetTemperature=int(round(t)))

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set(powerSwitch=1)

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set(powerSwitch=0)

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        if operation_mode == STATE_OFF:
            await self.coordinator.async_set(powerSwitch=0)
            return
        if operation_mode in NAME_TO_MODE:
            mode = NAME_TO_MODE[operation_mode]
        elif operation_mode.startswith("mode_"):
            mode = int(operation_mode[5:])
        else:
            return
        await self.coordinator.async_set(powerSwitch=1, workMode=mode)
