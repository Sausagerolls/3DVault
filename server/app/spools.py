"""The spool library, the spools loaded on each printer, and what prints use and cost.

Spools are added to a library with their maker, material, colour, size and price. Loading one
on a printer means each print 3DVault runs there takes the filament its slicer expected off that
spool when it ends (part of it for a print that stopped early), and records the filament and its
cost on the print. Waiting prints are checked against what's left, in queue order, so the queue
can warn before a print runs out partway through.

A printer has one place for a spool of its own (its holder, or the external spool on a Bambu
printer with an AMS: Machine.spool_id) and, with an AMS, one per AMS slot (SlotSpool). A print
sent with an AMS mapping takes each filament's share, as the slicer worked it out, off the spool
in the slot that filament was mapped to. A "slot" below is an AMS tray index (unit * 4 + slot),
or None for the printer's own holder.

Prints started outside 3DVault are counted once their file has been fetched from the printer
(see printing.PrintManager._fetch_external), where the printer allows it.
"""

import logging
import math
import re
import threading
import time
import zipfile

from sqlalchemy import func
from sqlalchemy.orm import Session, object_session

from .formats import parse_duration
from .models import File, Machine, PrintJob, Setting, SlotSpool, Spool, SpoolUse, utcnow

log = logging.getLogger("vault.spools")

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


def slot_label(slot: int | None) -> str:
    if slot is None:
        return "the printer's own spool holder"
    return f"AMS slot {slot % 4 + 1}" if slot < 4 else f"AMS {slot // 4 + 1} slot {slot % 4 + 1}"


def spool_title(s: Spool) -> str:
    return s.nickname or " ".join(x for x in (s.brand, s.name or s.material) if x)


def spool_out(db: Session, s: Spool | None, usage: dict | None = None) -> dict | None:
    if s is None:
        return None
    pos = position(db, s)
    on, slot = pos if pos else (None, None)
    used = usage.get(s.id) if usage is not None else _usage(db, [s.id]).get(s.id)
    cpg = cost_per_g(s)
    printing = in_use(db, s)[1]
    return {
        "id": s.id,
        "brand": s.brand,
        "material": s.material,
        "name": s.name,
        "nickname": s.nickname,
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
        # The AMS slot it's in on that printer, or None for the printer's own holder.
        "slot": slot,
        # Its filament preset in OrcaSlicer, made from the spool library.
        "orca_preset": _preset_name(db, s),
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


def _preset_name(db: Session, s: Spool) -> str | None:
    from .spoolpresets import preset_names

    if s.finished_at is not None:
        return None
    return preset_names(db.query(Spool).filter(Spool.finished_at.is_(None)).all(), db).get(s.id)


def spools_out(db: Session, spools: list[Spool]) -> list[dict]:
    usage = _usage(db, [s.id for s in spools])
    return [spool_out(db, s, usage) for s in spools]


def loaded(db: Session, machine: Machine) -> Spool | None:
    """The spool on the printer's own holder (the external spool on a printer with an AMS)."""
    return db.get(Spool, machine.spool_id) if machine.spool_id else None


def _slot_row(db: Session, machine: Machine, slot: int) -> SlotSpool | None:
    return db.query(SlotSpool).filter(SlotSpool.machine_id == machine.id, SlotSpool.slot == slot).first()


def spool_at(db: Session, machine: Machine, slot: int | None) -> Spool | None:
    if slot is None:
        return loaded(db, machine)
    row = _slot_row(db, machine, slot)
    return db.get(Spool, row.spool_id) if row else None


def _loaded_time(db: Session, machine: Machine, slot: int | None):
    if slot is None:
        return machine.spool_loaded_at
    row = _slot_row(db, machine, slot)
    return row.loaded_at if row else None


def slot_spools(db: Session, machine: Machine) -> dict[int, Spool]:
    rows = db.query(SlotSpool).filter(SlotSpool.machine_id == machine.id).all()
    return {r.slot: s for r in rows if (s := db.get(Spool, r.spool_id)) is not None}


def position(db: Session, spool: Spool) -> tuple[Machine, int | None] | None:
    """The printer and slot a spool is loaded in, if it's loaded."""
    m = db.query(Machine).filter(Machine.spool_id == spool.id).first()
    if m is not None:
        return m, None
    row = db.query(SlotSpool).filter(SlotSpool.spool_id == spool.id).first()
    if row is not None and (m := db.get(Machine, row.machine_id)) is not None:
        return m, row.slot
    return None


def job_parts(job: PrintJob, diameter: float = 1.75) -> list[tuple[int | None, float | None, str]]:
    """Where a job takes its filament from: (slot, grams, material) for each slot it uses.

    A job sent with an AMS mapping uses the slots its filaments were mapped to, each giving
    what the slicer worked out for that filament. Anything else comes off the printer's own
    holder.
    """
    grams, material = job_filament(job, diameter)
    mapping = (job.options or {}).get("ams_mapping") or []
    trays = [t for t in mapping if isinstance(t, int) and t >= 0]
    if not trays:
        return [(None, grams, material)]
    f = _file(job)
    plates = (((f.meta or {}).get("sliced") or {}).get("plates") or []) if f is not None else []
    filaments: list[dict] = []
    for plate in plates:
        if plate.get("index") == job.plate:
            filaments = plate.get("filaments") or []
    parts: dict[int | None, list] = {}
    for fil in filaments:
        used = float(fil.get("used_g") or 0)
        k = int(fil.get("id") or 0)
        if used <= 0 or k < 1:
            continue
        tray = mapping[k - 1] if k <= len(mapping) and isinstance(mapping[k - 1], int) else -1
        slot = tray if tray >= 0 else None
        part = parts.setdefault(slot, [0.0, fil.get("type") or material])
        part[0] += used
    if not parts:
        # No split by filament in the file: it all comes from the first slot used.
        return [(trays[0], grams, material)]
    return [(slot, round(g, 2), mat) for slot, (g, mat) in parts.items()]


def _part_grams(job: PrintJob, slot: int | None, diameter: float = 1.75) -> float | None:
    """Grams the job takes from one slot, or None when it doesn't use that slot."""
    for s, grams, _ in job_parts(job, diameter):
        if s == slot:
            return grams or 0
    return None


ACTIVE_STATES = ("uploading", "printing", "paused")


_PROFILE_LOCK = threading.Lock()
_PROFILE_RUN = threading.Lock()
_PROFILING: set = set()


def _layer_profile(job: PrintJob) -> dict | None:
    """Filament fed by the end of each layer of the job's G-code, in all and per filament (see
    toolpaths.extrusion_by_tool), cached beside the toolpath previews. Reading a long print's
    G-code takes a while, so it's worked out in the background, and until then this is None."""
    import json

    from .config import settings
    from .library import file_path

    f = _file(job)
    if f is None:
        return None
    path = file_path(f)
    cache = settings.cache_dir / "toolpaths" / f"{f.id}_{job.plate}.filament2.json"
    try:
        if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
            data = json.loads(cache.read_text())
            data["tools"] = {int(k): v for k, v in data.get("tools", {}).items()}
            return data
    except (OSError, ValueError):
        pass
    with _PROFILE_LOCK:
        if cache not in _PROFILING:
            _PROFILING.add(cache)
            threading.Thread(target=_build_profile, args=(path, job.plate, cache), daemon=True).start()
    return None


def _build_profile(path, plate: int, cache) -> None:
    import json

    from .toolpaths import extrusion_by_tool, gcode_lines

    try:
        # One at a time, so two long prints starting together don't both hold the CPU.
        with _PROFILE_RUN:
            with gcode_lines(path, plate) as lines:
                data = extrusion_by_tool(lines)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({
            "total": [round(x, 2) for x in data["total"]],
            "tools": {str(t): [round(x, 2) for x in v] for t, v in data["tools"].items()},
        }))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        log.warning("couldn't read the G-code of %s plate %s: %s", path, plate, e)
    finally:
        with _PROFILE_LOCK:
            _PROFILING.discard(cache)


# Every slot, as against the printer's own holder (None).
ALL_SLOTS = "all"


def _slot_tools(job: PrintJob, slot) -> list[int] | None:
    """The G-code tools (filament number - 1) a slot feeds, or None for all of them."""
    if slot == ALL_SLOTS:
        return None
    mapping = (job.options or {}).get("ams_mapping") or []
    if not any(isinstance(t, int) and t >= 0 for t in mapping):
        return None
    return [k for k, t in enumerate(mapping) if (t if isinstance(t, int) and t >= 0 else None) == slot]


def used_share(job: PrintJob, slot=ALL_SLOTS) -> tuple[float, str]:
    """How much of the job's filament has been used so far, in percent, and how that was worked
    out: from the G-code, adding up each layer up to the one the printer is on, or from the
    printer's progress when the layer or G-code isn't known. Given a slot, the share of the
    filaments fed from that slot: in a multi-colour print one colour can be done long before
    another."""
    layer = job.layer
    if layer is not None and layer >= 0:
        profile = _layer_profile(job)
        series = profile["total"] if profile else None
        tools = _slot_tools(job, slot) if profile else None
        if tools:
            own = [profile["tools"][t] for t in tools if t in profile["tools"]]
            if own and sum(v[-1] for v in own) > 0:
                series = [sum(v[i] for v in own) for i in range(len(own[0]))]
        if series and series[-1] > 0 and len(series) > 1:
            last = len(series) - 1
            done_before = series[min(max(layer - 1, 0), last)]
            done_after = series[min(max(layer, 0), last)]
            # The printer is partway through its current layer: count half of it.
            return min(max((done_before + done_after) / 2 / series[-1] * 100, 0), 100), "layers"
    return min(max(job.progress or 0, 0), 100), "progress"


def _from_key(slot: int | None) -> str:
    """The job option holding how far the job had got when the spool in this slot went on."""
    return "spool_from" if slot is None else f"spool_from_{slot}"


def _take(db: Session, job: PrintJob, slot: int | None, spool: Spool | None, grams: float | None, upto: float) -> None:
    """Record the filament the job used from one slot, from the point the current spool there
    went on (or the start) up to `upto` percent, and take it off that spool."""
    key = _from_key(slot)
    opts = dict(job.options or {})
    start = float(opts.get(key, 0) or 0)
    upto = min(max(upto, 0), 100)
    opts[key] = upto
    job.options = opts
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


def _active(db: Session, machine: Machine) -> PrintJob | None:
    job = (
        db.query(PrintJob)
        .filter(PrintJob.machine_id == machine.id, PrintJob.state.in_(ACTIVE_STATES), PrintJob.started_at.isnot(None))
        .order_by(PrintJob.id)
        .first()
    )
    return None if job is None or (job.options or {}).get("plate_swap_job") else job


def _counts(loaded_time, job: PrintJob, slot: int | None) -> bool:
    """Whether the spool loaded at loaded_time gives the job's filament from this slot. A spool
    put on partway through before 3DVault noted how far the print had got gives an unknown share."""
    return not (_from_key(slot) not in (job.options or {}) and loaded_time and job.started_at and loaded_time > job.started_at)


def change_spool(db: Session, machine: Machine, spool_id: int | None, slot: int | None = None) -> None:
    """Put a different spool (or none) in a slot of a printer. A print running there has used
    the old spool up to now and takes the rest from the new one."""
    current = spool_at(db, machine, slot)
    if (current.id if current else None) == spool_id:
        return
    active = _active(db, machine)
    if active is not None:
        grams = _part_grams(active, slot, current.diameter if current else 1.75)
        if grams is not None:
            key = _from_key(slot)
            if current is None or not _counts(_loaded_time(db, machine, slot), active, slot):
                # No spool's share was known before: the new one only gives what's left of the print.
                active.options = {**(active.options or {}), key: used_share(active, slot)[0]}
            else:
                _take(db, active, slot, current, grams, used_share(active, slot)[0])
    if slot is None:
        machine.spool_id = spool_id
        machine.spool_loaded_at = utcnow() if spool_id else None
        return
    row = _slot_row(db, machine, slot)
    if spool_id is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(SlotSpool(machine_id=machine.id, slot=slot, spool_id=spool_id, loaded_at=utcnow()))
    else:
        row.spool_id, row.loaded_at = spool_id, utcnow()
    db.flush()


def unload_everywhere(db: Session, spool: Spool) -> None:
    """Take a spool off whichever printer and slot it's in."""
    for m in db.query(Machine).filter(Machine.spool_id == spool.id).all():
        change_spool(db, m, None)
    for row in db.query(SlotSpool).filter(SlotSpool.spool_id == spool.id).all():
        m = db.get(Machine, row.machine_id)
        if m is not None:
            change_spool(db, m, None, row.slot)


def in_use(db: Session, spool: Spool) -> tuple[PrintJob | None, float]:
    """The print running on the spool's printer and the grams it has taken from the spool so
    far. Prints only take their filament off the spool when they end, so what's left shown
    while printing subtracts this."""
    pos = position(db, spool)
    if pos is None:
        return None, 0
    machine, slot = pos
    active = _active(db, machine)
    if active is None or not _counts(_loaded_time(db, machine, slot), active, slot):
        return None, 0
    grams = _part_grams(active, slot, spool.diameter)
    if grams is None:
        return None, 0
    start = float((active.options or {}).get(_from_key(slot), 0) or 0)
    upto = used_share(active, slot)[0]
    if not grams or upto <= start:
        return active, 0
    return active, grams * (upto - start) / 100


def settle(db: Session, spool: Spool) -> None:
    """Take what a running print has used so far off the spool now, before what's left is set
    by hand (from weighing it, say), so the end of the print doesn't take it again."""
    active, grams = in_use(db, spool)
    if active is not None and grams > 0:
        machine, slot = position(db, spool)
        _take(db, active, slot, spool, _part_grams(active, slot, spool.diameter), used_share(active, slot)[0])


def use_filament(db: Session, machine: Machine, job: PrintJob, outcome: str) -> None:
    """Record a print's filament and cost when it ends, taking it off the spools it used. Any
    part already taken from an earlier spool (see change_spool) isn't counted again."""
    if not job.started_at or outcome not in ("finished", "failed", "cancelled"):
        return
    main = loaded(db, machine)
    for slot, grams, _ in job_parts(job, main.diameter if main else 1.75):
        upto = 100 if outcome == "finished" else used_share(job, slot)[0]
        spool = spool_at(db, machine, slot)
        if not _counts(_loaded_time(db, machine, slot), job, slot):
            # Loaded partway through before 3DVault noted how far the print had got: the share it
            # gave isn't known, so only the print's filament is recorded.
            spool = None
        _take(db, job, slot, spool, grams, upto)


def job_costs(db: Session, job: PrintJob) -> dict:
    """Filament and cost for a job: what it used once it has ended, else what it should use
    from the spools loaded now."""
    if job.state in ("finished", "failed", "cancelled"):
        return {"filament_g": job.filament_g, "cost": job.cost}
    machine = job.machine
    main = loaded(db, machine) if machine else None
    total, cost = 0.0, None
    for slot, grams, _ in job_parts(job, main.diameter if main else 1.75):
        if not grams:
            continue
        total += grams
        cpg = cost_per_g(spool_at(db, machine, slot)) if machine else None
        if cpg:
            cost = (cost or 0) + grams * cpg
    return {"filament_g": round(total, 2) if total else None, "cost": round(cost, 4) if cost is not None else None}


def queue_totals(db: Session, waiting: list[PrintJob]) -> tuple[float, float | None]:
    """Filament the waiting prints need, and its cost from the spools they'll use."""
    grams, cost = 0.0, None
    for j in waiting:
        c = job_costs(db, j)
        grams += c["filament_g"] or 0
        if c["cost"] is not None:
            cost = (cost or 0) + c["cost"]
    return round(grams, 1), round(cost, 2) if cost is not None else None


def next_short(db: Session, machine: Machine, active: PrintJob | None, waiting: list[PrintJob]) -> dict | None:
    """The next print in the queue, when a spool it uses hasn't enough filament left for it.

    Only between prints: the apps ask for a fresh spool when someone clears the bed.
    """
    if active is not None or not waiting:
        return None
    job = waiting[0]
    for slot, grams, _ in job_parts(job):
        spool = spool_at(db, machine, slot)
        if spool is None or not grams:
            continue
        left = spool.left_g or 0
        if grams + MARGIN_G > left:
            return {
                "job_id": job.id, "name": job.model_name or job.file_name, "needs_g": round(grams, 1),
                "left_g": round(max(left, 0), 1), "slot": slot, "spool_id": spool.id, "spool": spool_title(spool),
            }
    return None


def queue_warnings(db: Session, machine: Machine, active: PrintJob | None, waiting: list[PrintJob]) -> dict[int, str]:
    """A warning for each waiting job that won't fit on a spool or was sliced for another material.

    Jobs are taken in queue order, each after the filament the ones before it need.
    """
    spools: dict[int | None, Spool | None] = {}
    left: dict[int | None, float] = {}

    def spool_for(slot):
        if slot not in spools:
            spools[slot] = spool_at(db, machine, slot)
            sp = spools[slot]
            left[slot] = (sp.left_g or 0) if sp else 0
        return spools[slot]

    if active is not None:
        for slot, grams, _ in job_parts(active):
            if spool_for(slot) is not None and grams:
                left[slot] -= grams * (1 - min(max((active.progress or 0) / 100, 0), 1))
    out: dict[int, str] = {}
    for j in waiting:
        notes = []
        parts = job_parts(j)
        many = len(parts) > 1 or parts[0][0] is not None
        for slot, grams, material in parts:
            spool = spool_for(slot)
            if spool is None:
                continue
            where_spool = f"the spool in {slot_label(slot)}" if many else "the spool"
            if grams:
                if grams + MARGIN_G > left[slot]:
                    have = max(left[slot], 0)
                    after = " after the prints before it" if have < (spool.left_g or 0) else ""
                    if grams > have:
                        notes.append(f"Needs about {grams:.0f} g of filament, but only about {have:.0f} g will be left on {where_spool}{after}.")
                    else:
                        notes.append(f"Needs about {grams:.0f} g of filament and about {have:.0f} g will be left on {where_spool}{after}. It may run out.")
                left[slot] -= grams
            have_material = base_material(spool.material)
            if have_material and material and base_material(material) != have_material:
                notes.append(f"Sliced for {material}, but {spool.material} is loaded" + (f" in {slot_label(slot)}." if many else "."))
        if notes:
            out[j.id] = " ".join(notes)
    return out


def ams_slots(db: Session, machine: Machine, status: dict) -> list[dict]:
    """The printer's AMS slots: what the printer reports in each and the spool loaded there.
    Slots with a spool loaded are listed even while the printer is offline."""
    reported = {int(a["unit"]) * 4 + int(a["slot"]): a for a in status.get("ams") or []}
    trays = set(status.get("ams_trays") or []) | set(reported)
    assigned = slot_spools(db, machine)
    online = status.get("state") not in ("offline", None) and bool(trays)
    out = []
    for i in sorted(trays | set(assigned)):
        rep = reported.get(i) or {}
        spool = assigned.get(i)
        warning = ""
        if spool is not None and online:
            if i in trays and not rep:
                warning = "The AMS reports this slot empty."
            elif rep.get("type") and base_material(rep["type"]) != base_material(spool.material):
                warning = f"The AMS reports {rep['type']} in this slot, not {spool.material}."
        out.append({
            "slot": i, "unit": i // 4, "index": i % 4,
            "type": rep.get("type", ""), "color": rep.get("color", ""), "remaining": rep.get("remaining"),
            "active": status.get("ams_active") == i,
            "spool": spool_out(db, spool),
            "warning": warning,
        })
    return out
