"""OrcaSlicer filament presets made from the spool library.

Each kind of spool in the library (the same brand, material, name and colour) gets a shared
filament preset called "3DVault <brand> <material> <name>", based on the closest filament in
OrcaSlicer's own library, with the spool's colour, brand, price and diameter. They are ordinary
shared presets, so the OrcaSlicer plugin brings them into every OrcaSlicer, and slicing in
3DVault can use them. How much is left on each spool stays in 3DVault.

Settings changed on one of these presets in OrcaSlicer, such as temperatures, are kept; only the
spool's own details are written over when the library changes. A preset someone deletes in
OrcaSlicer stays deleted. One whose spools are all used up or removed is deleted here.
"""

import json
import logging
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from . import slicer
from .models import SlicerPreset, Spool

PREFIX = "3DVault "
SOURCE = "3DVault spools"
log = logging.getLogger("vault")


def _clean(text) -> str:
    return " ".join(str(text or "").split())


def _key(s: Spool) -> tuple:
    return (_clean(s.brand).lower(), _clean(s.material).lower(), _clean(s.name).lower(), (s.colour or "").upper(), round(s.diameter or 1.75, 2))


def _title(s: Spool) -> str:
    return " ".join(p for p in (_clean(s.brand), _clean(s.material), _clean(s.name)) if p) or "Filament"


def plan(spools: list[Spool]) -> dict[str, list[Spool]]:
    """Preset name -> the spools it stands for. The colour is added when two kinds share a title."""
    groups: dict[tuple, list[Spool]] = {}
    for s in spools:
        if s.finished_at is None:
            groups.setdefault(_key(s), []).append(s)
    by_title: dict[str, list[tuple]] = {}
    for k, ss in groups.items():
        by_title.setdefault(_title(ss[0]).lower(), []).append(k)
    out: dict[str, list[Spool]] = {}
    for k, ss in sorted(groups.items()):
        title = _title(ss[0])
        clash = len(by_title[title.lower()]) > 1
        if clash and ss[0].colour:
            title += f" {ss[0].colour.upper()}"
        if clash and round(ss[0].diameter or 1.75, 2) != 1.75:
            title += f" {ss[0].diameter:g}mm"
        name = (PREFIX + title)[:200].replace("/", "-").replace("\\", "-")
        n, i = name, 2
        while n in out:
            n, i = f"{name} ({i})", i + 1
        out[n] = ss
    return out


def preset_names(spools: list[Spool], db: Session | None = None) -> dict[int, str]:
    """Spool id -> the name of its filament preset. With db, only presets that exist (not
    deleted in OrcaSlicer)."""
    names = {s.id: name for name, ss in plan(spools).items() for s in ss}
    if db is not None and names:
        live = {n for (n,) in db.query(SlicerPreset.name).filter(SlicerPreset.kind == "filament", SlicerPreset.deleted.is_(False), SlicerPreset.name.in_(set(names.values())))}
        names = {k: v for k, v in names.items() if v in live}
    return names


def _system_filaments() -> dict[str, str]:
    """OrcaSlicer's own library filaments, "generic pla" -> "Generic PLA @System"."""
    try:
        names = [n for (t, n) in slicer.profiles.entries() if t == "filament" and n.endswith(" @System")]
    except Exception:
        names = []
    return {n[: -len(" @System")].lower(): n for n in names}


def base_preset(s: Spool, library: dict[str, str] | None = None) -> str:
    """The closest filament in OrcaSlicer's library: the brand's own, else a generic one."""
    lib = _system_filaments() if library is None else library
    brand, material, name = _clean(s.brand), _clean(s.material) or "PLA", _clean(s.name)
    plain = re.split(r"[\s+]", material)[0] or "PLA"
    tries = [f"{brand} {material} {name}", f"{brand} {material} {name.split(' ')[0] if name else ''}", f"{brand} {material}",
             f"Generic {material}", f"Generic {plain}", "Generic PLA"]
    for t in tries:
        hit = lib.get(_clean(t).lower())
        if hit:
            return hit
    # No library to look in (slicing isn't set up here): OrcaSlicer has these generic ones.
    return f"Generic {plain if plain.upper() in ('PLA', 'PETG', 'ABS', 'ASA', 'TPU', 'PC', 'PA') else 'PLA'} @System"


def own_settings(name: str, spools: list[Spool], base: str) -> dict:
    """The settings the spool library decides; everything else comes from the base preset.
    The newest spool of the kind gives the price."""
    s = max(spools, key=lambda x: x.id or 0)
    out: dict = {
        "type": "filament",
        "name": name,
        "inherits": base,
        "from": "User",
        "instantiation": "true",
        "filament_settings_id": [name],
    }
    if s.colour:
        out["filament_colour"] = [s.colour.upper()[:7]]
    if _clean(s.brand):
        out["filament_vendor"] = [_clean(s.brand)]
    if s.price and s.weight_g:
        out["filament_cost"] = [f"{s.price / (s.weight_g / 1000):.2f}"]
    if round(s.diameter or 1.75, 2) != 1.75:
        out["filament_diameter"] = [f"{s.diameter:g}"]
    return out


# OrcaSlicer won't load a user preset without a version; used when no shared preset has one.
DEFAULT_VERSION = "2.0.0.0"


def _orca_version(db: Session) -> str:
    """The version the shared presets from OrcaSlicer carry, so ours look the same age."""
    rows = db.query(SlicerPreset.content).filter(SlicerPreset.deleted == False, ~SlicerPreset.name.like(PREFIX + "%"))  # noqa: E712
    best = None
    for (content,) in rows:
        try:
            v = json.loads(content or "{}").get("version")
        except ValueError:
            continue
        if isinstance(v, str) and re.fullmatch(r"\d+(\.\d+){1,3}", v):
            key = tuple(int(x) for x in v.split("."))
            if best is None or key > best[0]:
                best = (key, v)
    return best[1] if best else DEFAULT_VERSION


def sync(db: Session) -> list[str]:
    """Bring the "3DVault ..." filament presets in line with the spool library. Returns the
    names changed. Commits."""
    from .api_slicersync import _write_file, preset_hash

    wanted = plan(db.query(Spool).all())
    library = _system_filaments()
    version = _orca_version(db)
    rows = {p.name: p for p in db.query(SlicerPreset).filter(SlicerPreset.kind == "filament", SlicerPreset.name.like(PREFIX + "%"))}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    changed: list[SlicerPreset] = []
    for name, spools in wanted.items():
        p = rows.get(name)
        if p is not None and p.deleted and p.updated_by != SOURCE:
            continue  # deleted in OrcaSlicer: leave it deleted
        current = {}
        if p is not None and not p.deleted and p.content:
            try:
                current = json.loads(p.content)
            except ValueError:
                current = {}
        content = {**current, **own_settings(name, spools, current.get("inherits") or base_preset(spools[0], library))}
        content.setdefault("version", version)
        h = preset_hash(content)
        if p is None:
            p = SlicerPreset(kind="filament", name=name, base_id="")
            db.add(p)
        if p.hash != h or p.deleted:
            p.content, p.hash, p.deleted = json.dumps(content, indent=4, sort_keys=True), h, False
            p.updated_at, p.updated_by = now, SOURCE
            changed.append(p)
    # The "3DVault " names belong to the spool library: drop the ones it no longer has.
    for name, p in rows.items():
        if name not in wanted and not p.deleted:
            p.deleted, p.content, p.hash = True, "", ""
            p.updated_at, p.updated_by = now, SOURCE
            changed.append(p)
    db.commit()
    for p in changed:
        _write_file(p)
    return [p.name for p in changed]


def sync_quietly(db: Session) -> None:
    try:
        sync(db)
    except Exception:
        log.exception("couldn't update the filament presets made from the spool library")
        db.rollback()
