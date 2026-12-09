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
import zipfile

from sqlalchemy import func
from sqlalchemy.orm import Session, object_session

from .formats import parse_duration
from .models import File, Machine, PrintJob, Setting, Spool, SpoolUse, utcnow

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
    printing = in_use(db, s, on)[1] if on else 0
    return {
        "id": s.id,
        "brand": s.brand,
        "material": s.material,
        "name": s.name,
        "colour": s.colour,
        "diameter": s.diameter,
        "weight_g": s.weight_g,
        "left_g": round(max((s.left_g or 0) - printing, 0), 1),
        # Taken so far by the print running now, counted in left_g but not yet stored.
        "printing_g": round(printing, 1),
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
        db.query(SpoolUse.spool_id, func.count(func.distinct(SpoolUse.job_id)), func.coalesce(func.sum(SpoolUse.cost), 0))
        .filter(SpoolUse.spool_id.in_(ids))
        .group_by(SpoolUse.spool_id)
    )
    return {sid: {"prints": n, "cost": c} for sid, n, c in rows}


def spools_out(db: Session, spools: list[Spool]) -> list[dict]:
    usage = _usage(db, [s.id for s in spools])
    return [spool_out(db, s, usage) for s in spools]


def loaded(db: Session, machine: Machine) -> Spool | None:
    return db.get(Spool, machine.spool_id) if machine.spool_id else None


ACTIVE_STATES = ("uploading", "printing", "paused")


def _layer_profile(job: PrintJob) -> list[float] | None:
    """Filament fed by the end of each layer of the job's G-code (see
    toolpaths.extrusion_by_layer), cached beside the toolpath previews."""
    import json

    from .config import settings
    from .library import file_path
    from .toolpaths import extrusion_by_layer, read_gcode

    f = _file(job)
    if f is None:
        return None
    path = file_path(f)
    cache_dir = settings.cache_dir / "toolpaths"
    cache = cache_dir / f"{f.id}_{job.plate}.filament.json"
    try:
        if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
            return json.loads(cache.read_text())
        profile = extrusion_by_layer(read_gcode(path, job.plate))
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps([round(x, 2) for x in profile]))
        return profile
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None


def used_share(job: PrintJob) -> tuple[float, str]:
    """How much of the job's filament has been used so far, in percent, and how that was worked
    out: from the G-code, adding up each layer up to the one the printer is on, or from the
    printer's progress when the layer or G-code isn't known."""
    layer = job.layer
    if layer is not None and layer >= 0:
        profile = _layer_profile(job)
        if profile and profile[-1] > 0 and len(profile) > 1:
            last = len(profile) - 1
            done_before = profile[min(max(layer - 1, 0), last)]
            done_after = profile[min(max(layer, 0), last)]
            # The printer is partway through its current layer: count half of it.
            return min(max((done_before + done_after) / 2 / profile[-1] * 100, 0), 100), "layers"
    return min(max(job.progress or 0, 0), 100), "progress"


def _take(db: Session, job: PrintJob, spool: Spool | None, upto: float) -> None:
    """Record the filament the job used from the point the current spool went on (or the start)
    up to `upto` percent, and take it off that spool."""
    opts = dict(job.options or {})
    start = float(opts.get("spool_from", 0) or 0)
    upto = min(max(upto, 0), 100)
    opts["spool_from"] = upto
    job.options = opts
    grams, _ = job_filament(job, spool.diameter if spool else 1.75)
    if not grams or upto <= start:
        return
    used = round(grams * (upto - start) / 100, 2)
    job.filament_g = round((job.filament_g or 0) + used, 2)
    if spool is None:
        return
    cpg = cost_per_g(spool)
    cost = round(used * cpg, 4) if cpg else None
    if cost is not None:
        job.cost = round((job.cost or 0) + cost, 4)
    job.spool_id = spool.id
    spool.left_g = max((spool.left_g or 0) - used, 0)
    db.add(SpoolUse(spool_id=spool.id, job_id=job.id, grams=used, cost=cost))


def change_spool(db: Session, machine: Machine, spool_id: int | None) -> None:
    """Put a different spool (or none) on a printer. A print running there has used the old
    spool up to now and takes the rest from the new one."""
    if machine.spool_id == spool_id:
        return
    active = (
        db.query(PrintJob)
        .filter(PrintJob.machine_id == machine.id, PrintJob.state.in_(ACTIVE_STATES), PrintJob.started_at.isnot(None))
        .order_by(PrintJob.id)
        .first()
    )
    if active is not None and not (active.options or {}).get("plate_swap_job"):
        if "spool_from" not in (active.options or {}) and machine.spool_id is None:
            # No spool was recorded before: the new one only gives what's left of the print.
            active.options = {**(active.options or {}), "spool_from": used_share(active)[0]}
        else:
            _take(db, active, loaded(db, machine), used_share(active)[0])
    machine.spool_id = spool_id
    machine.spool_loaded_at = utcnow() if spool_id else None


def _counts(machine: Machine, job: PrintJob) -> bool:
    """Whether the loaded spool gives the job's filament (see use_filament)."""
    return not ("spool_from" not in (job.options or {}) and machine.spool_loaded_at and job.started_at and machine.spool_loaded_at > job.started_at)


def in_use(db: Session, spool: Spool, machine: Machine) -> tuple[PrintJob | None, float]:
    """The print running on the spool's printer and the grams it has taken from the spool so
    far. Prints only take their filament off the spool when they end, so what's left shown
    while printing subtracts this."""
    active = (
        db.query(PrintJob)
        .filter(PrintJob.machine_id == machine.id, PrintJob.state.in_(ACTIVE_STATES), PrintJob.started_at.isnot(None))
        .order_by(PrintJob.id)
        .first()
    )
    if active is None or (active.options or {}).get("plate_swap_job") or not _counts(machine, active):
        return None, 0
    grams, _ = job_filament(active, spool.diameter)
    start = float((active.options or {}).get("spool_from", 0) or 0)
    upto = used_share(active)[0]
    if not grams or upto <= start:
        return active, 0
    return active, grams * (upto - start) / 100


def settle(db: Session, spool: Spool) -> None:
    """Take what a running print has used so far off the spool now, before what's left is set
    by hand (from weighing it, say), so the end of the print doesn't take it again."""
    m = db.query(Machine).filter(Machine.spool_id == spool.id).first()
    if m is None:
        return
    active, grams = in_use(db, spool, m)
    if active is not None and grams > 0:
        _take(db, active, spool, used_share(active)[0])


def use_filament(db: Session, machine: Machine, job: PrintJob, outcome: str) -> None:
    """Record a print's filament and cost when it ends, taking it off the loaded spool. Any part
    already taken from an earlier spool (see change_spool) isn't counted again."""
    if not job.started_at or outcome not in ("finished", "failed", "cancelled"):
        return
    spool = loaded(db, machine)
    if not _counts(machine, job):
        # Loaded partway through before 3DVault noted how far the print had got: the share it
        # gave isn't known, so only the print's filament is recorded.
        spool = None
    _take(db, job, spool, 100 if outcome == "finished" else used_share(job)[0])


def job_costs(db: Session, job: PrintJob, spool: Spool | None) -> dict:
    """Filament and cost for a job: what it used once it has ended, else what it should use
    from the spool loaded now."""
    if job.state in ("finished", "failed", "cancelled"):
        return {"filament_g": job.filament_g, "cost": job.cost}
    grams, _ = job_filament(job, spool.diameter if spool else 1.75)
    cpg = cost_per_g(spool)
    return {"filament_g": grams, "cost": round(grams * cpg, 4) if grams and cpg else None}


def next_short(db: Session, machine: Machine, active: PrintJob | None, waiting: list[PrintJob]) -> dict | None:
    """The next print in the queue, when the loaded spool hasn't enough filament left for it.

    Only between prints: the apps ask for a fresh spool when someone clears the bed.
    """
    spool = loaded(db, machine)
    if spool is None or active is not None or not waiting:
        return None
    job = waiting[0]
    grams, _ = job_filament(job, spool.diameter)
    left = spool.left_g or 0
    if not grams or grams + MARGIN_G <= left:
        return None
    return {"job_id": job.id, "name": job.model_name or job.file_name, "needs_g": round(grams, 1), "left_g": round(max(left, 0), 1)}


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
