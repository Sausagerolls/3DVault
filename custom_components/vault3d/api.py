"""A small client for the 3DVault server's API."""

from __future__ import annotations

from typing import Any

import aiohttp


class VaultError(Exception):
    """The server couldn't be reached or answered with an error."""


class VaultAuthError(VaultError):
    """The token or password was refused."""


class VaultClient:
    def __init__(self, session: aiohttp.ClientSession, url: str, token: str | None = None) -> None:
        self._session = session
        self.url = url.rstrip("/")
        self.token = token

    async def _request(self, method: str, path: str, json: Any = None, raw: bool = False) -> Any:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            async with self._session.request(
                method, f"{self.url}/api/v1{path}", json=json, headers=headers, timeout=aiohttp.ClientTimeout(total=15)
            ) as r:
                if r.status == 401:
                    raise VaultAuthError("3DVault refused the sign-in")
                if r.status >= 400:
                    try:
                        detail = (await r.json()).get("detail")
                    except Exception:  # noqa: BLE001 - not JSON
                        detail = None
                    raise VaultError(detail if isinstance(detail, str) else f"3DVault answered {r.status}")
                if raw:
                    return await r.read()
                if r.status == 204:
                    return None
                return await r.json()
        except aiohttp.ClientError as e:
            raise VaultError(f"Couldn't reach 3DVault: {e.__class__.__name__}") from e
        except TimeoutError as e:
            raise VaultError("3DVault didn't answer in time") from e

    async def login(self, username: str, password: str, device_name: str) -> str:
        """Sign in and return a token for this device. The password isn't kept."""
        out = await self._request("POST", "/auth/login", {"username": username, "password": password, "device_name": device_name})
        token = (out or {}).get("token")
        if not token:
            raise VaultError("3DVault didn't return a token. Update the 3DVault server.")
        self.token = token
        return token

    async def status(self) -> dict:
        """Server version and id. Needs no sign-in."""
        return await self._request("GET", "/auth/status")

    async def me(self) -> dict:
        return await self._request("GET", "/auth/me")

    async def machines(self) -> list[dict]:
        return await self._request("GET", "/machines")

    async def spools(self) -> list[dict]:
        return await self._request("GET", "/spools")

    async def command(self, machine_id: int, action: str) -> None:
        await self._request("POST", f"/machines/{machine_id}/{action}")

    async def power_off_after(self, machine_id: int, on: bool) -> None:
        await self._request("PUT", f"/machines/{machine_id}/power-off-after", json={"on": on})

    async def set_light(self, machine_id: int, on: bool) -> None:
        await self._request("PUT", f"/machines/{machine_id}/light", json={"on": on})

    async def set_speed(self, machine_id: int, level: int) -> None:
        await self._request("PUT", f"/machines/{machine_id}/speed", json={"level": level})

    async def bed_cleared(self, machine_id: int) -> None:
        await self._request("POST", f"/machines/{machine_id}/bed-cleared")

    async def load_spool(self, machine_id: int, spool_id: int | None) -> None:
        if spool_id is None:
            await self._request("DELETE", f"/machines/{machine_id}/spool")
        else:
            await self._request("PUT", f"/machines/{machine_id}/spool", {"spool_id": spool_id})

    async def printer_frame(self, machine_id: int) -> bytes:
        return await self._request("GET", f"/machines/{machine_id}/camera", raw=True)

    async def camera_frame(self, camera_id: int) -> bytes:
        return await self._request("GET", f"/cameras/{camera_id}/frame", raw=True)
