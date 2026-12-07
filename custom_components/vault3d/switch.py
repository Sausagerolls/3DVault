"""A switch for each printer with a power switch: turn it off once the current print ends."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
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
        add(VaultPowerOffAfter(coordinator, mid) for mid in new)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class VaultPowerOffAfter(VaultEntity, SwitchEntity):
    """On: 3DVault turns the printer's power switches off when the current print ends, even with
    prints waiting in the queue. It turns itself off once the printer is off."""

    _attr_translation_key = "power_off_after"
    _attr_icon = "mdi:power-sleep"

    def __init__(self, coordinator, machine_id: int) -> None:
        super().__init__(coordinator, machine_id, "power_off_after")

    @property
    def available(self) -> bool:
        # Only printers with a power switch attached in 3DVault.
        return super().available and any(w.get("role") == "power" for w in (self.machine or {}).get("switches") or [])

    @property
    def is_on(self) -> bool:
        return bool((self.machine or {}).get("power_off_after"))

    @property
    def extra_state_attributes(self) -> dict:
        # The card shows it only while printing, or while it's waiting to turn the printer off.
        return {"usable": self.is_on or self.status.get("state") in BUSY}

    async def _set(self, on: bool) -> None:
        try:
            await self.coordinator.client.power_off_after(self.machine_id, on)
        except VaultError as e:
            raise HomeAssistantError(str(e)) from e
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
