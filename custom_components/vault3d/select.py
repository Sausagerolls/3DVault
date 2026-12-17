"""The spool loaded on each printer, chosen from 3DVault's spool library, and the print speed."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import VaultConfigEntry
from .api import VaultError
from .entity import VaultEntity

NONE = "None"


def _label(s: dict) -> str:
    title = s.get("nickname") or " ".join(x for x in (s.get("brand"), s.get("name")) if x) or s.get("material") or "Spool"
    return f"{title} · {s.get('material')} · {round(s.get('left_g') or 0)} g (#{s['id']})"


async def async_setup_entry(hass: HomeAssistant, entry: VaultConfigEntry, add: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known: set[int] = set()

    def discover() -> None:
        new = [mid for mid in coordinator.data.machines if mid not in known]
        known.update(new)
        add(VaultSpoolSelect(coordinator, mid) for mid in new)
        add(VaultSpeedSelect(coordinator, mid) for mid in new)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class VaultSpoolSelect(VaultEntity, SelectEntity):
    _attr_translation_key = "spool"
    _attr_icon = "mdi:printer-3d-nozzle"

    def __init__(self, coordinator, machine_id: int) -> None:
        super().__init__(coordinator, machine_id, "spool_select")

    def _spools(self) -> dict[str, int | None]:
        out: dict[str, int | None] = {NONE: None}
        for s in self.coordinator.data.spools:
            out[_label(s)] = s["id"]
        return out

    @property
    def options(self) -> list[str]:
        opts = list(self._spools())
        current = self.current_option
        if current and current not in opts:
            opts.append(current)
        return opts

    @property
    def current_option(self) -> str | None:
        spool = (self.machine or {}).get("spool")
        if not spool:
            return NONE
        for label, sid in self._spools().items():
            if sid == spool["id"]:
                return label
        return _label(spool)

    async def async_select_option(self, option: str) -> None:
        spools = self._spools()
        if option not in spools:
            raise HomeAssistantError("That spool isn't in the spool library any more")
        try:
            await self.coordinator.client.load_spool(self.machine_id, spools[option])
        except VaultError as e:
            raise HomeAssistantError(str(e)) from e
        await self.coordinator.async_request_refresh()


SPEEDS = {1: "Silent", 2: "Standard", 3: "Sport", 4: "Ludicrous"}


class VaultSpeedSelect(VaultEntity, SelectEntity):
    """The print speed level, while a print runs on a printer that has speed levels."""

    _attr_translation_key = "speed"
    _attr_icon = "mdi:speedometer"
    _attr_options = list(SPEEDS.values())

    def __init__(self, coordinator, machine_id: int) -> None:
        super().__init__(coordinator, machine_id, "speed_select")

    @property
    def _status(self) -> dict:
        return (self.machine or {}).get("status") or {}

    @property
    def available(self) -> bool:
        return super().available and self._status.get("speed") is not None and self._status.get("state") in ("printing", "paused", "preparing")

    @property
    def current_option(self) -> str | None:
        return SPEEDS.get(self._status.get("speed"))

    async def async_select_option(self, option: str) -> None:
        level = next((k for k, v in SPEEDS.items() if v == option), None)
        if level is None:
            raise HomeAssistantError("Unknown print speed")
        try:
            await self.coordinator.client.set_speed(self.machine_id, level)
        except VaultError as e:
            raise HomeAssistantError(str(e)) from e
        await self.coordinator.async_request_refresh()
