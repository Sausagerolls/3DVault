"""Base entity: one device per 3DVault printer."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import VaultCoordinator

KIND_NAMES = {
    "bambu": "Bambu Lab",
    "moonraker": "Klipper (Moonraker)",
    "prusalink": "Prusa (PrusaLink)",
    "octoprint": "OctoPrint",
    "simulated": "Simulated",
}


class VaultEntity(CoordinatorEntity[VaultCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: VaultCoordinator, machine_id: int, key: str) -> None:
        super().__init__(coordinator)
        self.machine_id = machine_id
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{machine_id}_{key}"
        m = self.machine or {}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_{machine_id}")},
            name=m.get("name") or f"Printer {machine_id}",
            manufacturer=KIND_NAMES.get(m.get("kind", ""), m.get("kind") or "3DVault"),
            model=m.get("slicer_printer") or None,
            serial_number=m.get("serial") or None,
            configuration_url=coordinator.client.url + "/printers",
        )

    @property
    def machine(self) -> dict | None:
        return self.coordinator.data.machines.get(self.machine_id) if self.coordinator.data else None

    @property
    def status(self) -> dict:
        return (self.machine or {}).get("status") or {}

    @property
    def job(self) -> dict | None:
        return (self.machine or {}).get("active_job")

    @property
    def available(self) -> bool:
        return super().available and self.machine is not None
