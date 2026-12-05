"""Polls the 3DVault server for its printers and spools."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import VaultAuthError, VaultClient, VaultError
from .const import DOMAIN, SCAN_INTERVAL_SECONDS

_LOGGER = logging.getLogger(__name__)


@dataclass
class VaultData:
    machines: dict[int, dict] = field(default_factory=dict)
    spools: list[dict] = field(default_factory=list)


class VaultCoordinator(DataUpdateCoordinator[VaultData]):
    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: VaultClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
        )
        self.client = client

    async def _async_update_data(self) -> VaultData:
        try:
            machines = await self.client.machines()
            spools = await self.client.spools()
        except VaultAuthError as e:
            raise ConfigEntryAuthFailed(str(e)) from e
        except VaultError as e:
            raise UpdateFailed(str(e)) from e
        return VaultData(machines={m["id"]: m for m in machines}, spools=spools)
