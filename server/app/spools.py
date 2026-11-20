"""The filament spool loaded on each printer, and whether the queue will fit on it.

Someone records a spool when they load it: the material, the filament diameter and how much
filament it holds. Each print 3DVault runs takes off the filament its slicer expected it to use
(part of it for a print that stopped early). Waiting prints are checked against what is left,
in queue order, so the queue can warn before a print runs out partway through.

Prints started outside 3DVault aren't counted, since their files aren't here: weigh the spool
and update what's left now and then.
"""

import math

from sqlalchemy.orm import Session, object_session

from .models import File, Machine, PrintJob

DIAMETERS = (1.75, 2.85)
# Grams per cubic centimetre, for G-code that only gives the filament length.
DENSITY = {
    "PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21, "PA": 1.14, "PC": 1.20,
    "PVA": 1.23, "HIPS": 1.04,
}
DEFAULT_DENSITY = 1.24
# Slicer estimates are close but not exact: warn a little before the spool is calculated to run out.
MARGIN_G = 5.0


def density(material: str) -> float:
    m = (material or "").upper()
    for name, d in DENSITY.items():
        if m.startswith(name):
            return d
    return DEFAULT_DENSITY


def base_material(material: str) -> str:
    """"PLA Basic" and "PLA" are the same material for the mismatch check."""
    m = (material or "").strip().upper()
    for name in sorted(DENSITY, key=len, reverse=True):
        if m.startswith(name):
            return name
    return m.split(" ")[0] if m else ""


def job_filament(job: PrintJob, machine: Machine | None = None) -> tuple[float | None, str]:
    """Grams of filament the slicer expects the job to use, and the material it was sliced for."""
    db: Session | None = object_session(job)
    f = db.get(File, job.file_id) if db is not None and job.file_id else None
    if f is None:
        return None, ""
    meta = f.meta or {}
    material = str(meta.get("filament_type") or "").split(";")[0].strip()
    for plate in (meta.get("sliced") or {}).get("plates") or []:
        if plate.get("index") == job.plate:
            types = [x.get("type", "") for x in plate.get("filaments") or [] if x.get("type")]
            material = types[0] if types else material
            if plate.get("weight_g"):
                return plate["weight_g"], material
    try:
        if meta.get("filament_g"):
            return float(meta["filament_g"]), material
        mm = float(meta["filament_mm"]) if meta.get("filament_mm") else float(meta["filament_m"]) * 1000 if meta.get("filament_m") else None
    except (TypeError, ValueError):
        return None, material
    if mm is None:
        return None, material
    diameter = (machine.spool_diameter if machine and machine.spool_diameter else 1.75) / 10  # cm
    volume = math.pi * (diameter / 2) ** 2 * (mm / 10)  # cm³
    return round(volume * density(material or (machine.spool_material if machine else "")), 1), material


def spool_out(m: Machine) -> dict | None:
    if not m.spool_weight_g:
        return None
    return {
        "material": m.spool_material,
        "diameter": m.spool_diameter,
        "weight_g": m.spool_weight_g,
        "left_g": round(max(m.spool_left_g or 0, 0), 1),
        "loaded_at": m.spool_loaded_at,
    }


def use_filament(machine: Machine, job: PrintJob, outcome: str) -> None:
    """Take a print's filament off the loaded spool when it ends."""
    if not machine.spool_weight_g or not job.started_at or outcome not in ("finished", "failed", "cancelled"):
        return
    if machine.spool_loaded_at and job.started_at < machine.spool_loaded_at:
        return  # the spool went on partway through: it's only had the rest of the print
    grams, _ = job_filament(job, machine)
    if not grams:
        return
    share = 1.0 if outcome == "finished" else min(max((job.progress or 0) / 100, 0), 1)
    machine.spool_left_g = max((machine.spool_left_g or 0) - grams * share, 0)


def queue_warnings(machine: Machine, active: PrintJob | None, waiting: list[PrintJob]) -> dict[int, str]:
    """A warning for each waiting job that won't fit on the spool or was sliced for another material.

    Jobs are taken in queue order, each after the filament the ones before it need.
    """
    if not machine.spool_weight_g:
        return {}
    out: dict[int, str] = {}
    left = machine.spool_left_g or 0
    if active is not None:
        grams, _ = job_filament(active, machine)
        if grams:
            left -= grams * (1 - min(max((active.progress or 0) / 100, 0), 1))
    loaded = base_material(machine.spool_material)
    for j in waiting:
        notes = []
        grams, material = job_filament(j, machine)
        if grams:
            if grams + MARGIN_G > left:
                have = max(left, 0)
                where = " after the prints before it" if have < (machine.spool_left_g or 0) else ""
                if grams > have:
                    notes.append(f"Needs about {grams:.0f} g of filament, but only about {have:.0f} g will be left on the spool{where}.")
                else:
                    notes.append(f"Needs about {grams:.0f} g of filament and about {have:.0f} g will be left on the spool{where}. It may run out.")
            left -= grams
        if loaded and material and base_material(material) != loaded:
            notes.append(f"Sliced for {material}, but {machine.spool_material} is loaded.")
        if notes:
            out[j.id] = " ".join(notes)
    return out
