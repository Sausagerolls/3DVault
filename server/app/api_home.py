"""Home Assistant: the connection, and the switches attached to printers."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from . import homeassistant as ha
from .auth import current_user, require_admin
from .db import get_db
from .models import HomeSwitch, Machine, User

router = APIRouter(prefix="/api/v1", tags=["home assistant"])


def _fail(e: ha.HomeAssistantError):
    raise HTTPException(502, str(e))


@router.get("/home-assistant")
def get_connection(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return ha.settings_out(db)


class ConnectionIn(BaseModel):
    url: str = ""
    token: str | None = None  # None keeps the saved token


@router.put("/home-assistant")
def put_connection(body: ConnectionIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if ha.supervised():
        raise HTTPException(400, "Running as a Home Assistant add-on, so it's connected already")
    try:
        ha.save_settings(db, body.url, body.token)
    except ha.HomeAssistantError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return ha.settings_out(db)


@router.get("/home-assistant/entities")
def list_entities(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Switches, lights, fans and toggles in Home Assistant, to attach to a printer."""
    try:
        return ha.entities(db)
    except ha.HomeAssistantError as e:
        _fail(e)


class SwitchIn(BaseModel):
    entity_id: str
    name: str = ""
    role: str = "other"
    auto_off: bool = False
    auto_off_minutes: int = 10
    position: int | None = None


def _apply(w: HomeSwitch, body: SwitchIn) -> None:
    if not ha.ENTITY.fullmatch(body.entity_id):
        raise HTTPException(400, "Pick a switch, light, fan or toggle from Home Assistant")
    if body.role not in ha.ROLES:
        raise HTTPException(400, "Unknown kind of switch")
    if not 0 <= body.auto_off_minutes <= 24 * 60:
        raise HTTPException(400, "Auto-off delay must be between 0 and 1440 minutes")
    w.entity_id, w.name, w.role = body.entity_id, body.name.strip()[:128], body.role
    w.auto_off, w.auto_off_minutes = body.auto_off, body.auto_off_minutes
    if not w.auto_off:
        w.off_at = None
    if body.position is not None:
        w.position = body.position


def _machine(db: Session, machine_id: int) -> Machine:
    m = db.get(Machine, machine_id)
    if m is None:
        raise HTTPException(404, "Printer not found")
    return m


def _switch(db: Session, switch_id: int) -> HomeSwitch:
    w = db.get(HomeSwitch, switch_id)
    if w is None:
        raise HTTPException(404, "Switch not found")
    return w


@router.get("/machines/{machine_id}/switches")
def list_switches(machine_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return ha.switches_out(db, _machine(db, machine_id))


@router.post("/machines/{machine_id}/switches", status_code=201)
def add_switch(machine_id: int, body: SwitchIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    m = _machine(db, machine_id)
    w = HomeSwitch(machine_id=m.id)
    if body.position is None:
        body.position = db.query(HomeSwitch).filter(HomeSwitch.machine_id == m.id).count()
    _apply(w, body)
    db.add(w)
    db.commit()
    return ha.switches_out(db, m)


@router.patch("/switches/{switch_id}")
def update_switch(switch_id: int, body: SwitchIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    w = _switch(db, switch_id)
    _apply(w, body)
    db.commit()
    return ha.switches_out(db, db.get(Machine, w.machine_id))


@router.delete("/switches/{switch_id}", status_code=204)
def delete_switch(switch_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    db.delete(_switch(db, switch_id))
    db.commit()


class StateIn(BaseModel):
    on: bool
    force: bool = False  # turn a power switch off even while printing


@router.put("/switches/{switch_id}/state")
def set_switch(switch_id: int, body: StateIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    w = _switch(db, switch_id)
    if not body.on and w.role == "power" and not body.force and ha.busy(db, w.machine_id):
        raise HTTPException(409, "The printer is printing. Turning its power off would ruin the print.")
    try:
        ha.set_state(db, w.entity_id, body.on)
    except ha.HomeAssistantError as e:
        _fail(e)
    # Switched by hand, so any auto-off countdown, and "power off after this print", no longer apply.
    w.off_at = None
    if w.role == "power":
        m = db.get(Machine, w.machine_id)
        if m:
            m.power_off_after = False
    db.commit()
    return ha.switches_out(db, db.get(Machine, w.machine_id))


class PowerOffAfterIn(BaseModel):
    on: bool


@router.put("/machines/{machine_id}/power-off-after")
def power_off_after(machine_id: int, body: PowerOffAfterIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Turn the printer's power switches off once the current print ends, even with prints queued."""
    m = db.get(Machine, machine_id)
    if m is None:
        raise HTTPException(404, "Printer not found")
    if body.on:
        if not ha.has_power(db, m.id):
            raise HTTPException(400, "Attach a Home Assistant power switch to this printer first, in Settings > Printers.")
        if not ha.busy(db, m.id):
            raise HTTPException(400, "Nothing is printing on this printer.")
    m.power_off_after = body.on
    if not body.on:
        # A countdown already started for it stops too.
        for w in db.query(HomeSwitch).filter(HomeSwitch.machine_id == m.id, HomeSwitch.role == "power", HomeSwitch.auto_off.is_(False)):
            w.off_at = None
    db.commit()
    return {"power_off_after": m.power_off_after}
