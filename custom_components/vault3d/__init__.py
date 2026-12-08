"""The 3DVault integration: printers from a 3DVault server, with a dashboard card."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import VaultClient
from .const import CARD_URL, CONF_TOKEN, DOMAIN
from .coordinator import VaultCoordinator

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SELECT, Platform.SWITCH, Platform.LIGHT, Platform.CAMERA]

type VaultConfigEntry = ConfigEntry[VaultCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def _register_card(hass: HomeAssistant) -> None:
    """Serve the dashboard card and load it on every dashboard, once per start."""
    if hass.data.get(f"{DOMAIN}_card"):
        return
    hass.data[f"{DOMAIN}_card"] = True
    path = Path(__file__).parent / "frontend" / "vault3d-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(path), True)])
    # The file's change time in the URL, so browsers fetch the card again after an update.
    version = (await hass.async_add_executor_job(path.stat)).st_mtime_ns
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    # The card is registered when the integration loads, before any server is reached, so it is
    # on every dashboard even while 3DVault is slow or unreachable at start-up.
    await _register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VaultConfigEntry) -> bool:
    client = VaultClient(async_get_clientsession(hass), entry.data[CONF_URL], entry.data[CONF_TOKEN])
    coordinator = VaultCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VaultConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
