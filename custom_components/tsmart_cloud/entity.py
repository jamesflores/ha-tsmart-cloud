"""Base entity."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class TsmartEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, key: str) -> None:
        super().__init__(coordinator)
        thing = coordinator.api.thing_name
        self._key = key
        self._attr_unique_id = f"{thing}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, thing)}, name="Hot Water Heat Pump",
            manufacturer="PowerBay", model="Heat pump water heater (TSmart)")

    def _v(self, key: str | None = None):
        return (self.coordinator.data or {}).get(key or self._key)
