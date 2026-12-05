"""Binary sensors for each printer: online, bed needs clearing, problem."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import VaultConfigEntry
from .entity import VaultEntity


@dataclass(frozen=True, kw_only=True)
class VaultBinaryDescription(BinarySensorEntityDescription):
    value: Callable[[dict], bool]


def _problem(m: dict) -> bool:
    s = m.get("status") or {}
    return s.get("state") == "failed" or any(a.get("severity") in ("error", "fatal", "serious") for a in s.get("alerts") or [])


BINARY: tuple[VaultBinaryDescription, ...] = (
    VaultBinaryDescription(
        key="online",
        translation_key="online",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda m: (m.get("status") or {}).get("state", "offline") != "offline",
    ),
    VaultBinaryDescription(key="needs_bed_clear", translation_key="needs_bed_clear", value=lambda m: bool(m.get("needs_clear"))),
    VaultBinaryDescription(key="problem", translation_key="problem", device_class=BinarySensorDeviceClass.PROBLEM, value=_problem),
)


async def async_setup_entry(hass: HomeAssistant, entry: VaultConfigEntry, add: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known: set[int] = set()

    def discover() -> None:
        new = [mid for mid in coordinator.data.machines if mid not in known]
        known.update(new)
        add(VaultBinarySensor(coordinator, mid, d) for mid in new for d in BINARY)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class VaultBinarySensor(VaultEntity, BinarySensorEntity):
    entity_description: VaultBinaryDescription

    def __init__(self, coordinator, machine_id: int, description: VaultBinaryDescription) -> None:
        super().__init__(coordinator, machine_id, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value(self.machine) if self.machine else None
