"""Network cameras added to a printer, alongside the printer's own camera."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from .auth import current_user, require_admin
from . import usbcam
from .cameras import HEIGHTS, MAX_FPS, CameraError, Source, check_url, grab, hub
from .db import get_db
from .models import Camera, Machine, User
from .secretbox import seal, unseal

router = APIRouter(prefix="/api/v1", tags=["cameras"])


class CameraIn(BaseModel):
    name: str
    url: str
    username: str = ""
    password: str | None = None  # None keeps the stored value on update
    fps: int = 5
    height: int = 0
    enabled: bool = True


class CameraTestIn(CameraIn):
    camera_id: int | None = None  # lets a test of a saved camera use its stored password


def camera_out(c: Camera) -> dict:
    """What viewers see, as part of the printer."""
    return {"id": c.id, "name": c.name, "fps": c.fps, "height": c.height}


def machine_cameras(db: Session, machine_id: int) -> list[dict]:
    q = db.query(Camera).filter(Camera.machine_id == machine_id, Camera.enabled.is_(True))
    return [camera_out(c) for c in q.order_by(Camera.position, Camera.id)]


def _config_out(c: Camera) -> dict:
    return {
        **camera_out(c),
        "machine_id": c.machine_id,
        "url": c.url,
        "username": c.username,
        "has_password": bool(c.password),
        "enabled": c.enabled,
    }


def _clean(body: CameraIn) -> CameraIn:
    if not body.name.strip():
        raise HTTPException(400, "Name is required")
    try:
        url = check_url(body.url)
    except CameraError as e:
        raise HTTPException(400, str(e))
    if not 1 <= body.fps <= MAX_FPS:
        raise HTTPException(400, f"Frame rate must be between 1 and {MAX_FPS}")
    if body.height not in HEIGHTS:
        raise HTTPException(400, "Unsupported resolution")
    return body.model_copy(update={"name": body.name.strip(), "url": url, "username": body.username.strip()})


def _source(c: Camera) -> Source:
    return Source(c.url, c.username, unseal(c.password), c.fps, c.height)


def _camera(db: Session, camera_id: int) -> Camera:
    c = db.get(Camera, camera_id)
    if c is None:
        raise HTTPException(404)
    return c


@router.get("/machines/{machine_id}/cameras")
def list_cameras(machine_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    q = db.query(Camera).filter(Camera.machine_id == machine_id).order_by(Camera.position, Camera.id)
    return [_config_out(c) for c in q]


@router.post("/machines/{machine_id}/cameras")
def create_camera(machine_id: int, body: CameraIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if db.get(Machine, machine_id) is None:
        raise HTTPException(404)
    body = _clean(body)
    last = db.query(func.max(Camera.position)).filter(Camera.machine_id == machine_id).scalar()
    c = Camera(
        machine_id=machine_id, name=body.name, url=body.url, username=body.username,
        password=seal(body.password or ""), fps=body.fps, height=body.height, enabled=body.enabled,
        position=(last or 0) + 1,
    )
    db.add(c)
    db.commit()
    return _config_out(c)


@router.patch("/cameras/{camera_id}")
def patch_camera(camera_id: int, body: CameraIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    c = _camera(db, camera_id)
    body = _clean(body)
    c.name, c.url, c.username = body.name, body.url, body.username
    c.fps, c.height, c.enabled = body.fps, body.height, body.enabled
    if body.password is not None:
        c.password = seal(body.password)
    db.commit()
    hub.stop(c.id)
    return _config_out(c)


@router.delete("/cameras/{camera_id}", status_code=204)
def delete_camera(camera_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    db.query(Camera).filter(Camera.id == camera_id).delete()
    db.commit()
    hub.stop(camera_id)


@router.get("/cameras/devices")
async def camera_devices(admin: User = Depends(require_admin)):
    """USB cameras plugged into the machine the server runs on."""
    return await asyncio.to_thread(usbcam.list_devices)


@router.post("/cameras/test")
async def test_camera(body: CameraTestIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """One picture from settings that may not be saved yet."""
    body = _clean(body)
    password = body.password
    if password is None:
        stored = db.get(Camera, body.camera_id) if body.camera_id else None
        password = unseal(stored.password) if stored else ""
    src = Source(body.url, body.username, password, body.fps, body.height)
    try:
        if usbcam.is_device(body.url) and body.camera_id:
            # A USB camera opens for one reader at a time, and this one may be on show already.
            frame = await asyncio.to_thread(hub.frame, body.camera_id, src)
        else:
            frame = await asyncio.to_thread(grab, src)
    except CameraError as e:
        raise HTTPException(400, str(e))
    return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/cameras/{camera_id}/frame")
async def camera_frame(camera_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    c = _camera(db, camera_id)
    if not c.enabled:
        raise HTTPException(404, "Camera is turned off")
    src, cid = _source(c), c.id
    db.close()  # don't hold a database connection while waiting on the camera
    try:
        frame = await asyncio.to_thread(hub.frame, cid, src)
    except CameraError as e:
        raise HTTPException(409, str(e))
    return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
