"""Talks to Home Assistant to read and flip the switches attached to printers.

Run as a Home Assistant add-on, 3DVault reaches Home Assistant through the Supervisor with the
token it is given (SUPERVISOR_TOKEN), so nothing needs setting up. Elsewhere an admin enters
Home Assistant's address and a long-lived access token, kept encrypted (see secretbox.py).

Only entities an admin attached to a printer can be changed, and only on or off.
"""

import logging
import os
import re
import threading
import time
from datetime import timedelta

import httpx
from sqlalchemy.orm import Session

from .models import HomeSwitch, Machine, PrintJob, Setting, utcnow
from .secretbox import seal, unseal

log = logging.getLogger("vault.homeassistant")

DOMAINS = ("switch", "light", "fan", "input_boolean")
ROLES = ("power", "light", "fan", "other")
ENTITY = re.compile(r"(switch|light|fan|input_boolean)\.[a-z0-9_]+")
URL_SETTING, TOKEN_SETTING = "ha_url", "ha_token"
SUPERVISOR_URL = "http://supervisor/core/api"
STATE_TTL = 5  # seconds a fetch of all states is reused for
# Auto-off waits for the nozzle to cool below this, when the printer reports it.
COOL_NOZZLE_C = 60
BUSY = ("uploading", "printing", "paused")


class HomeAssistantError(Exception):
    pass


def supervised() -> bool:
    return bool(os.environ.get("SUPERVISOR_TOKEN"))


def _connection(db: Session) -> tuple[str, str]:
    if supervised():
        return SUPERVISOR_URL, os.environ["SUPERVISOR_TOKEN"]
    url = (db.get(Setting, URL_SETTING) or Setting(value="")).value.rstrip("/")
    token = unseal((db.get(Setting, TOKEN_SETTING) or Setting(value="")).value)
    return (url + "/api" if url else ""), token


def configured(db: Session) -> bool:
    url, token = _connection(db)
    return bool(url and token)


def settings_out(db: Session) -> dict:
    url = (db.get(Setting, URL_SETTING) or Setting(value="")).value
    return {
        "mode": "addon" if supervised() else "manual",
        "url": "" if supervised() else url,
        "has_token": supervised() or bool((db.get(Setting, TOKEN_SETTING) or Setting(value="")).value),
        "configured": configured(db),
    }


def save_settings(db: Session, url: str, token: str | None) -> None:
    url = url.strip().rstrip("/")
    if not url and (token or "").strip():
        raise HomeAssistantError("Enter Home Assistant's address as well, such as http://homeassistant.local:8123")
    if url and not re.fullmatch(r"https?://[^\s/]+(/[^\s]*)?", url):
        raise HomeAssistantError("Enter Home Assistant's address, such as http://homeassistant.local:8123")
    db.merge(Setting(key=URL_SETTING, value=url))
    if token is not None:
        db.merge(Setting(key=TOKEN_SETTING, value=seal(token.strip())))
    _cache.clear()


def _request(db: Session, method: str, path: str, json: dict | None = None, timeout: float = 8):
    url, token = _connection(db)
    if not (url and token):
        raise HomeAssistantError("Home Assistant isn't set up. An admin can connect it in Settings > Printers.")
    try:
        r = httpx.request(method, url + path, json=json, headers={"Authorization": f"Bearer {token}"}, timeout=timeout)
    except httpx.HTTPError as e:
        raise HomeAssistantError(f"Couldn't reach Home Assistant: {e.__class__.__name__}") from e
    if r.status_code == 401:
        raise HomeAssistantError("Home Assistant refused the access token")
    if r.status_code >= 400:
        raise HomeAssistantError(f"Home Assistant answered {r.status_code}")
    return r.json() if r.content else None


# All states, fetched in one request and reused for a few seconds, since every printer list
# refresh asks for them.
_cache: dict = {}
_cache_lock = threading.Lock()


def states(db: Session) -> dict[str, dict]:
    with _cache_lock:
        if _cache.get("at", 0) > time.monotonic() - STATE_TTL:
            if "error" in _cache:
                raise HomeAssistantError(_cache["error"])
            return _cache["states"]
    try:
        data = _request(db, "GET", "/states", timeout=3)
        found = {s["entity_id"]: s for s in data or [] if isinstance(s, dict) and "entity_id" in s}
        with _cache_lock:
            _cache.clear()
            _cache.update(at=time.monotonic(), states=found)
        return found
    except HomeAssistantError as e:
        with _cache_lock:
            _cache.clear()
            _cache.update(at=time.monotonic(), error=str(e))
        raise


def entities(db: Session) -> list[dict]:
    """Entities that can be attached to a printer, for the admin's picker."""
    out = []
    for eid, s in states(db).items():
        if ENTITY.fullmatch(eid):
            out.append({"entity_id": eid, "name": (s.get("attributes") or {}).get("friendly_name") or eid, "state": s.get("state")})
    return sorted(out, key=lambda e: (e["entity_id"].split(".")[0], e["name"].lower()))


def set_state(db: Session, entity_id: str, on: bool) -> None:
    if not ENTITY.fullmatch(entity_id):
        raise HomeAssistantError("Only switches, lights, fans and toggles can be changed")
    domain = entity_id.split(".")[0]
    _request(db, "POST", f"/services/{domain}/{'turn_on' if on else 'turn_off'}", {"entity_id": entity_id})
    with _cache_lock:
        _cache.clear()


def switches_out(db: Session, machine: Machine) -> list[dict]:
    rows = db.query(HomeSwitch).filter(HomeSwitch.machine_id == machine.id).order_by(HomeSwitch.position, HomeSwitch.id).all()
    if not rows:
        return []
    error, found = "", {}
    try:
        found = states(db)
    except HomeAssistantError as e:
        error = str(e)
    out = []
    for w in rows:
        s = found.get(w.entity_id)
        state = s.get("state") if s else None
        out.append(
            {
                "id": w.id,
                "entity_id": w.entity_id,
                "name": w.name or ((s or {}).get("attributes") or {}).get("friendly_name") or w.entity_id,
                "role": w.role,
                "auto_off": w.auto_off,
                "auto_off_minutes": w.auto_off_minutes,
                "off_at": w.off_at.replace(microsecond=0, tzinfo=None).isoformat() + "Z" if w.off_at else None,
                # True or False, or None when the state isn't known (unavailable, or HA unreachable).
                "on": True if state == "on" else False if state == "off" else None,
                "error": error or ("" if s else "Not found in Home Assistant"),
            }
        )
    return out


def busy(db: Session, machine_id: int) -> bool:
    return db.query(PrintJob).filter(PrintJob.machine_id == machine_id, PrintJob.state.in_(BUSY)).count() > 0


# ---------------------------------------------------------------- auto-off


def has_power(db: Session, machine_id: int) -> bool:
    return db.query(HomeSwitch).filter(HomeSwitch.machine_id == machine_id, HomeSwitch.role == "power").count() > 0


def print_ended(db: Session, machine: Machine) -> None:
    """Start the auto-off countdown on the printer's switches that have it.

    "Power off after this print" turns the power switches off as soon as the nozzle has cooled.
    """
    for w in db.query(HomeSwitch).filter(HomeSwitch.machine_id == machine.id):
        if machine.power_off_after and w.role == "power":
            w.off_at = utcnow()
        elif w.auto_off:
            w.off_at = utcnow() + timedelta(minutes=max(0, w.auto_off_minutes))


def run_auto_off(db: Session, nozzle_of) -> None:
    """Turn off switches whose countdown has passed. Called from the print manager's loop.

    A new print cancels the countdown. Once it has passed, the switch waits for the nozzle to
    cool, when the printer reports its temperature.
    """
    due = db.query(HomeSwitch).filter(HomeSwitch.off_at.isnot(None)).all()
    for w in due:
        machine = db.get(Machine, w.machine_id)
        forced = bool(machine and machine.power_off_after and w.role == "power")
        if busy(db, w.machine_id):
            # A new print started, so the countdown, and "power off after this print", no longer apply.
            w.off_at = None
            if forced:
                machine.power_off_after = False
            continue
        if w.off_at > utcnow():
            continue
        # Prints waiting for the bed to be cleared would fail to send to a printer that's off,
        # unless the user asked for it to be turned off regardless.
        if not forced and db.query(PrintJob).filter(PrintJob.machine_id == w.machine_id, PrintJob.state == "queued").count():
            continue
        nozzle = nozzle_of(w.machine_id)
        if nozzle is not None and nozzle >= COOL_NOZZLE_C:
            continue
        try:
            set_state(db, w.entity_id, False)
            log.info("turned off %s for printer %s after its print", w.entity_id, w.machine_id)
            w.off_at = None
            if forced:
                machine.power_off_after = False
        except HomeAssistantError as e:
            # Tried again next cycle; give up after an hour so it doesn't retry forever.
            if w.off_at < utcnow() - timedelta(hours=1):
                log.warning("gave up turning off %s: %s", w.entity_id, e)
                w.off_at = None
                if forced:
                    machine.power_off_after = False
