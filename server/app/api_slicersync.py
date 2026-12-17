"""Shares OrcaSlicer user presets between OrcaSlicers through 3DVault.

The OrcaSlicer plugin sends the presets made or changed in one OrcaSlicer, and brings in the
ones changed elsewhere. Each preset is the JSON file OrcaSlicer keeps it in, with the base_id
from its .info file. A deleted preset stays as a tombstone so other OrcaSlicers remove it too.
"""

import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import slicer
from .auth import current_user
from .db import get_db, session_scope
from .models import SlicerPreset, User

router = APIRouter(prefix="/api/v1/slicer-sync", tags=["slicer sync"])

KINDS = ("machine", "process", "filament")
MAX_BYTES = 2 * 1024 * 1024


def preset_hash(content: dict) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _check(kind: str, name: str) -> None:
    if kind not in KINDS:
        raise HTTPException(400, f"Preset kind must be one of {', '.join(KINDS)}")
    if not name.strip() or len(name) > 256 or any(c in name for c in '/\\\0') or name.startswith("."):
        raise HTTPException(400, "Invalid preset name")


def _write_file(p: SlicerPreset) -> None:
    """Keep the slicer's copy of a shared preset in step, so server slicing can use it."""
    path = slicer.shared_dir() / p.kind / slicer.preset_filename(p.name)
    if p.deleted or not p.content:
        path.unlink(missing_ok=True)
    else:
        data = json.loads(p.content)
        data.update(name=p.name, type=p.kind)
        data.setdefault("instantiation", "true")
        data.setdefault("from", "User")
        path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    slicer.profiles.invalidate()


def write_all() -> None:
    """Write every shared preset out for the slicer, at startup."""
    try:
        d = slicer.shared_dir()
        with session_scope() as db:
            rows = db.query(SlicerPreset).all()
            keep = set()
            for p in rows:
                if not p.deleted and p.content:
                    keep.add((p.kind, slicer.preset_filename(p.name)))
                    _write_file(p)
        for t in slicer.TYPES:
            for f in (d / t).glob("*.json"):
                if (t, f.name) not in keep:
                    f.unlink(missing_ok=True)
        slicer.profiles.invalidate()
    except Exception:
        import logging
        logging.getLogger("vault").exception("couldn't write the shared slicer presets")


def _inherits(p: SlicerPreset) -> str:
    if p.deleted or not p.content:
        return ""
    try:
        return str(json.loads(p.content).get("inherits") or "")
    except ValueError:
        return ""


def _out(p: SlicerPreset, content: bool = False) -> dict:
    out = {
        "kind": p.kind,
        "name": p.name,
        "hash": p.hash,
        "base_id": p.base_id,
        "deleted": p.deleted,
        "updated_at": p.updated_at.replace(tzinfo=timezone.utc).timestamp(),
        "updated_by": p.updated_by,
        "inherits": _inherits(p),
    }
    if content:
        out["content"] = json.loads(p.content) if p.content and not p.deleted else None
    return out


@router.get("/presets")
def list_presets(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [_out(p) for p in db.query(SlicerPreset).order_by(SlicerPreset.kind, SlicerPreset.name)]


@router.get("/presets/{kind}/{name}")
def get_preset(kind: str, name: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    _check(kind, name)
    p = db.query(SlicerPreset).filter_by(kind=kind, name=name).first()
    if p is None:
        raise HTTPException(404, "No such preset")
    return _out(p, content=True)


class PresetIn(BaseModel):
    content: dict
    base_id: str = ""
    # Where it came from, such as the computer's name, to show in 3DVault.
    source: str = ""
    # When it was last edited there (Unix time), so the newer edit wins over a later upload.
    edited_at: float | None = None


@router.put("/presets/{kind}/{name}")
def put_preset(kind: str, name: str, body: PresetIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    _check(kind, name)
    text = json.dumps(body.content, indent=4, sort_keys=True)
    if len(text) > MAX_BYTES:
        raise HTTPException(413, "That preset is too big")
    p = db.query(SlicerPreset).filter_by(kind=kind, name=name).first()
    if p is None:
        p = SlicerPreset(kind=kind, name=name)
        db.add(p)
    h = preset_hash(body.content)
    if p.hash != h or p.deleted or p.base_id != body.base_id.strip()[:64]:
        p.content, p.hash, p.deleted = text, h, False
        p.base_id = body.base_id.strip()[:64]
        now = datetime.now(timezone.utc)
        edited = datetime.fromtimestamp(body.edited_at, timezone.utc) if body.edited_at else now
        p.updated_at = min(edited, now).replace(tzinfo=None)
        p.updated_by = (body.source.strip() or user.username)[:128]
    db.commit()
    _write_file(p)
    return _out(p)


@router.delete("/presets/{kind}/{name}")
def delete_preset(kind: str, name: str, source: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    _check(kind, name)
    p = db.query(SlicerPreset).filter_by(kind=kind, name=name).first()
    if p is not None and not p.deleted:
        p.deleted, p.content, p.hash = True, "", ""
        p.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        p.updated_by = (source.strip() or user.username)[:128]
        db.commit()
        _write_file(p)
    return Response(status_code=204)
