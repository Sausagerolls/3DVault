"""Buttons for each printer: pause, resume, stop, and bed cleared."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import VaultConfigEntry
from .api import VaultClient, VaultError
from .entity import VaultEntity


@dataclass(frozen=True, kw_only=True)
class VaultButtonDescription(ButtonEntityDescription):
    press: Callable[[VaultClient, int], Awaitable[None]]
    usable: Callable[[dict], bool]


def _state(m: dict) -> str:
    return (m.get("status") or {}).get("state", "offline")


BUTTONS: tuple[VaultButtonDescription, ...] = (
    VaultButtonDescription(key="pause", translation_key="pause", icon="mdi:pause", press=lambda c, i: c.command(i, "pause"), usable=lambda m: _state(m) == "printing"),
    VaultButtonDescription(key="resume", translation_key="resume", icon="mdi:play", press=lambda c, i: c.command(i, "resume"), usable=lambda m: _state(m) == "paused"),
    VaultButtonDescription(
        key="stop", translation_key="stop", icon="mdi:stop", press=lambda c, i: c.command(i, "cancel"), usable=lambda m: _state(m) in ("preparing", "printing", "paused")
    ),
    VaultButtonDescription(
        key="bed_cleared", translation_key="bed_cleared", icon="mdi:check-circle-outline", press=lambda c, i: c.bed_cleared(i), usable=lambda m: bool(m.get("needs_clear"))
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: VaultConfigEntry, add: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known: set[int] = set()

    def discover() -> None:
        new = [mid for mid in coordinator.data.machines if mid not in known]
        known.update(new)
        add(VaultButton(coordinator, mid, d) for mid in new for d in BUTTONS)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class VaultButton(VaultEntity, ButtonEntity):
    entity_description: VaultButtonDescription

    def __init__(self, coordinator, machine_id: int, description: VaultButtonDescription) -> None:
        super().__init__(coordinator, machine_id, description.key)
        self.entity_description = description

    @property
    def extra_state_attributes(self) -> dict:
        # The card hides buttons that don't apply now, such as Resume while printing.
        return {"usable": bool(self.machine and self.entity_description.usable(self.machine))}

    async def async_press(self) -> None:
        try:
            await self.entity_description.press(self.coordinator.client, self.machine_id)
        except VaultError as e:
            raise HomeAssistantError(str(e)) from e
        await self.coordinator.async_request_refresh()
