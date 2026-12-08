"""The printer's own light (a Bambu Lab printer's chamber light), for printers that report one."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import VaultConfigEntry
from .api import VaultError
from .entity import VaultEntity

BUSY = ("preparing", "printing", "paused")


async def async_setup_entry(hass: HomeAssistant, entry: VaultConfigEntry, add: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known: set[int] = set()

    def discover() -> None:
        new = [mid for mid in coordinator.data.machines if mid not in known]
        known.update(new)
        add(VaultLight(coordinator, mid) for mid in new)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class VaultLight(VaultEntity, LightEntity):
    _attr_translation_key = "light"
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    def __init__(self, coordinator, machine_id: int) -> None:
        super().__init__(coordinator, machine_id, "light")

    @property
    def available(self) -> bool:
        # The server reports light as null for printers without one it can switch.
        return super().available and self.status.get("light") is not None

    @property
    def is_on(self) -> bool | None:
        light = self.status.get("light")
        return None if light is None else bool(light)

    @property
    def extra_state_attributes(self) -> dict:
        # The card shows it next to Pause and Stop, while a print is under way.
        return {"usable": self.status.get("state") in BUSY}

    async def _set(self, on: bool) -> None:
        try:
            await self.coordinator.client.set_light(self.machine_id, on)
        except VaultError as e:
            raise HomeAssistantError(str(e)) from e
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
