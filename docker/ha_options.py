"""Turn a Home Assistant add-on's options.json into shell exports for the entrypoint.

Prints `export NAME='value'` lines. Values are quoted for the shell, and folders are kept
inside the add-on's /share and /media maps. The Supervisor sets TZ itself.
"""

import json
import shlex
import sys
from pathlib import PurePosixPath

ALLOWED_ROOTS = ("/share", "/media")


def folder(value: str, default: str) -> str:
    path = PurePosixPath(str(value or default))
    if not path.is_absolute() or ".." in path.parts or not any(
        str(path) == root or str(path).startswith(root + "/") for root in ALLOWED_ROOTS
    ):
        print(f"Ignoring folder {str(path)[:200]!r}: use a folder under /share or /media", file=sys.stderr)
        return default
    return str(path)


def main() -> None:
    with open(sys.argv[1]) as f:
        options = json.load(f)
    env = {
        "VAULT_DATA": "/data/vault",
        "VAULT_LIBRARY": folder(options.get("library_folder"), "/share/3dvault/library"),
        "VAULT_INBOX": folder(options.get("inbox_folder"), "/share/3dvault/inbox"),
        "VAULT_TRASH_DAYS": str(int(options.get("trash_days", 30))),
        "VAULT_INBOX_POLL": str(int(options.get("inbox_poll_seconds", 30))),
        "VAULT_COOKIE_SECURE": "true" if options.get("secure_cookies") else "false",
        "VAULT_PORT": "8000",
    }
    for name, value in env.items():
        print(f"export {name}={shlex.quote(value)}")


if __name__ == "__main__":
    main()
