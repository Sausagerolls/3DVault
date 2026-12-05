"""Announce this 3DVault server on the local network (mDNS / zeroconf), so Home Assistant's
3DVault integration and other clients can find it without typing its address.

The service is "_3dvault._tcp.local." with the server's stable id, so a server that changes
address is still recognised. Turn it off with VAULT_MDNS=false.
"""

import logging
import os
import socket
import uuid

from .db import session_scope
from .models import Setting

log = logging.getLogger("vault.announce")

SERVICE = "_3dvault._tcp.local."
SERVER_ID_SETTING = "server_id"
# Interfaces that other machines on the LAN can't reach.
SKIP_PREFIXES = ("lo", "docker", "br-", "veth", "virbr", "tailscale", "utun", "zt", "wg")


def server_id() -> str:
    """A random id made once per server and kept in its database."""
    with session_scope() as db:
        s = db.get(Setting, SERVER_ID_SETTING)
        if s is None or not s.value:
            s = Setting(key=SERVER_ID_SETTING, value=uuid.uuid4().hex)
            db.merge(s)
        return s.value


def _addresses() -> list[bytes]:
    import ifaddr

    out = []
    for adapter in ifaddr.get_adapters():
        if adapter.nice_name.startswith(SKIP_PREFIXES) or adapter.name.startswith(SKIP_PREFIXES):
            continue
        for ip in adapter.ips:
            if isinstance(ip.ip, str) and not ip.ip.startswith(("127.", "169.254.")):
                out.append(socket.inet_aton(ip.ip))
    return out


class Announcer:
    def __init__(self) -> None:
        self._zc = None
        self._info = None

    async def start(self, port: int, version: str) -> None:
        if os.environ.get("VAULT_MDNS", "true").lower() == "false":
            return
        try:
            from zeroconf import IPVersion
            from zeroconf.asyncio import AsyncServiceInfo, AsyncZeroconf

            addresses = _addresses()
            if not addresses:
                log.info("not announcing on the network: no LAN address found")
                return
            sid = server_id()
            host = socket.gethostname().split(".")[0] or "3dvault"
            name = os.environ.get("VAULT_MDNS_NAME") or f"3DVault on {host}"
            self._info = AsyncServiceInfo(
                SERVICE,
                f"{name}.{SERVICE}",
                addresses=addresses,
                port=port,
                properties={"id": sid, "version": version, "path": "/"},
                server=f"{host}-3dvault.local.",
            )
            self._zc = AsyncZeroconf(ip_version=IPVersion.V4Only)
            await self._zc.async_register_service(self._info, allow_name_change=True)
            log.info("announced on the network as %r", name)
        except Exception as e:  # noqa: BLE001 - discovery is a convenience; the server runs without it
            log.warning("couldn't announce on the network: %s", e)
            self._zc = None

    async def stop(self) -> None:
        if self._zc and self._info:
            try:
                await self._zc.async_unregister_service(self._info)
                await self._zc.async_close()
            except Exception:  # noqa: BLE001
                pass


announcer = Announcer()
