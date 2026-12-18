"""Telling admins when a newer 3DVault is out, the way the Android app does: once a day the server
asks GitHub for the latest release of this repository. Nothing about the server or its library
is sent; GitHub only sees a request from the server's address. It can be turned off in Settings.

The server can't update itself: the Home Assistant add-on updates from Home Assistant, and a
Docker install by pulling the new image. So this only reports what's available.

The OrcaSlicer plugin bundled with the server is offered the same way: the plugin compares its
own version with the one here and can install it from the OrcaSlicer page."""

import asyncio
import json
import logging
import re
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .auth import current_user, require_admin
from .db import get_db, session_scope
from .homeassistant import supervised
from .models import Setting, User

log = logging.getLogger("api")

REPO = "Sausagerolls/3DVault"
RELEASES = f"https://api.github.com/repos/{REPO}/releases/latest"
CHECK_EVERY = 24 * 3600
ENABLED_SETTING = "update_check"  # "off" turns the daily check off
LATEST_SETTING = "update_latest"  # JSON: what the last check found

VERSION_FILES = [Path("/app/addon-config.yaml"), Path(__file__).resolve().parents[2] / "homeassistant" / "3dvault" / "config.yaml"]
PLUGIN_PATHS = [Path("/app/plugins/3dvault.py"), Path(__file__).resolve().parents[2] / "slicer" / "orca" / "3dvault.py"]

router = APIRouter(prefix="/api/v1", tags=["updates"])


def _read_version(text: str, pattern: str) -> str:
    m = re.search(pattern, text, re.M)
    return m.group(1) if m else ""


def current_version() -> str:
    """This server's version, from the add-on's config.yaml, which every release bumps."""
    for path in VERSION_FILES:
        try:
            v = _read_version(path.read_text(encoding="utf-8"), r'^version:\s*"?([0-9][0-9A-Za-z.\-]*)"?\s*$')
        except OSError:
            continue
        if v:
            return v
    return "0.0.0"


def version_key(v: str) -> tuple:
    """Compares like the Android app: numeric parts, and a release is newer than its own beta."""
    v = v.strip().lstrip("v")
    main, _, pre = v.partition("-")
    nums = tuple(int(x) if x.isdigit() else 0 for x in main.split("."))
    nums = nums + (0,) * (4 - len(nums))
    return nums + ((1,) if not pre else (0, pre))


def is_newer(candidate: str, current: str) -> bool:
    try:
        return version_key(candidate) > version_key(current)
    except Exception:
        return False


def plugin_file() -> Path | None:
    for path in PLUGIN_PATHS:
        if path.is_file():
            return path
    return None


def plugin_version(source: str) -> str:
    return _read_version(source, r'^#\s*version\s*=\s*"([^"]+)"')


def _get(db: Session, key: str) -> str:
    row = db.get(Setting, key)
    return row.value if row else ""


def _put(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


def enabled(db: Session) -> bool:
    return _get(db, ENABLED_SETTING) != "off"


def fetch_latest() -> dict:
    """The newest full release on GitHub (betas aren't offered)."""
    with httpx.Client(timeout=15, follow_redirects=True) as client:
        r = client.get(RELEASES, headers={"Accept": "application/vnd.github+json", "User-Agent": "3DVault-server"})
    if r.status_code == 404:
        raise RuntimeError("No releases yet")
    if r.status_code != 200:
        raise RuntimeError(f"GitHub answered {r.status_code}")
    d = r.json()
    return {
        "version": str(d.get("tag_name") or "").lstrip("v"),
        "notes": str(d.get("body") or "").strip()[:4000],
        "url": str(d.get("html_url") or f"https://github.com/{REPO}/releases/latest"),
    }


def check(db: Session) -> dict:
    """Asks GitHub now and keeps the answer. Never raises; a failure is kept as an error."""
    found: dict = {"checked_at": time.time()}
    try:
        found.update(fetch_latest())
    except Exception as e:
        old = _saved(db)
        found.update({k: old[k] for k in ("version", "notes", "url") if old.get(k)})
        found["error"] = f"Couldn't check for updates: {e}"
    _put(db, LATEST_SETTING, json.dumps(found))
    db.commit()
    return found


def _saved(db: Session) -> dict:
    try:
        d = json.loads(_get(db, LATEST_SETTING) or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def status(db: Session) -> dict:
    saved = _saved(db)
    current = current_version()
    latest = saved.get("version") or ""
    return {
        "current": current,
        "latest": latest,
        "available": bool(latest) and is_newer(latest, current),
        "notes": saved.get("notes") or "",
        "url": saved.get("url") or f"https://github.com/{REPO}/releases/latest",
        "checked_at": saved.get("checked_at"),
        "error": saved.get("error") or "",
        "enabled": enabled(db),
        "install": "addon" if supervised() else "docker",
    }


def _due(db: Session) -> bool:
    if not enabled(db):
        return False
    last = _saved(db).get("checked_at") or 0
    return time.time() - float(last) >= CHECK_EVERY


async def run_daily(first_delay: float = 60) -> None:
    """The daily check, for the server's lifetime."""
    await asyncio.sleep(first_delay)
    while True:
        try:
            def once():
                with session_scope() as db:
                    if _due(db):
                        found = check(db)
                        if found.get("error"):
                            log.info("%s", found["error"])
                        elif is_newer(found.get("version", ""), current_version()):
                            log.info("3DVault %s is available (this is %s)", found["version"], current_version())

            await asyncio.to_thread(once)
        except Exception:
            log.exception("update check failed")
        await asyncio.sleep(3600)


@router.get("/updates")
def get_updates(db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = status(db)
    if user.role != "admin":
        # Everyone may see the version; only admins can act on an update.
        return {"current": s["current"]}
    return s


@router.post("/updates/check")
def check_now(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    check(db)
    return status(db)


@router.put("/updates/settings")
def update_settings(body: dict, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if "enabled" in body:
        _put(db, ENABLED_SETTING, "" if body["enabled"] else "off")
        db.commit()
    return status(db)


@router.get("/orca-plugin/info")
def orca_plugin_info(user: User = Depends(current_user)):
    """The version of the OrcaSlicer plugin this server carries, for the plugin's update check."""
    path = plugin_file()
    if path is None:
        raise HTTPException(404, "The OrcaSlicer plugin isn't included with this server.")
    return {"version": plugin_version(path.read_text(encoding="utf-8"))}


@router.get("/orca-plugin/source")
def orca_plugin_source(user: User = Depends(current_user)):
    """The plugin itself as JSON, so the plugin can update itself with its usual API call."""
    path = plugin_file()
    if path is None:
        raise HTTPException(404, "The OrcaSlicer plugin isn't included with this server.")
    source = path.read_text(encoding="utf-8")
    return {"version": plugin_version(source), "source": source}
