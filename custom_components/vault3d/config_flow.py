"""Set up 3DVault: its address and an account to sign in with.

The password is only used to get a token for Home Assistant, and isn't stored. When 3DVault
runs as a Home Assistant add-on, it's discovered and only the account is asked for.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .api import VaultAuthError, VaultClient, VaultError
from .const import CONF_TOKEN, DOMAIN

ACCOUNT = vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str})


class VaultConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._url: str | None = None

    async def _sign_in(self, url: str, user_input: dict[str, Any], errors: dict[str, str]) -> dict | None:
        client = VaultClient(async_get_clientsession(self.hass), url)
        try:
            token = await client.login(user_input[CONF_USERNAME], user_input[CONF_PASSWORD], "Home Assistant")
            me = await client.me()
        except VaultAuthError:
            errors["base"] = "invalid_auth"
            return None
        except VaultError:
            errors["base"] = "cannot_connect"
            return None
        return {CONF_URL: url, CONF_TOKEN: token, CONF_USERNAME: me.get("username", user_input[CONF_USERNAME])}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            if not url.startswith(("http://", "https://")):
                url = "http://" + url
            await self.async_set_unique_id(url.lower())
            self._abort_if_unique_id_configured()
            data = await self._sign_in(url, user_input, errors)
            if data:
                return self.async_create_entry(title="3DVault", data=data)
        schema = vol.Schema({vol.Required(CONF_URL, default="http://"): str}).extend(ACCOUNT.schema)
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input), errors=errors)

    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        """The 3DVault add-on announced itself."""
        cfg = discovery_info.config
        self._url = f"http://{cfg['host']}:{cfg.get('port', 8000)}"
        await self.async_set_unique_id(self._url.lower())
        self._abort_if_unique_id_configured(updates={CONF_URL: self._url})
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._url:
            data = await self._sign_in(self._url, user_input, errors)
            if data:
                return self.async_create_entry(title="3DVault", data=data)
        return self.async_show_form(step_id="hassio_confirm", data_schema=ACCOUNT, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        self._url = entry_data[CONF_URL]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._url:
            data = await self._sign_in(self._url, user_input, errors)
            if data:
                return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)
        return self.async_show_form(step_id="reauth_confirm", data_schema=ACCOUNT, errors=errors)
