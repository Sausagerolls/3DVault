"""The spool library, and loading a spool on a printer."""

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .auth import current_user, require_admin
from .db import get_db
from .models import Machine, Setting, Spool, User, utcnow
from . import spools, spoolpresets

router = APIRouter(prefix="/api/v1", tags=["spools"])


class SpoolIn(BaseModel):
    brand: str = ""
    material: str = "PLA"
    name: str = ""
    nickname: str = ""
    colour: str = ""
    diameter: float = 1.75
    weight_g: float = 1000
    left_g: float | None = None  # None: a new spool starts full; on update, keeps what's left
    empty_weight_g: float = 0
    price: float = 0
    notes: str = ""
    finished: bool | None = None  # true once used up or put away for good


def _apply(s: Spool, body: SpoolIn, new: bool) -> None:
    if not body.material.strip():
        raise HTTPException(400, "Enter the material, such as PLA")
    if body.diameter not in spools.DIAMETERS:
        raise HTTPException(400, "Filament diameter must be 1.75 or 2.85 mm")
    if not 0 < body.weight_g <= 20000:
        raise HTTPException(400, "Enter how much filament a full spool holds, in grams")
    if body.left_g is not None and not 0 <= body.left_g <= body.weight_g:
        raise HTTPException(400, "What's left can't be more than a full spool holds")
    if body.price < 0 or body.empty_weight_g < 0:
        raise HTTPException(400, "Price and spool weight can't be negative")
    colour = body.colour.strip()
    if colour and not re.fullmatch(r"#?[0-9a-fA-F]{6}([0-9a-fA-F]{2})?", colour):
        raise HTTPException(400, "Colour must be a hex colour such as #1E90FF")
    s.brand, s.material, s.name = body.brand.strip()[:128], body.material.strip()[:64], body.name.strip()[:128]
    s.nickname = body.nickname.strip()[:64]
    s.colour = ("#" + colour.lstrip("#").upper()) if colour else ""
    s.diameter, s.weight_g = body.diameter, body.weight_g
    s.empty_weight_g, s.price, s.notes = body.empty_weight_g, round(body.price, 2), body.notes
    if body.left_g is not None:
        s.left_g = body.left_g
    elif new:
        s.left_g = body.weight_g
    s.left_g = min(s.left_g, s.weight_g)


def _spool(db: Session, spool_id: int) -> Spool:
    s = db.get(Spool, spool_id)
    if s is None:
        raise HTTPException(404, "Spool not found")
    return s


@router.get("/spools")
def list_spools(finished: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Spools in the library: those in use, or with finished=true the used-up ones too."""
    q = db.query(Spool)
    if not finished:
        q = q.filter(Spool.finished_at.is_(None))
    return spools.spools_out(db, q.order_by(Spool.finished_at.isnot(None), Spool.brand, Spool.material, Spool.name, Spool.id).all())


@router.post("/spools", status_code=201)
def create_spool(body: SpoolIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = Spool()
    _apply(s, body, new=True)
    db.add(s)
    db.commit()
    spoolpresets.sync_quietly(db)
    return spools.spool_out(db, s)


@router.patch("/spools/{spool_id}")
def update_spool(spool_id: int, body: SpoolIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = _spool(db, spool_id)
    if body.left_g is not None:
        # What's left is entered as it is now, part way through any print running on it.
        spools.settle(db, s)
    _apply(s, body, new=False)
    if body.finished is not None:
        s.finished_at = utcnow() if body.finished else None
        if body.finished:
            spools.unload_everywhere(db, s)
    db.commit()
    spoolpresets.sync_quietly(db)
    return spools.spool_out(db, s)


@router.delete("/spools/{spool_id}", status_code=204)
def delete_spool(spool_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Remove a spool from the library. Prints keep the filament and cost they recorded."""
    s = _spool(db, spool_id)
    spools.unload_everywhere(db, s)
    db.delete(s)
    db.commit()
    spoolpresets.sync_quietly(db)


class LoadIn(BaseModel):
    spool_id: int
    # An AMS slot (unit * 4 + slot), or None for the printer's own holder (the external spool).
    slot: int | None = None


def _check_slot(slot: int | None) -> None:
    if slot is not None and not 0 <= slot < 64:
        raise HTTPException(400, "No such AMS slot")


@router.put("/machines/{machine_id}/spool")
def load_spool(machine_id: int, body: LoadIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Load a spool from the library on a printer, in its own holder or an AMS slot. A spool
    can only be in one place, so it comes out of any other."""
    from .api_print import _machine, _machine_out

    _check_slot(body.slot)
    m = _machine(db, machine_id)
    s = _spool(db, body.spool_id)
    pos = spools.position(db, s)
    if pos is not None and (pos[0].id, pos[1]) != (m.id, body.slot):
        spools.change_spool(db, pos[0], None, pos[1])
    spools.change_spool(db, m, s.id, body.slot)
    was_finished = s.finished_at is not None
    s.finished_at = None
    db.commit()
    if was_finished:
        spoolpresets.sync_quietly(db)
    return _machine_out(db, m)


@router.delete("/machines/{machine_id}/spool")
def unload_spool(machine_id: int, slot: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Take the spool out of a printer's holder, or out of an AMS slot. It stays in the library."""
    from .api_print import _machine, _machine_out

    _check_slot(slot)
    m = _machine(db, machine_id)
    spools.change_spool(db, m, None, slot)
    db.commit()
    return _machine_out(db, m)


@router.get("/spool-settings")
def get_spool_settings(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return {"currency": spools.currency(db)}


class SpoolSettingsIn(BaseModel):
    currency: str


@router.put("/spool-settings")
def put_spool_settings(body: SpoolSettingsIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    code = body.currency.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", code):
        raise HTTPException(400, "Use a three-letter currency code, such as GBP, EUR or USD")
    db.merge(Setting(key=spools.CURRENCY_SETTING, value=code))
    db.commit()
    return {"currency": code}
