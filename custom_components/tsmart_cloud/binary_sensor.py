"""Running-state binary sensors."""
from __future__ import annotations

from homeassistant.components.binary_sensor import (BinarySensorDeviceClass, BinarySensorEntity,
                                                    BinarySensorEntityDescription)
from homeassistant.const import EntityCategory

from .entity import TsmartEntity

RUNNING = BinarySensorDeviceClass.RUNNING
BINARY = [
    BinarySensorEntityDescription(key="compressorStatus", name="Compressor", device_class=RUNNING),
    BinarySensorEntityDescription(key="fanStatus", name="Fan", device_class=RUNNING),
    BinarySensorEntityDescription(key="electricHeatStatus", name="Electric booster", device_class=RUNNING),
    BinarySensorEntityDescription(key="defrostStatus", name="Defrosting", device_class=RUNNING),
    BinarySensorEntityDescription(key="fourWayValveStatus", name="Four-way valve",
                                  entity_category=EntityCategory.DIAGNOSTIC),
    BinarySensorEntityDescription(key="antiFreezeProtection", name="Anti-freeze protection",
                                  entity_category=EntityCategory.DIAGNOSTIC),
    BinarySensorEntityDescription(key="disinfectSwitch", name="Disinfect cycle"),
    BinarySensorEntityDescription(key="holidayLeaveHome", name="Holiday mode"),
    BinarySensorEntityDescription(key="childLock", name="Child lock",
                                  entity_category=EntityCategory.DIAGNOSTIC),
    BinarySensorEntityDescription(key="errorCode", name="Fault",
                                  device_class=BinarySensorDeviceClass.PROBLEM),
]


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities(TsmartBinary(c, d) for d in BINARY)


class TsmartBinary(TsmartEntity, BinarySensorEntity):
    def __init__(self, coordinator, description) -> None:
        super().__init__(coordinator, f"bin_{description.key}")
        self._src = description.key
        self.entity_description = description

    @property
    def is_on(self):
        v = self._v(self._src)
        if v is None:
            return None
        return bool(v)
