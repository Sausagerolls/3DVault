"""Tell Home Assistant where this 3DVault add-on is, so the 3DVault integration offers to set it up.

Run by the entrypoint under the Supervisor. Sends only the address, port and server id; signing in still
needs a 3DVault account.
"""

import os
import sys
import time

import httpx

SUPERVISOR = "http://supervisor"


def main() -> None:
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return
    headers = {"Authorization": f"Bearer {token}"}
    port = int(os.environ.get("VAULT_PORT", "8000"))
    for attempt in range(10):
        try:
            info = httpx.get(f"{SUPERVISOR}/addons/self/info", headers=headers, timeout=10).json().get("data") or {}
            host = info.get("ip_address") or "127.0.0.1"
            # The server's id, so Home Assistant sees one server however it was found.
            sid = httpx.get(f"http://127.0.0.1:{port}/api/v1/auth/status", timeout=10).json().get("server_id")
            r = httpx.post(
                f"{SUPERVISOR}/discovery",
                headers=headers,
                json={"service": "vault3d", "config": {"host": host, "port": port, "id": sid}},
                timeout=10,
            )
            r.raise_for_status()
            print(f"Announced 3DVault to Home Assistant at {host}:{port}", file=sys.stderr)
            return
        except Exception as e:  # noqa: BLE001 - retried, then logged
            last = e
            time.sleep(min(60, 5 * (attempt + 1)))
    print(f"Couldn't announce 3DVault to Home Assistant: {last}", file=sys.stderr)


if __name__ == "__main__":
    main()
