"""tSmart hot water heat pump (TCL IoT cloud)."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TsmartApi, TsmartApiError, TsmartAuthError
from .const import (CONF_APP_ID, CONF_CLIENT_ID, CONF_IOT_HOST, CONF_REFRESH_TOKEN,
                    CONF_THING_NAME, CONF_USER_ID, DEFAULT_CLIENT_ID, DOMAIN, IOT_HOST,
                    SCAN_INTERVAL_SECONDS)

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.WATER_HEATER, Platform.SENSOR, Platform.BINARY_SENSOR]


class TsmartCoordinator(DataUpdateCoordinator[dict]):
    """Polls the device shadow and returns state.reported."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: TsmartApi) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN,
                         update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS))
        self.api = api
        self.entry = entry

    async def _async_update_data(self) -> dict:
        try:
            shadow = await self.api.get_shadow()
        except TsmartAuthError as e:
            raise ConfigEntryAuthFailed(str(e)) from e
        except TsmartApiError as e:
            raise UpdateFailed(str(e)) from e
        return shadow.get("state", {}).get("reported", {})

    async def async_set(self, **values) -> None:
        try:
            await self.api.set_desired(values)
        except TsmartAuthError as e:
            raise ConfigEntryAuthFailed(str(e)) from e
        except TsmartApiError as e:
            raise UpdateFailed(str(e)) from e
        # optimistic update, then confirm from the device a few seconds later
        self.async_set_updated_data({**(self.data or {}), **values})
        self.hass.loop.call_later(5, lambda: self.hass.async_create_task(self.async_request_refresh()))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    d = entry.data

    def save_refresh_token(new_rt: str) -> None:
        # tSmart issues a new refresh token on every renewal - keep the latest
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_REFRESH_TOKEN: new_rt})

    api = TsmartApi(async_get_clientsession(hass), d[CONF_USERNAME], d[CONF_REFRESH_TOKEN],
                    d[CONF_APP_ID], user_id=d.get(CONF_USER_ID, ""),
                    client_id=d.get(CONF_CLIENT_ID, DEFAULT_CLIENT_ID),
                    thing_name=d[CONF_THING_NAME], iot_host=d.get(CONF_IOT_HOST, IOT_HOST),
                    on_refresh_token=save_refresh_token)
    coordinator = TsmartCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
