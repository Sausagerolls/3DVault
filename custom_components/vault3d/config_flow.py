"""Set up 3DVault: its address and an account to sign in with.

The password is only used to get a token for Home Assistant, and isn't stored. A 3DVault
server announces itself on the network (zeroconf), and the 3DVault add-on also through the
Supervisor, so usually only the account is asked for.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.hassio import HassioServiceInfo
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .api import VaultAuthError, VaultClient, VaultError
from .const import CONF_TOKEN, DOMAIN

ACCOUNT = vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str})


def _normalise(url: str) -> str:
    url = url.strip().rstrip("/")
    return url if url.startswith(("http://", "https://")) else "http://" + url


class VaultConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._url: str | None = None
        self._name = "3DVault"

    async def _server_id(self, url: str) -> str | None:
        """The server's id, or its address for servers too old to have one. None if unreachable."""
        try:
            status = await VaultClient(async_get_clientsession(self.hass), url).status()
        except VaultError:
            return None
        return status.get("server_id") or url.lower()

    def _known_url(self, url: str) -> bool:
        return any(e.data.get(CONF_URL, "").lower() == url.lower() for e in self._async_current_entries(include_ignore=False))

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
            url = _normalise(user_input[CONF_URL])
            sid = await self._server_id(url)
            if sid is None:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(sid)
                self._abort_if_unique_id_configured(updates={CONF_URL: url})
                if self._known_url(url):
                    return self.async_abort(reason="already_configured")
                data = await self._sign_in(url, user_input, errors)
                if data:
                    return self.async_create_entry(title="3DVault", data=data)
        schema = vol.Schema({vol.Required(CONF_URL, default="http://"): str}).extend(ACCOUNT.schema)
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input), errors=errors)

    async def _discovered(self, url: str, sid: str | None, name: str) -> ConfigFlowResult:
        if self._known_url(url):
            return self.async_abort(reason="already_configured")
        sid = sid or await self._server_id(url)
        if not sid:
            return self.async_abort(reason="cannot_connect")
        await self.async_set_unique_id(sid)
        # A known server that moved address is updated rather than offered again.
        self._abort_if_unique_id_configured(updates={CONF_URL: url})
        self._url, self._name = url, name
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_discovery_confirm()

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        """A 3DVault server announced itself on the network."""
        props = discovery_info.properties or {}
        host = discovery_info.host
        if ":" in host:  # IPv6
            host = f"[{host}]"
        name = discovery_info.name.split("._3dvault")[0] or "3DVault"
        return await self._discovered(f"http://{host}:{discovery_info.port}", props.get("id"), name)

    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        """The 3DVault add-on announced itself."""
        cfg = discovery_info.config
        return await self._discovered(f"http://{cfg['host']}:{cfg.get('port', 8000)}", cfg.get("id"), "3DVault add-on")

    async def async_step_discovery_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None and self._url:
            data = await self._sign_in(self._url, user_input, errors)
            if data:
                return self.async_create_entry(title=self._name, data=data)
        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=ACCOUNT,
            errors=errors,
            description_placeholders={"name": self._name, "url": self._url or ""},
        )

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
