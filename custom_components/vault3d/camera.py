"""Printer cameras, through 3DVault.

3DVault shares one connection to each camera between everyone watching, so watching here
doesn't take the printer's only camera stream away from the apps.
"""

from __future__ import annotations

import asyncio

from aiohttp import web

from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import VaultConfigEntry
from .api import VaultError
from .entity import VaultEntity

STREAM_FPS = 2


async def async_setup_entry(hass: HomeAssistant, entry: VaultConfigEntry, add: AddEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known: set[str] = set()

    def discover() -> None:
        new: list[Camera] = []
        for mid, m in coordinator.data.machines.items():
            if m.get("has_camera") and f"p{mid}" not in known:
                known.add(f"p{mid}")
                new.append(VaultCamera(coordinator, mid, None, None))
            for c in m.get("cameras") or []:
                if f"c{c['id']}" not in known:
                    known.add(f"c{c['id']}")
                    new.append(VaultCamera(coordinator, mid, c["id"], c.get("name")))
        if new:
            add(new)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class VaultCamera(VaultEntity, Camera):
    def __init__(self, coordinator, machine_id: int, camera_id: int | None, name: str | None) -> None:
        VaultEntity.__init__(self, coordinator, machine_id, "camera" if camera_id is None else f"camera_{camera_id}")
        Camera.__init__(self)
        self.camera_id = camera_id
        if camera_id is None:
            self._attr_translation_key = "printer_camera"
        else:
            self._attr_name = name or f"Camera {camera_id}"
        self._attr_frame_interval = 1 / STREAM_FPS

    @property
    def extra_state_attributes(self) -> dict:
        return {"machine_id": self.machine_id, "camera_id": self.camera_id}

    async def _frame(self) -> bytes | None:
        try:
            if self.camera_id is None:
                return await self.coordinator.client.printer_frame(self.machine_id)
            return await self.coordinator.client.camera_frame(self.camera_id)
        except VaultError:
            return None

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        return await self._frame()

    async def handle_async_mjpeg_stream(self, request: web.Request) -> web.StreamResponse:
        """A live view as MJPEG, made from frames at a few per second."""
        response = web.StreamResponse()
        response.content_type = "multipart/x-mixed-replace;boundary=frame"
        await response.prepare(request)
        try:
            while True:
                frame = await self._frame()
                if frame:
                    await response.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(frame) + frame + b"\r\n")
                await asyncio.sleep(1 / STREAM_FPS)
        except (ConnectionResetError, asyncio.CancelledError):
            pass
        return response
