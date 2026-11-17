"""What Bambu Lab printer error codes mean.

Bambu publishes the descriptions its apps show for print errors and HMS (health) codes. The text
is Bambu's, so it isn't kept in this repository: the server downloads the list from Bambu when it
first needs it, keeps a copy in the data folder and refreshes it weekly. Only the list is fetched;
nothing about the printers is sent.
"""

import json
import re
import logging
import threading
import time
import urllib.request

from .config import settings

log = logging.getLogger("vault.print")

SOURCE = "https://e.bambulab.com/query.php?lang=en"
REFRESH_SECONDS = 7 * 24 * 3600
RETRY_SECONDS = 3600

_lock = threading.Lock()
_tables: dict[str, dict[str, str]] = {}
_loaded = False
_fetching = False
_last_try = 0.0


def _cache_path():
    return settings.data_dir / "bambu_error_codes.json"


def _parse(raw: dict) -> dict[str, dict[str, str]]:
    data = raw.get("data") or {}
    out = {}
    for kind in ("device_hms", "device_error"):
        entries = (data.get(kind) or {}).get("en") or []
        out[kind] = {str(e["ecode"]).upper(): str(e.get("intro") or "").strip() for e in entries if e.get("ecode")}
    return out


def _fetch() -> None:
    global _fetching, _tables
    try:
        req = urllib.request.Request(SOURCE, headers={"User-Agent": "3DVault"})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = json.loads(r.read())
        tables = _parse(raw)
        if not tables.get("device_error") and not tables.get("device_hms"):
            raise ValueError("no error codes in the reply")
        path = _cache_path()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(raw))
        tmp.replace(path)
        with _lock:
            _tables = tables
        log.info("downloaded %d Bambu error descriptions", sum(len(t) for t in tables.values()))
    except Exception as e:  # offline, Bambu's server down, or the format changed
        log.warning("couldn't download Bambu error descriptions: %s", e)
    finally:
        with _lock:
            _fetching = False


def _ensure() -> None:
    """Load the saved copy, and start a background download if it's missing or old."""
    global _loaded, _tables, _fetching, _last_try
    path = _cache_path()
    with _lock:
        if not _loaded:
            _loaded = True
            try:
                _tables = _parse(json.loads(path.read_text()))
            except (OSError, ValueError):
                _tables = {}
        try:
            age = time.time() - path.stat().st_mtime
        except OSError:
            age = None
        stale = age is None or age > REFRESH_SECONDS
        if not stale or _fetching or time.time() - _last_try < RETRY_SECONDS:
            return
        _fetching, _last_try = True, time.time()
    threading.Thread(target=_fetch, name="bambu-error-codes", daemon=True).start()


def warm() -> None:
    """Start loading the descriptions in the background, if they aren't already."""
    _ensure()


def describe(kind: str, code: str) -> str:
    """The description for a code, or "" when it isn't known (yet)."""
    _ensure()
    with _lock:
        return (_tables.get(kind) or {}).get(code.upper(), "")


def help_url(kind: str, code: str) -> str:
    """Bambu's page for the code, which redirects to the wiki for the right printer model."""
    return f"https://e.bambulab.com/index.php?e={code.upper()}&s={kind}&lang=en"


def print_error(value: int) -> dict:
    code = f"{value & 0xFFFFFFFF:08X}"
    return {
        "code": f"{code[:4]}_{code[4:]}",
        "text": describe("device_error", code),
        "url": help_url("device_error", code),
        "severity": "error",
    }


# HMS codes carry their severity in the second half: 1 fatal, 2 serious, 3 common, 4 info.
_SEVERITY = {1: "error", 2: "error", 3: "warning", 4: "info"}


def hms(attr: int, code: int) -> dict:
    full = f"{attr & 0xFFFFFFFF:08X}{code & 0xFFFFFFFF:08X}"
    return {
        "code": "_".join(full[i:i + 4] for i in range(0, 16, 4)),
        "text": describe("device_hms", full),
        "url": help_url("device_hms", full),
        "severity": _SEVERITY.get((code >> 16) & 0xFFFF, "warning"),
    }


_LEGACY = re.compile(r"^Printer error ([0-9A-F]{8})\. Check the printer screen\.$")
_CODE = re.compile(r"\b(?:error|Code) ([0-9A-F]{4})_?([0-9A-F]{4})(?:_?([0-9A-F]{4})_?([0-9A-F]{4}))?\b")


def explain_job_error(error: str) -> tuple[str, str]:
    """A job's saved error with its meaning filled in, and a help link if it names a code.

    Jobs that failed before descriptions existed only saved "Printer error XXXXXXXX".
    """
    m = _LEGACY.match(error or "")
    if m:
        e = print_error(int(m.group(1), 16))
        return (f"{e['text']} (error {e['code']})" if e["text"] else error), e["url"]
    m = _CODE.search(error or "")
    if m:
        code = "".join(g for g in m.groups() if g)
        return error, help_url("device_hms" if len(code) == 16 else "device_error", code)
    return error, ""
