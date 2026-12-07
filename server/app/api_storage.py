"""The Storage page: keep the library on a plugged-in drive, or move it back. See storage.py."""

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import storage
from .auth import current_user, require_admin
from .config import settings
from .models import User

router = APIRouter(prefix="/api/v1", tags=["storage"])


@router.get("/storage")
def storage_status(user: User = Depends(current_user)):
    """Where the library is and whether it can be used. Everyone sees it, for the banner shown
    while the drive is unplugged."""
    out = storage.summary()
    if user.role != "admin":
        out = {k: out[k] for k in ("available", "on_drive", "label", "online", "moving")}
    return out


@router.get("/storage/drives")
def storage_drives(admin: User = Depends(require_admin)):
    if not storage.available():
        raise HTTPException(404, "Drives can only be chosen in the Home Assistant add-on")
    return [asdict(d) for d in storage.drives()]


class MoveIn(BaseModel):
    # A drive's mount point from /storage/drives, or "internal".
    target: str


@router.post("/storage/move", status_code=202)
def storage_move(body: MoveIn, admin: User = Depends(require_admin)):
    if not storage.available():
        raise HTTPException(404, "Drives can only be chosen in the Home Assistant add-on")
    try:
        move = storage.start_move(body.target, settings.internal_library_dir, settings.internal_inbox_dir)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return move.out()


@router.post("/storage/forget-drive")
def storage_forget_drive(admin: User = Depends(require_admin)):
    try:
        storage.forget_drive()
    except ValueError as e:
        raise HTTPException(409, str(e))
    settings.ensure_dirs()
    return storage.summary()


@router.post("/storage/delete-old")
def storage_delete_old(admin: User = Depends(require_admin)):
    try:
        freed = storage.delete_old_copy()
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"freed": freed}
