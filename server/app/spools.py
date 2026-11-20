"""The spool library, the spool loaded on each printer, and what prints use and cost.

Spools are added to a library with their maker, material, colour, size and price. Loading one
on a printer means each print 3DVault runs there takes the filament its slicer expected off that
spool when it ends (part of it for a print that stopped early), and records the filament and its
cost on the print. Waiting prints are checked against what's left, in queue order, so the queue
can warn before a print runs out partway through.

Prints started outside 3DVault aren't counted, since their files aren't here: weigh the spool
and correct what's left now and then.
"""

import math
import re
import time

from sqlalchemy import func
from sqlalchemy.orm import Session, object_session

from .formats import parse_duration
from .models import File, Machine, PrintJob, Setting, Spool

DIAMETERS = (1.75, 2.85)
# Grams per cubic centimetre, for G-code that only gives the filament length.
DENSITY = {
    "PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21, "PA": 1.14, "PC": 1.20,
    "PVA": 1.23, "HIPS": 1.04,
}
DEFAULT_DENSITY = 1.24
# Slicer estimates are close but not exact: warn a little before the spool is calculated to run out.
MARGIN_G = 5.0
CURRENCY_SETTING = "currency"
DEFAULT_CURRENCY = "GBP"


def currency(db: Session) -> str:
    s = db.get(Setting, CURRENCY_SETTING)
    return s.value if s and s.value else DEFAULT_CURRENCY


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


def cost_per_g(spool: Spool | None) -> float | None:
    if spool is None or not spool.price or not spool.weight_g:
        return None
    return spool.price / spool.weight_g


def _file(job: PrintJob) -> File | None:
    db: Session | None = object_session(job)
    return db.get(File, job.file_id) if db is not None and job.file_id else None


def job_filament(job: PrintJob, diameter: float = 1.75) -> tuple[float | None, str]:
    """Grams of filament the slicer expects the job to use, and the material it was sliced for."""
    f = _file(job)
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
        if meta.get("filament_mm"):
            mm = float(meta["filament_mm"])
        elif meta.get("filament_m"):
            mm = float(meta["filament_m"]) * 1000
        else:
            return None, material
    except (TypeError, ValueError):
        return None, material
    radius_cm = (diameter or 1.75) / 20
    volume = math.pi * radius_cm**2 * (mm / 10)  # cm³
    return round(volume * density(material), 1), material


# A time at the end of a file name, as OrcaSlicer and Bambu Studio add by default: "Box_PLA_1h24m".
_NAME_TIME = re.compile(r"[_ ]((?:\d+d)?(?:\d+h)?(?:\d+m)?(?:\d+s)?)$", re.I)


def _time_in_name(name: str) -> int | None:
    stem = re.sub(r"(\.gcode)?(\.3mf)?$|\.(gcode|gco|g)$", "", name or "", flags=re.I)
    m = _NAME_TIME.search(stem)
    return parse_duration(m.group(1)) if m and m.group(1) else None


_PACE: dict[int, tuple[float, float | None]] = {}


def _seconds_per_gram(db: Session, machine_id: int) -> float | None:
    """How long this printer has taken per gram of filament over its recent prints."""
    cached = _PACE.get(machine_id)
    if cached and time.monotonic() - cached[0] < 300:
        return cached[1]
    secs = grams = 0.0
    recent = (
        db.query(PrintJob)
        .filter(PrintJob.machine_id == machine_id, PrintJob.state == "finished", PrintJob.started_at.isnot(None))
        .order_by(PrintJob.id.desc())
        .limit(30)
    )
    for j in recent:
        if (j.options or {}).get("plate_swap_job") or not j.finished_at:
            continue
        g = j.filament_g or job_filament(j)[0]
        took = (j.finished_at - j.started_at).total_seconds()
        if g and g > 1 and took > 60:
            secs, grams = secs + took, grams + g
    pace = secs / grams if grams >= 20 else None
    _PACE[machine_id] = (time.monotonic(), pace)
    return pace


def job_estimate(job: PrintJob) -> tuple[int | None, str]:
    """How long the job should take, in seconds, and where that came from: the slicer's
    estimate in the file, the time in the file name, or a guess from this printer's past prints
    and the filament the job needs."""
    f = _file(job)
    if f is not None:
        meta = f.meta or {}
        for plate in (meta.get("sliced") or {}).get("plates") or []:
            if plate.get("index") == job.plate and plate.get("time_s"):
                return int(plate["time_s"]), "slicer"
        s = parse_duration(meta.get("print_time"))
        if s:
            return s, "slicer"
    s = _time_in_name(job.file_name.rsplit("/", 1)[-1]) or _time_in_name(job.model_name)
    if s:
        return s, "file name"
    db = object_session(job)
    grams = job_filament(job)[0]
    pace = _seconds_per_gram(db, job.machine_id) if db is not None and grams else None
    if pace:
        return int(grams * pace), "guess"
    return None, ""


def spool_out(db: Session, s: Spool | None, usage: dict | None = None) -> dict | None:
    if s is None:
        return None
    on = db.query(Machine).filter(Machine.spool_id == s.id).first()
    used = usage.get(s.id) if usage is not None else _usage(db, [s.id]).get(s.id)
    cpg = cost_per_g(s)
    return {
        "id": s.id,
        "brand": s.brand,
        "material": s.material,
        "name": s.name,
        "colour": s.colour,
        "diameter": s.diameter,
        "weight_g": s.weight_g,
        "left_g": round(max(s.left_g or 0, 0), 1),
        "empty_weight_g": s.empty_weight_g,
        "price": s.price,
        "cost_per_kg": round(cpg * 1000, 2) if cpg else None,
        "currency": currency(db),
        "notes": s.notes,
        "created_at": s.created_at,
        "finished_at": s.finished_at,
        "machine_id": on.id if on else None,
        "machine_name": on.name if on else None,
        "prints": (used or {}).get("prints", 0),
        "spent": round((used or {}).get("cost", 0), 2),
    }


def _usage(db: Session, ids: list[int]) -> dict[int, dict]:
    rows = (
        db.query(PrintJob.spool_id, func.count(PrintJob.id), func.coalesce(func.sum(PrintJob.cost), 0))
        .filter(PrintJob.spool_id.in_(ids))
        .group_by(PrintJob.spool_id)
    )
    return {sid: {"prints": n, "cost": c} for sid, n, c in rows}


def spools_out(db: Session, spools: list[Spool]) -> list[dict]:
    usage = _usage(db, [s.id for s in spools])
    return [spool_out(db, s, usage) for s in spools]


def loaded(db: Session, machine: Machine) -> Spool | None:
    return db.get(Spool, machine.spool_id) if machine.spool_id else None


def use_filament(db: Session, machine: Machine, job: PrintJob, outcome: str) -> None:
    """Record a print's filament and cost when it ends, and take it off the loaded spool."""
    if not job.started_at or outcome not in ("finished", "failed", "cancelled"):
        return
    spool = loaded(db, machine)
    grams, _ = job_filament(job, spool.diameter if spool else 1.75)
    if not grams:
        return
    share = 1.0 if outcome == "finished" else min(max((job.progress or 0) / 100, 0), 1)
    used = round(grams * share, 2)
    job.filament_g = used
    # A spool loaded partway through the print has only given the rest of it: leave it be.
    if spool is None or (machine.spool_loaded_at and job.started_at < machine.spool_loaded_at):
        return
    job.spool_id = spool.id
    cpg = cost_per_g(spool)
    job.cost = round(used * cpg, 4) if cpg else None
    spool.left_g = max((spool.left_g or 0) - used, 0)


def job_costs(db: Session, job: PrintJob, spool: Spool | None) -> dict:
    """Filament and cost for a job: what it used once it has ended, else what it should use
    from the spool loaded now."""
    if job.state in ("finished", "failed", "cancelled"):
        return {"filament_g": job.filament_g, "cost": job.cost}
    grams, _ = job_filament(job, spool.diameter if spool else 1.75)
    cpg = cost_per_g(spool)
    return {"filament_g": grams, "cost": round(grams * cpg, 4) if grams and cpg else None}


def queue_warnings(db: Session, machine: Machine, active: PrintJob | None, waiting: list[PrintJob]) -> dict[int, str]:
    """A warning for each waiting job that won't fit on the spool or was sliced for another material.

    Jobs are taken in queue order, each after the filament the ones before it need.
    """
    spool = loaded(db, machine)
    if spool is None:
        return {}
    out: dict[int, str] = {}
    left = spool.left_g or 0
    if active is not None:
        grams, _ = job_filament(active, spool.diameter)
        if grams:
            left -= grams * (1 - min(max((active.progress or 0) / 100, 0), 1))
    have_material = base_material(spool.material)
    for j in waiting:
        notes = []
        grams, material = job_filament(j, spool.diameter)
        if grams:
            if grams + MARGIN_G > left:
                have = max(left, 0)
                where = " after the prints before it" if have < (spool.left_g or 0) else ""
                if grams > have:
                    notes.append(f"Needs about {grams:.0f} g of filament, but only about {have:.0f} g will be left on the spool{where}.")
                else:
                    notes.append(f"Needs about {grams:.0f} g of filament and about {have:.0f} g will be left on the spool{where}. It may run out.")
            left -= grams
        if have_material and material and base_material(material) != have_material:
            notes.append(f"Sliced for {material}, but {spool.material} is loaded.")
        if notes:
            out[j.id] = " ".join(notes)
    return out
