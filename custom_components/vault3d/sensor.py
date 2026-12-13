"""Sensors for each printer: what it's doing, its queue and its spool."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfMass, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import VaultConfigEntry
from .entity import VaultEntity

STATES = ["offline", "idle", "preparing", "printing", "paused", "finished", "failed"]
ACTIVE = ("preparing", "printing", "paused")


def _active(m: dict) -> bool:
    return (m.get("status") or {}).get("state") in ACTIVE


def _remaining(m: dict) -> int | None:
    if not _active(m):
        return None
    s = m.get("status") or {}
    job = m.get("active_job") or {}
    return s.get("remaining_s") if s.get("remaining_s") is not None else job.get("remaining_s")


def _finish(m: dict) -> datetime | None:
    r = _remaining(m)
    if r is None:
        return None
    # Rounded to the minute, so it doesn't change on every update.
    return (dt_util.utcnow() + timedelta(seconds=r)).replace(second=0, microsecond=0)


def _temp(key: str) -> Callable[[dict], float | None]:
    def get(m: dict) -> float | None:
        if (m.get("status") or {}).get("state") == "offline":
            return None
        t = ((m.get("status") or {}).get(key) or {}).get("temp")
        return round(t, 1) if t is not None else None

    return get


def _spool_title(s: dict | None) -> str | None:
    if not s:
        return None
    return s.get("nickname") or " ".join(x for x in (s.get("brand"), s.get("name") or s.get("material")) if x) or f"Spool {s.get('id')}"


def _left_pct(m: dict) -> float | None:
    s = m.get("spool")
    if not s or not s.get("weight_g"):
        return None
    return round(100 * s["left_g"] / s["weight_g"], 1)


@dataclass(frozen=True, kw_only=True)
class VaultSensorDescription(SensorEntityDescription):
    value: Callable[[dict], Any]
    attrs: Callable[[dict], dict] | None = None
    unit_from: Callable[[dict], str | None] | None = None


SENSORS: tuple[VaultSensorDescription, ...] = (
    VaultSensorDescription(
        key="state",
        translation_key="state",
        device_class=SensorDeviceClass.ENUM,
        options=STATES,
        value=lambda m: (m.get("status") or {}).get("state") if (m.get("status") or {}).get("state") in STATES else "offline",
        attrs=lambda m: {
            "message": (m.get("status") or {}).get("message") or None,
            "alerts": [a.get("text") or a.get("code") for a in (m.get("status") or {}).get("alerts") or []],
            "machine_id": m.get("id"),
            "switches": [w["entity_id"] for w in m.get("switches") or []],
            # The card asks before turning these off.
            "power_switches": [w["entity_id"] for w in m.get("switches") or [] if w.get("role") == "power"],
            "cameras": len(m.get("cameras") or []) + (1 if m.get("has_camera") else 0),
        },
    ),
    VaultSensorDescription(
        key="progress",
        translation_key="progress",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=lambda m: round((m.get("status") or {}).get("progress") or 0, 1) if _active(m) else 0,
    ),
    VaultSensorDescription(
        key="remaining",
        translation_key="remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        value=_remaining,
    ),
    VaultSensorDescription(key="finish_time", translation_key="finish_time", device_class=SensorDeviceClass.TIMESTAMP, value=_finish),
    VaultSensorDescription(
        key="layer",
        translation_key="layer",
        value=lambda m: (m.get("status") or {}).get("layer") if _active(m) else None,
        attrs=lambda m: {"total_layers": (m.get("status") or {}).get("total_layers")},
    ),
    VaultSensorDescription(
        key="nozzle_temperature",
        translation_key="nozzle_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value=_temp("nozzle"),
        attrs=lambda m: {"target": ((m.get("status") or {}).get("nozzle") or {}).get("target")},
    ),
    VaultSensorDescription(
        key="bed_temperature",
        translation_key="bed_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value=_temp("bed"),
        attrs=lambda m: {"target": ((m.get("status") or {}).get("bed") or {}).get("target")},
    ),
    VaultSensorDescription(
        key="current_print",
        translation_key="current_print",
        value=lambda m: ((m.get("active_job") or {}).get("model_name") or (m.get("active_job") or {}).get("file_name")) if m.get("active_job") else None,
        attrs=lambda m: {
            "file": (m.get("active_job") or {}).get("file_name"),
            "sent_by": (m.get("active_job") or {}).get("user"),
            "started": (m.get("active_job") or {}).get("started_at"),
            "model_id": (m.get("active_job") or {}).get("model_id"),
        },
    ),
    VaultSensorDescription(
        key="print_cost",
        translation_key="print_cost",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value=lambda m: (m.get("active_job") or {}).get("cost"),
        unit_from=lambda m: m.get("currency"),
    ),
    VaultSensorDescription(
        key="print_filament",
        translation_key="print_filament",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        value=lambda m: (m.get("active_job") or {}).get("filament_g"),
    ),
    VaultSensorDescription(
        key="queue_length",
        translation_key="queue_length",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda m: m.get("queued", 0),
    ),
    VaultSensorDescription(
        key="queue_time",
        translation_key="queue_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        value=lambda m: m.get("queue_s"),
        attrs=lambda m: {"prints_without_estimate": m.get("queue_unknown"), "filament_g": m.get("queue_g"), "cost": m.get("queue_cost")},
    ),
    VaultSensorDescription(
        key="spool",
        translation_key="spool",
        value=lambda m: _spool_title(m.get("spool")),
        attrs=lambda m: {k: (m.get("spool") or {}).get(k) for k in ("material", "colour", "diameter", "weight_g", "left_g", "cost_per_kg", "currency")},
    ),
    VaultSensorDescription(
        key="spool_left",
        translation_key="spool_left",
        device_class=SensorDeviceClass.WEIGHT,
        native_unit_of_measurement=UnitOfMass.GRAMS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=lambda m: (m.get("spool") or {}).get("left_g"),
    ),
    VaultSensorDescription(
        key="spool_left_percent",
        translation_key="spool_left_percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=_left_pct,
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: VaultConfigEntry, add: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known: set[int] = set()

    def discover() -> None:
        new = [mid for mid in coordinator.data.machines if mid not in known]
        known.update(new)
        add(VaultSensor(coordinator, mid, d) for mid in new for d in SENSORS)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class VaultSensor(VaultEntity, SensorEntity):
    entity_description: VaultSensorDescription

    def __init__(self, coordinator, machine_id: int, description: VaultSensorDescription) -> None:
        super().__init__(coordinator, machine_id, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        return self.entity_description.value(self.machine) if self.machine else None

    @property
    def native_unit_of_measurement(self) -> str | None:
        if self.entity_description.unit_from and self.machine:
            return self.entity_description.unit_from(self.machine)
        return self.entity_description.native_unit_of_measurement

    @property
    def extra_state_attributes(self) -> dict | None:
        if self.entity_description.attrs and self.machine:
            return self.entity_description.attrs(self.machine)
        return None
