"""Setup form: asks for email, refresh token and app ID; finds everything else itself."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (SelectOptionDict, SelectSelector,
                                            SelectSelectorConfig, TextSelector,
                                            TextSelectorConfig, TextSelectorType)

from .api import TsmartApi, TsmartApiError, TsmartAuthError
from .const import (CONF_APP_ID, CONF_CLIENT_ID, CONF_IOT_HOST, CONF_REFRESH_TOKEN,
                    CONF_THING_NAME, CONF_USER_ID, DOMAIN)

SECRET = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class TsmartConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._api: TsmartApi | None = None
        self._rt = ""
        self._devices: list[dict] = []

    def _make_api(self, username: str, refresh_token: str, app_id: str) -> TsmartApi:
        self._rt = refresh_token

        def keep(rt: str) -> None:  # tSmart rotates the refresh token on each renewal
            self._rt = rt

        return TsmartApi(async_get_clientsession(self.hass), username, refresh_token, app_id,
                         on_refresh_token=keep)

    def _entry_data(self, thing: str) -> dict:
        a = self._api
        return {CONF_USERNAME: a.username, CONF_REFRESH_TOKEN: self._rt, CONF_APP_ID: a.app_id,
                CONF_USER_ID: a.user_id, CONF_CLIENT_ID: a.client_id,
                CONF_THING_NAME: thing, CONF_IOT_HOST: a.iot_host}

    # ------------------------------------------------------------ step 1
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._api = self._make_api(user_input[CONF_USERNAME].strip(),
                                       user_input[CONF_REFRESH_TOKEN].strip(),
                                       user_input[CONF_APP_ID].strip())
            try:
                await self._api.login()
            except TsmartAuthError:
                errors["base"] = "invalid_auth"
            except TsmartApiError:
                errors["base"] = "cannot_connect"
            else:
                self._devices = await self._api.get_things()
                if len(self._devices) == 1:
                    return await self._finish(self._devices[0]["id"], self._devices[0]["name"])
                if len(self._devices) > 1:
                    return await self.async_step_pick()
                return await self.async_step_manual()
        u = user_input or {}
        schema = vol.Schema({
            vol.Required(CONF_USERNAME, default=u.get(CONF_USERNAME, "")): str,
            vol.Required(CONF_REFRESH_TOKEN): SECRET,
            vol.Required(CONF_APP_ID, default=u.get(CONF_APP_ID, "")): str,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    # ------------------------------------------------------------ step 2a: several devices
    async def async_step_pick(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            dev = next(d for d in self._devices if d["id"] == user_input[CONF_THING_NAME])
            return await self._finish(dev["id"], dev["name"])
        options = [SelectOptionDict(value=d["id"], label=d["name"]) for d in self._devices]
        return self.async_show_form(step_id="pick", data_schema=vol.Schema({
            vol.Required(CONF_THING_NAME): SelectSelector(SelectSelectorConfig(options=options))}))

    # ------------------------------------------------------------ step 2b: not found
    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            return await self._finish(user_input[CONF_THING_NAME].strip(), None, errors)
        return self.async_show_form(step_id="manual", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_THING_NAME): str}))

    async def _finish(self, thing: str, name: str | None,
                      errors: dict | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(thing)
        self._abort_if_unique_id_configured()
        self._api.thing_name = thing
        try:
            await self._api.get_shadow()  # prove we can read this heater
        except TsmartApiError:
            return self.async_show_form(step_id="manual", errors={"base": "no_device"},
                                        data_schema=vol.Schema({
                                            vol.Required(CONF_THING_NAME, default=thing): str}))
        return self.async_create_entry(title=name or "Hot Water Heat Pump",
                                       data=self._entry_data(thing))

    # ------------------------------------------------------------ reauth
    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            d = entry.data
            self._api = self._make_api(d[CONF_USERNAME], user_input[CONF_REFRESH_TOKEN].strip(),
                                       d[CONF_APP_ID])
            self._api.thing_name = d[CONF_THING_NAME]
            try:
                await self._api.login()
                await self._api.get_shadow()
            except TsmartAuthError:
                errors["base"] = "invalid_auth"
            except TsmartApiError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    entry, data=self._entry_data(d[CONF_THING_NAME]))
        return self.async_show_form(step_id="reauth_confirm", errors=errors,
                                    data_schema=vol.Schema({vol.Required(CONF_REFRESH_TOKEN): SECRET}))
