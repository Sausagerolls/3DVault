# /// script
# requires-python = ">=3.12"
# dependencies = []
# [tool.orcaslicer.plugin]
# name = "3DVault"
# description = "Shows your 3DVault library in OrcaSlicer and opens its files on the plate. Checks the filament a sliced plate needs against the spools loaded in your 3DVault printers, and shares your printer, process and filament presets between OrcaSlicers through 3DVault."
# author = "3DVault"
# version = "1.6.0"
# ///
"""3DVault plugin for OrcaSlicer 2.5 and later.

After each slice its "3DVault" tab shows how much of each filament the plate needs next to the
spools loaded in your printers (on their own holders and in their AMS slots), warning when the
matching spool hasn't enough left.

OrcaSlicer doesn't hand plugins the slice's statistics, so the tab finds the G-code of the
plate on screen through OrcaSlicer's own log ("load_gcode: mapping file ...") and reads the
statistics at its start and end. When OrcaSlicer loads the plugin it asks once for permission to
read OrcaSlicer's temporary folder, where those files are. With "3DVault filament check" chosen under Process > Others >
Slicing Pipeline Plugin, exported and uploaded G-code is read too, without asking.

It also shares your own printer, process and filament presets between OrcaSlicers through
3DVault: presets made or changed here go to 3DVault, and ones changed in another OrcaSlicer
with the plugin come in here (OrcaSlicer shows them once it's restarted). The newer change
wins. A preset replaced or removed here is first copied to the plugin's own folder.

Its tab shows the 3DVault web app, signed in with the plugin's API key, and files opened
from there go straight onto OrcaSlicer's plate through OrcaSlicer's orcaslicer:// links.

It brings in the filament presets 3DVault makes from your spool library, and can set the
plate's filaments to the spools loaded in the printer the printer preset sends to.

When the 3DVault server carries a newer version of this plugin, the OrcaSlicer page offers to
install it; the new version is used once OrcaSlicer is restarted.

Set it up under Plugins > 3DVault > Settings: the 3DVault address (as in the print host
settings, such as http://192.168.1.10:8000) and an API key. The print host API key you use to
send prints from Orca to 3DVault works.
"""

import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import tempfile
import time
from urllib.parse import urlsplit

import orca

TIMEOUT = 5
SUMMARY_NAME = "last_slice.json"
# A spool should have a little more than the slicer's estimate left.
MARGIN_G = 5.0


# ------------------------------------------------------------------ reading the G-code

_LIST_KEYS = {
    "filament used [g]": "grams",
    "filament_type": "types",
    "filament_colour": "colours",
    "filament_settings_id": "presets",
}


def _split(value: str) -> list[str]:
    parts = re.split(r"[;,]", value)
    return [p.strip().strip('"').strip() for p in parts]


def gcode_summary(path: str) -> dict:
    """The grams, material, colour and preset of each filament the G-code uses, from the
    statistics and settings Orca writes at its start and end. Only those parts are read, as a
    long print's G-code runs to a gigabyte."""
    size = os.path.getsize(path)
    chunks = []
    with open(path, "rb") as f:
        chunks.append(f.read(256 * 1024))
        if size > 256 * 1024:
            f.seek(max(size - 2 * 1024 * 1024, 256 * 1024))
            chunks.append(f.read())
    found: dict[str, list[str]] = {}
    for chunk in chunks:
        for raw in chunk.decode("utf-8", errors="replace").splitlines():
            if not raw.startswith(";"):
                continue
            line = raw[1:].strip()
            for key, name in _LIST_KEYS.items():
                if line.startswith(key) and "=" in line[len(key):len(key) + 3]:
                    found[name] = _split(line.split("=", 1)[1])
    grams = []
    for g in found.get("grams", []):
        try:
            grams.append(float(g))
        except ValueError:
            grams.append(0.0)
    def nth(name: str, i: int) -> str:
        values = found.get(name) or []
        return values[i] if i < len(values) else ""

    filaments = []
    for i, g in enumerate(grams):
        if g <= 0:
            continue
        filaments.append({
            "number": i + 1,
            "grams": round(g, 2),
            "type": nth("types", i),
            "colour": nth("colours", i),
            "preset": nth("presets", i),
        })
    return {"filaments": filaments}


# ------------------------------------------------------------------ finding the slice on screen

_MAPPED = re.compile(r"load_gcode: mapping file (.+?\.gcode)\s*$", re.M)


def data_dir() -> str:
    """OrcaSlicer's data folder: plugin storage is <data dir>/orca_plugins/plugin_data/<plugin>."""
    return os.path.dirname(os.path.dirname(os.path.dirname(_storage())))


def latest_gcode_from_log(log_dir: str, pid: int | None = None) -> str | None:
    """The G-code OrcaSlicer last loaded for its preview, from the newest log that names one."""
    try:
        logs = [os.path.join(log_dir, n) for n in os.listdir(log_dir) if n.startswith("debug_") and ".log" in n and not n.endswith(".enc")]
    except OSError:
        return None
    logs.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    # With more than one OrcaSlicer open, each writes its own log, named after its process.
    # The plugin runs inside its own OrcaSlicer, so that one's log names the plate on screen.
    own = [p for p in logs if f"_{pid}.log" in os.path.basename(p)] if pid else []
    for path in (own or logs)[:3]:
        try:
            size = os.path.getsize(path)
            with open(path, "rb") as f:
                f.seek(max(size - 2 * 1024 * 1024, 0))
                tail = f.read().decode("utf-8", errors="replace")
        except OSError:
            continue
        found = _MAPPED.findall(tail)
        if found:
            return found[-1].strip()
    return None


def temp_folders() -> list[str]:
    """OrcaSlicer's temporary folder, where it keeps the G-code of each sliced plate, written
    both ways: OrcaSlicer's log names /var/folders/..., which on a Mac is a link to
    /private/var/folders/..., and the permission check compares the real path."""
    base = os.path.join(tempfile.gettempdir(), f"orcaslicer_{os.getuid()}") if hasattr(os, "getuid") else tempfile.gettempdir()
    out = []
    for path in (base, os.path.realpath(base)):
        if path not in out:
            out.append(path)
    return out


# ------------------------------------------------------------------ comparing with 3DVault


def _hex(colour: str) -> str:
    return (colour or "").strip().lstrip("#").upper()[:6]


def _material(m: str) -> str:
    m = (m or "").strip().upper()
    for base in ("PLA", "PETG", "ABS", "ASA", "TPU", "PA", "PC", "PVA", "HIPS"):
        if m.startswith(base):
            return base
    return m.split(" ")[0] if m else ""


def spool_title(s: dict) -> str:
    if s.get("nickname"):
        return s["nickname"]
    name = " ".join(x for x in (s.get("brand"), s.get("name") or s.get("material")) if x)
    return name or s.get("material") or "Spool"


def slot_label(slot) -> str:
    if slot is None:
        return "own holder"
    return f"Slot {slot % 4 + 1}" if slot < 4 else f"AMS {slot // 4 + 1} · Slot {slot % 4 + 1}"


def loaded_spools(machines: list[dict]) -> list[dict]:
    """Every spool loaded in a printer: on its holder or in an AMS slot."""
    out = []
    for m in machines:
        if m.get("spool"):
            out.append({"printer": m.get("name", ""), "printer_id": m.get("id"), "slot": None, "spool": m["spool"]})
        for bay in m.get("ams_slots") or []:
            if bay.get("spool"):
                out.append({"printer": m.get("name", ""), "printer_id": m.get("id"), "slot": bay.get("slot"), "spool": bay["spool"]})
    return out


def report(summary: dict, machines: list[dict], printer_id: int | None = None) -> list[dict]:
    """For each filament the plate needs, the loaded spools of the same material and colour,
    and whether any has enough left."""
    loaded = [x for x in loaded_spools(machines) if printer_id is None or x["printer_id"] == printer_id]
    rows = []
    for fil in summary.get("filaments") or []:
        need = float(fil.get("grams") or 0)
        # A filament preset made from the spool library names its kind of spool exactly.
        matches = [x for x in loaded if fil.get("preset") and x["spool"].get("orca_preset") == fil.get("preset")]
        if not matches:
            matches = [
                x for x in loaded
                if _hex(x["spool"].get("colour")) == _hex(fil.get("colour"))
                and _material(x["spool"].get("material")) == _material(fil.get("type"))
            ]
        spools = [{
            "printer": x["printer"],
            "where": slot_label(x["slot"]),
            "title": spool_title(x["spool"]),
            "left_g": round(float(x["spool"].get("left_g") or 0)),
            "enough": float(x["spool"].get("left_g") or 0) >= need + MARGIN_G,
        } for x in matches]
        if not spools:
            state = "none"
        elif any(s["enough"] for s in spools):
            state = "ok"
        else:
            state = "short"
        rows.append({**fil, "spools": spools, "state": state})
    return rows


def printers_view(machines: list[dict]) -> list[dict]:
    """The printers in 3DVault and what's loaded on each, for the tab."""
    out = []
    for m in machines:
        status = m.get("status") or {}
        spools = [{
            "where": slot_label(x["slot"]),
            "title": spool_title(x["spool"]),
            "material": x["spool"].get("material") or "",
            "colour": "#" + _hex(x["spool"].get("colour")) if _hex(x["spool"].get("colour")) else "",
            "left_g": round(float(x["spool"].get("left_g") or 0)),
        } for x in loaded_spools([m])]
        out.append({
            "id": m.get("id"),
            "name": m.get("name") or "",
            "state": status.get("state") or "",
            "progress": status.get("progress"),
            "spools": spools,
        })
    return out


def printer_from_host(host: str) -> int | None:
    """The 3DVault printer a print host address points at: .../print-host/<id>."""
    m = re.search(r"/print-host/(\d+)", host or "")
    return int(m.group(1)) if m else None


def plate_plan(machine: dict) -> list[tuple[int, dict]]:
    """(1-based filament slot, spool) for the spools loaded in a 3DVault printer: AMS slot n
    becomes filament n, and a printer without AMS spools uses its own holder as filament 1."""
    bays = [(int(b["slot"]) + 1, b["spool"]) for b in machine.get("ams_slots") or [] if b.get("spool") and b.get("slot") is not None]
    if bays:
        return sorted(bays, key=lambda x: x[0])
    return [(1, machine["spool"])] if machine.get("spool") else []


def load_spools_onto_plate(base_url: str, api_key: str) -> str:
    """Set the plate's filaments to the 3DVault presets of the spools loaded in the printer the
    printer preset in use sends to. Runs on OrcaSlicer's Script worker. Returns what it did."""
    printer = orca.host.preset_bundle().current_printer_preset()
    host = str(printer.config_value("print_host") or "")
    target = printer_from_host(host)
    if target is None:
        return "The printer preset in use doesn't send to a 3DVault printer, so there are no loaded spools to use. Choose one whose print host is 3DVault."
    machines = fetch_machines(base_url, api_key)
    machine = next((m for m in machines if m.get("id") == target), None)
    if machine is None:
        return "3DVault has no printer for this printer preset's print host."
    plan = plate_plan(machine)
    if not plan:
        return f"No spools are loaded on {machine.get('name', 'the printer')} in 3DVault."
    slots = len(orca.host.preset_bundle().current_filament_preset_names() or [])
    done, missing, beyond = [], [], []
    for slot, spool in plan:
        preset = spool.get("orca_preset")
        if slot > slots:
            beyond.append(slot)
            continue
        if not preset:
            missing.append(f"filament {slot} ({spool_title(spool)}: no preset)")
            continue
        try:
            orca.host.preset.filament.begin_update(slot, preset).commit()
            done.append(slot)
        except ValueError:
            missing.append(f"filament {slot} ({preset} isn't in this OrcaSlicer yet)")
    parts = []
    if done:
        parts.append(f"Set filament {', '.join(map(str, done))} to the spools loaded on {machine.get('name', 'the printer')}.")
    if missing:
        parts.append("Not changed: " + "; ".join(missing) + ". Share presets and restart OrcaSlicer to bring the spool presets in.")
    if beyond:
        parts.append(f"The plate has {slots} filament(s); add more to use slot(s) {', '.join(map(str, beyond))}.")
    return " ".join(parts) or "Nothing to change."


# ------------------------------------------------------------------ talking to 3DVault


class VaultError(Exception):
    pass


def vault_request(base_url: str, api_key: str, method: str, path: str, body=None):
    """One call to 3DVault's API. http.client, so OrcaSlicer's permission prompt names the host
    rather than every address. Returns the decoded JSON, or None for an empty answer."""
    parts = urlsplit(base_url.strip() if "://" in base_url else "http://" + base_url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise VaultError("Set the 3DVault address in the plugin settings, such as http://192.168.1.10:8000")
    conn_cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(parts.hostname, parts.port, timeout=TIMEOUT)
    # The address may include a path, such as Home Assistant's ingress or a reverse proxy.
    prefix = re.sub(r"/print-host/\d+/?$", "", parts.path.rstrip("/"))
    headers = {"X-Api-Key": api_key, "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    try:
        conn.request(method, f"{prefix}/api/v1/{path}", body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
    except OSError as e:
        raise VaultError(f"Couldn't reach 3DVault at {parts.hostname}: {e}") from e
    finally:
        conn.close()
    if r.status == 401:
        raise VaultError("3DVault didn't accept the API key. Use the print host API key from 3DVault.")
    if r.status == 404 and method == "GET" and path == "slicer-sync/presets":
        raise VaultError("This 3DVault is too old to share presets. Update it to use preset sync.")
    if r.status >= 300:
        raise VaultError(f"3DVault answered {r.status}")
    return json.loads(raw) if raw else None


def fetch_machines(base_url: str, api_key: str) -> list[dict]:
    """The printers from 3DVault, with their spools."""
    return vault_request(base_url, api_key, "GET", "machines")


# ------------------------------------------------------------------ sharing presets

def web_address(base_url: str) -> str:
    """The web app's address from the plugin's 3DVault address, dropping any print host path."""
    parts = urlsplit(base_url.strip() if "://" in base_url else "http://" + base_url.strip())
    prefix = re.sub(r"/print-host/\d+/?$", "", parts.path.rstrip("/"))
    return f"{parts.scheme}://{parts.netloc}{prefix}"


OPEN_PREFIX = "orcaslicer://open?file="


def open_commands() -> list[str]:
    """The programs the plugin runs to hand an orcaslicer:// link to OrcaSlicer."""
    system = platform.system()
    if system == "Darwin":
        return ["/usr/bin/open"]
    if system == "Linux":
        return ["xdg-open", "/usr/bin/xdg-open"]
    return []


def open_in_orca(url: str) -> None:
    """Have OrcaSlicer download a file from 3DVault onto the plate, as a browser link would.

    The plugin API can't add files to the plate, so this goes through OrcaSlicer's own
    orcaslicer://open?file= links, which the system passes to the OrcaSlicer that is running."""
    if not url.startswith(OPEN_PREFIX):
        raise ValueError("Not an OrcaSlicer link")
    system = platform.system()
    if system == "Windows":
        os.startfile(url)  # type: ignore[attr-defined]
        return
    import subprocess
    # No redirection to os.devnull: OrcaSlicer would ask for permission to write to it.
    subprocess.Popen([open_commands()[0], url])


KINDS = ("machine", "process", "filament")
KIND_LABELS = {"machine": "printer", "process": "process", "filament": "filament"}
STATE_NAME = "preset_sync.json"


def default_data_dir() -> str:
    """OrcaSlicer's data folder where it usually is, for when the plugin API can't say."""
    home = os.path.expanduser("~")
    system = platform.system()
    if system == "Darwin":
        return os.path.join(home, "Library", "Application Support", "OrcaSlicer")
    if system == "Windows":
        return os.path.join(os.environ.get("APPDATA") or home, "OrcaSlicer")
    return os.path.join(home, ".config", "OrcaSlicer")


def preset_hash(content: dict) -> str:
    """The same hash 3DVault keeps for a preset."""
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_info(path: str) -> dict:
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if "=" in line:
                    k, v = line.split("=", 1)
                    out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


_USER_LINE = re.compile(r"load_user_presets\d* entry and user is: ?(\S*)")


def preset_folder_from_log(log_dir: str, pid: int | None = None) -> str:
    """The user preset folder OrcaSlicer loaded, from its log ("load_user_presets... user is: X"):
    the account id when signed in to OrcaSlicer's cloud. Plugins can't read OrcaSlicer.conf, which
    holds the same thing. Empty when no log says."""
    try:
        logs = [os.path.join(log_dir, n) for n in os.listdir(log_dir) if n.startswith("debug_") and ".log" in n and not n.endswith(".enc")]
    except OSError:
        return ""
    logs.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    own = [p for p in logs if f"_{pid}.log" in os.path.basename(p)] if pid else []
    for path in (own or logs)[:3]:
        found = ""
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if "entry and user is:" in line:
                        m = _USER_LINE.search(line)
                        if m:
                            found = m.group(1) or "default"
        except OSError:
            continue
        if found and _safe_name(found):
            return found
    return ""


def user_folder(data: str, current_printer: str = "", pid: int | None = None) -> str | None:
    """The folder of the presets in use: user/<account id> when signed in to OrcaSlicer's cloud,
    otherwise user/default. The folder OrcaSlicer's log says it loaded decides; failing that, the one holding the
    printer preset in use, then the newest."""
    root = os.path.join(data, "user")
    setting = preset_folder_from_log(os.path.join(data, "log"), pid)
    if setting and os.path.isdir(os.path.join(root, setting)):
        return os.path.join(root, setting)
    try:
        folders = [os.path.join(root, n) for n in os.listdir(root) if os.path.isdir(os.path.join(root, n))]
    except OSError:
        return None
    if not folders:
        return None
    if current_printer:
        for f in folders:
            if os.path.exists(os.path.join(f, "machine", current_printer + ".json")):
                return f
    def newest(f: str) -> float:
        times = [os.path.getmtime(f)]
        for kind in KINDS:
            try:
                times.append(os.path.getmtime(os.path.join(f, kind)))
            except OSError:
                pass
        return max(times)
    return max(folders, key=newest)


def local_presets(folder: str, kinds) -> dict:
    """{(kind, name): {...}} for each user preset file in the folder."""
    out = {}
    for kind in kinds:
        d = os.path.join(folder, kind)
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            if not n.endswith(".json") or n.startswith("."):
                continue
            path = os.path.join(d, n)
            try:
                with open(path, encoding="utf-8") as f:
                    content = json.load(f)
            except (OSError, ValueError):
                continue
            if not isinstance(content, dict):
                continue
            name = n[:-5]
            out[(kind, name)] = {
                "content": content,
                "hash": preset_hash(content),
                "mtime": os.path.getmtime(path),
                "base_id": read_info(os.path.join(d, name + ".info")).get("base_id", ""),
                "path": path,
            }
    return out


def _safe_name(name: str) -> bool:
    return bool(name) and not name.startswith(".") and not any(c in name for c in "/\\\0") and ".." not in name


def _keep_copy(path: str, store: str, why: str) -> None:
    """Copy a preset file into the plugin's folder before it is replaced or removed."""
    dest = os.path.join(store, "preset_backups", why, time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(dest, exist_ok=True)
    for p in (path, path[:-5] + ".info"):
        if os.path.exists(p):
            shutil.copy2(p, dest)


def write_preset(folder: str, kind: str, name: str, content: dict, base_id: str, store: str) -> None:
    d = os.path.join(folder, kind)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name + ".json")
    if os.path.exists(path):
        _keep_copy(path, store, "replaced")
    tmp = path + ".3dvault-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(content, f, indent=4)
    os.replace(tmp, path)
    info = os.path.join(d, name + ".info")
    if not os.path.exists(info):
        account = os.path.basename(folder)
        with open(info, "w", encoding="utf-8") as f:
            f.write("sync_info = \n")
            f.write(f"user_id = {'' if account == 'default' else account}\n")
            f.write("setting_id = \n")
            f.write(f"base_id = {base_id}\n")
            f.write(f"updated_time = {int(time.time())}\n")


def remove_preset(path: str, store: str) -> None:
    _keep_copy(path, store, "removed")
    for p in (path, path[:-5] + ".info"):
        if os.path.exists(p):
            os.remove(p)


def sync_presets(base_url: str, api_key: str, folder: str, kinds, store: str, source: str = "") -> dict:
    """Send presets changed here to 3DVault and bring in ones changed elsewhere.

    The plugin remembers each preset's hash at the last sync, so it can tell which side changed.
    When both did, the newer change wins."""
    state_path = os.path.join(store, STATE_NAME)
    try:
        with open(state_path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    folder_key = os.path.basename(folder)
    last_all = state.setdefault(folder_key, {})
    local = local_presets(folder, kinds)
    remote = {(p["kind"], p["name"]): p for p in vault_request(base_url, api_key, "GET", "slicer-sync/presets") or [] if p.get("kind") in kinds}
    done = {"sent": [], "received": [], "removed": [], "removed_remote": []}

    def push(key, L):
        kind, name = key
        vault_request(base_url, api_key, "PUT", f"slicer-sync/presets/{kind}/{_quote(name)}",
                      {"content": L["content"], "base_id": L["base_id"], "source": source, "edited_at": L["mtime"]})
        last_all[f"{kind}/{name}"] = L["hash"]
        done["sent"].append(key)

    def pull(key):
        kind, name = key
        if not _safe_name(name):
            return
        got = vault_request(base_url, api_key, "GET", f"slicer-sync/presets/{kind}/{_quote(name)}")
        if not got or got.get("deleted") or not isinstance(got.get("content"), dict):
            return
        write_preset(folder, kind, name, got["content"], got.get("base_id") or "", store)
        last_all[f"{kind}/{name}"] = preset_hash(got["content"])
        done["received"].append(key)

    for key in sorted(set(local) | set(remote)):
        kind, name = key
        L, R = local.get(key), remote.get(key)
        last = last_all.get(f"{kind}/{name}")
        if L and not R:
            push(key, L)
        elif R and not L:
            if R.get("deleted"):
                last_all.pop(f"{kind}/{name}", None)
            elif last is not None and last == R.get("hash"):
                # Deleted here since the last sync, and not changed elsewhere since.
                vault_request(base_url, api_key, "DELETE", f"slicer-sync/presets/{kind}/{_quote(name)}" + (f"?source={_quote(source)}" if source else ""))
                last_all.pop(f"{kind}/{name}", None)
                done["removed_remote"].append(key)
            else:
                pull(key)
        else:
            if R.get("deleted"):
                if last is not None and last == L["hash"]:
                    remove_preset(L["path"], store)
                    last_all.pop(f"{kind}/{name}", None)
                    done["removed"].append(key)
                else:
                    push(key, L)  # changed here after it was removed elsewhere: keep it
            elif L["hash"] == R.get("hash"):
                last_all[f"{kind}/{name}"] = L["hash"]
            else:
                local_changed = L["hash"] != last
                remote_changed = R.get("hash") != last
                if local_changed and not remote_changed:
                    push(key, L)
                elif remote_changed and not local_changed:
                    pull(key)
                elif L["mtime"] >= float(R.get("updated_at") or 0):
                    push(key, L)
                else:
                    pull(key)

    os.makedirs(store, exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f)
    return done


def _quote(text: str) -> str:
    from urllib.parse import quote
    return quote(text, safe="")


# ------------------------------------------------------------------ the plugin


# ------------------------------------------------------------------ updating itself

_VERSION_LINE = re.compile(r'^#\s*version\s*=\s*"([^"]+)"', re.M)
BACKUP_DIR = "plugin_backups"


def version_of(source: str) -> str:
    m = _VERSION_LINE.search(source)
    return m.group(1) if m else ""


def version_key(v: str) -> tuple:
    """Numeric parts, and a release is newer than its own beta (like 3DVault's other apps)."""
    main, _, pre = v.strip().lstrip("v").partition("-")
    nums = tuple(int(x) if x.isdigit() else 0 for x in main.split("."))
    nums = nums + (0,) * (4 - len(nums))
    return nums + ((1,) if not pre else (0, pre))


def own_file() -> str:
    return os.path.abspath(__file__)


def own_version() -> str:
    """This plugin's version, from its header, which OrcaSlicer reads too."""
    try:
        with open(own_file(), encoding="utf-8") as f:
            return version_of(f.read(4096))
    except OSError:
        return ""


def install_update(base_url: str, api_key: str, target: str | None = None, store: str | None = None) -> str:
    """Replaces this plugin's file with the newer one the 3DVault server carries. The old file is
    kept in the plugin's folder. OrcaSlicer uses the new one once it's restarted."""
    target = target or own_file()
    got = vault_request(base_url, api_key, "GET", "orca-plugin/source") or {}
    source = got.get("source")
    if not isinstance(source, str) or not source:
        raise VaultError("3DVault didn't send the plugin.")
    new, current = version_of(source), own_version() if target == own_file() else ""
    if not current:
        try:
            with open(target, encoding="utf-8") as f:
                current = version_of(f.read(4096))
        except OSError:
            current = ""
    if not new:
        raise VaultError("The plugin 3DVault sent has no version.")
    if current and version_key(new) <= version_key(current):
        return f"The plugin is up to date ({current})."
    if "[tool.orcaslicer.plugin]" not in source or "def register_capabilities" not in source:
        raise VaultError("What 3DVault sent doesn't look like the 3DVault plugin.")
    try:
        compile(source, target, "exec")
    except SyntaxError as e:
        raise VaultError(f"The plugin 3DVault sent doesn't run: {e}") from e
    except Exception:
        pass  # OrcaSlicer's checks may not allow compiling here; the header checks above remain
    keep = os.path.join(store or _storage(), BACKUP_DIR)
    os.makedirs(keep, exist_ok=True)
    if os.path.exists(target):
        shutil.copy2(target, os.path.join(keep, f"3dvault-{current or 'old'}.py"))
    tmp = target + ".3dvault-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(source)
    os.replace(tmp, target)
    return f"Installed plugin {new}. Restart OrcaSlicer to use it."


def _storage() -> str:
    return str(orca.host.plugin.storage())


def _summary_path() -> str:
    return os.path.join(_storage(), SUMMARY_NAME)


def _print_host() -> str:
    """The print host of the printer preset in use, such as http://nas:8000/print-host/2."""
    try:
        return str(orca.host.preset_bundle().current_printer_preset().config_value("print_host") or "")
    except Exception:
        return ""


CONNECTION_NAME = "connection.json"


def _settings(cap) -> dict:
    try:
        cfg = json.loads(cap.get_config() or "{}")
    except ValueError:
        cfg = {}
    # The tab's settings hold the address and key; other capabilities read this copy of them.
    if cfg.get("url") and cfg.get("api_key"):
        try:
            path = os.path.join(_storage(), CONNECTION_NAME)
            want = {"url": cfg["url"], "api_key": cfg["api_key"]}
            have = None
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    have = json.load(f)
            if have != want:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(want, f)
        except Exception:
            pass
    kinds = cfg.get("sync_kinds")
    if not isinstance(kinds, list):
        kinds = list(KINDS)
    return {
        "url": str(cfg.get("url") or "").strip(),
        "api_key": str(cfg.get("api_key") or "").strip(),
        "sync_kinds": [k for k in kinds if k in KINDS],
        "auto_sync": cfg.get("auto_sync", True) is not False,
    }


DEFAULTS = {"url": "", "api_key": "", "sync_kinds": list(KINDS), "auto_sync": True}
SYNC_EVERY = 300

SETTINGS_UI = """<!doctype html><html><head><meta charset="utf-8"><style>
body{font:13px -apple-system,system-ui,sans-serif;color:var(--orca-text,#222);background:var(--orca-bg,#fff);padding:14px}
label{display:block;margin:10px 0 4px}input{width:100%;box-sizing:border-box;padding:6px}
p{color:var(--orca-text-secondary,#666)}button{margin-top:14px;padding:6px 14px}
</style></head><body>
<label>3DVault address</label><input id="url" placeholder="http://192.168.1.10:8000">
<label>API key</label><input id="key" type="password" placeholder="The print host API key from 3DVault">
<p>The print host API key you send prints to 3DVault with works here.</p>
<label>Share these presets with other OrcaSlicers through 3DVault</label>
<div><label style="display:inline;margin-right:12px"><input type="checkbox" id="k_machine" style="width:auto"> Printers</label>
<label style="display:inline;margin-right:12px"><input type="checkbox" id="k_process" style="width:auto"> Processes</label>
<label style="display:inline"><input type="checkbox" id="k_filament" style="width:auto"> Filaments</label></div>
<label><input type="checkbox" id="auto" style="width:auto"> Share automatically while the 3DVault tab is open</label>
<button id="save">Save</button> <span id="done"></span>
<script>
Promise.resolve(window.orca.getConfig()).then(function (c) {
  if (typeof c === "string") { try { c = JSON.parse(c); } catch (e) { c = {}; } }
  c = c || {};
  document.getElementById("url").value = c.url || "";
  document.getElementById("key").value = c.api_key || "";
  var kinds = Array.isArray(c.sync_kinds) ? c.sync_kinds : ["machine","process","filament"];
  ["machine","process","filament"].forEach(function (k) { document.getElementById("k_"+k).checked = kinds.indexOf(k) >= 0; });
  document.getElementById("auto").checked = c.auto_sync !== false;
});
document.getElementById("save").onclick = function () {
  Promise.resolve(window.orca.saveConfig({
    url: document.getElementById("url").value.trim(),
    api_key: document.getElementById("key").value.trim(),
    sync_kinds: ["machine","process","filament"].filter(function (k) { return document.getElementById("k_"+k).checked; }),
    auto_sync: document.getElementById("auto").checked
  })).then(function () { document.getElementById("done").textContent = "Saved"; });
};
</script></body></html>"""

PAGE_UI = """<!doctype html><html><head><meta charset="utf-8"><style>
body{font:13px -apple-system,system-ui,sans-serif;color:var(--orca-text,#222);background:var(--orca-bg,#fff);margin:0;padding:16px}
h2{font-size:15px;margin:0 0 4px}.dim{color:var(--orca-text-secondary,#777)}
.row{border:1px solid rgba(128,128,128,.3);border-radius:8px;padding:10px 12px;margin:10px 0}
.dot{display:inline-block;width:12px;height:12px;border-radius:6px;border:1px solid rgba(128,128,128,.5);vertical-align:-2px;margin-right:6px}
.ok{color:#2e9e5b}.short{color:#d9822b}.none{color:#999}.err{color:#d33}
ul{margin:6px 0 0 18px;padding:0}button{padding:5px 12px}
#loading{position:fixed;inset:0;display:flex;align-items:center;justify-content:center}
#main{display:none}
</style></head><body>
<div id="loading" class="dim">Opening 3DVault…</div>
<div id="main">
<div id="web" class="dim" style="margin-bottom:16px"></div>
<div style="display:flex;justify-content:space-between;align-items:center">
<div><h2>Filament for the last slice</h2><div id="sub" class="dim"></div></div><button id="refresh">Refresh</button></div>
<div id="out" class="dim" style="margin-top:12px">Loading…</div>
<div style="display:flex;justify-content:space-between;align-items:center;margin-top:22px">
<div><h2>Shared presets</h2><div id="sync" class="dim">Your printer, process and filament presets, shared with other OrcaSlicers through 3DVault.</div></div>
<button id="syncnow">Share Now</button></div>
<h2 style="margin-top:22px">Printers in 3DVault</h2>
<div id="printers" class="dim">Loading…</div>
</div>
<script>
function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
function renderPrinters(d){
  var el=document.getElementById("printers");
  if(!d.printers){el.innerHTML=d.error?'<div class="err">'+esc(d.error)+'</div>':"";return;}
  if(!d.printers.length){el.textContent="No printers in 3DVault yet.";return;}
  var h="";
  d.printers.forEach(function(p){
    var st=p.state?(p.state+(p.progress!=null&&p.state==="printing"?" "+Math.round(p.progress)+"%":"")):"";
    h+='<div class="row"><b>'+esc(p.name)+'</b> <span class="dim">'+esc(st)+'</span>';
    if(p.spools.length){h+='<ul>';p.spools.forEach(function(s){h+='<li><span class="dot" style="background:'+esc(s.colour||"#888")+'"></span>'+esc(s.title)+' · '+esc(s.material)+' · '+esc(s.where)+' · '+s.left_g+' g left</li>';});h+='</ul>';}
    else{h+='<div class="dim">No spool loaded in 3DVault.</div>';}
    h+='</div>';
  });
  el.innerHTML=h;
}
function renderSync(s){
  var el=document.getElementById("sync");
  if(s.error){el.innerHTML='<span class="err">'+esc(s.error)+'</span>';return;}
  var h=esc(s.text||"");
  if(s.restart){h+='<div class="short">Restart OrcaSlicer to see the presets brought in.</div>';}
  el.innerHTML=h;
}
function render(d){
  if(d.sync){renderSync(d.sync);if(d.only_sync){return;}}
  var out=document.getElementById("out"), sub=document.getElementById("sub");
  renderPrinters(d);
  sub.textContent=d.when?("Sliced "+d.when+(d.printer?" for "+d.printer:"")):"";
  if(!d.rows){
    out.innerHTML=d.problem?'<div class="err">'+esc(d.problem)+'</div>':'<div class="dim">Slice a plate to see the filament it needs.</div>';
    return;
  }
  out.innerHTML=d.problem?'<div class="err">'+esc(d.problem)+'</div>':"";
  if(!d.rows.length){out.innerHTML+='<div class="dim">No filament use found in the last slice.</div>';return;}
  var h=out.innerHTML;
  d.rows.forEach(function(r){
    var state={ok:'<span class="ok">Enough loaded</span>',short:'<span class="short">⚠ Not enough left</span>',none:'<span class="none">No matching spool loaded</span>'}[r.state]||"";
    h+='<div class="row"><span class="dot" style="background:'+esc(r.colour||"#888")+'"></span><b>Filament '+r.number+'</b> · '+esc(r.type)+' · <b>'+Math.round(r.grams)+' g</b> · '+state;
    if(r.preset){h+='<div class="dim">'+esc(r.preset)+'</div>';}
    if(r.spools&&r.spools.length){h+='<ul>';r.spools.forEach(function(s){h+='<li class="'+(s.enough?"":"short")+'">'+esc(s.title)+' — '+esc(s.printer)+', '+esc(s.where)+': '+s.left_g+' g left</li>';});h+='</ul>';}
    h+='</div>';
  });
  out.innerHTML=h;
}
function showWeb(w){
  var el=document.getElementById("web");
  if(w.error){
    // Only now show the plugin's own page, with the reason 3DVault can't be shown.
    document.getElementById("loading").style.display="none";
    if(document.getElementById("main").style.display!=="block"){
      document.getElementById("main").style.display="block";
      orca.postMessage({type:"refresh"});
      if(!window.__polling){window.__polling=setInterval(function(){orca.postMessage({type:"poll"});},5000);}
    }
    el.innerHTML='<span class="err">'+esc(w.error)+'</span> <button id="retry">Open 3DVault</button>';
    document.getElementById("retry").onclick=function(){el.textContent="Opening 3DVault…";orca.postMessage({type:"web"});};
    return;
  }
  // Sign in with the plugin's API key and show the web app in this tab.
  var f=document.createElement("form");f.method="POST";f.action=w.url+"/api/v1/auth/key-session";
  [["key",w.key],["next","/orca"]].forEach(function(kv){var i=document.createElement("input");i.type="hidden";i.name=kv[0];i.value=kv[1];f.appendChild(i);});
  document.body.appendChild(f);f.submit();
}
orca.onMessage(function(d){ if(typeof d==="string"){try{d=JSON.parse(d);}catch(e){return;}} if(d&&d.web){showWeb(d.web);return;} render(d); });
orca.postMessage({type:"web"});
document.getElementById("refresh").onclick=function(){orca.postMessage({type:"refresh"});};
document.getElementById("syncnow").onclick=function(){document.getElementById("sync").textContent="Sharing…";orca.postMessage({type:"sync"});};
</script></body></html>"""


class SliceSummary(orca.slicing.SlicingPipelineCapabilityBase):
    """Notes what each filament of a freshly sliced plate needs, for the 3DVault tab."""

    def get_name(self):
        return "3DVault filament check"

    def execute(self, ctx):
        if ctx.step != orca.slicing.Step.psGCodePostProcess:
            return orca.ExecutionResult.success()
        try:
            summary = gcode_summary(ctx.gcode_path)
            host = ""
            try:
                host = str(ctx.host or "") or str(ctx.config_value("print_host") or "")
            except Exception:
                pass
            summary.update(host=host, name=str(ctx.output_name or ""), at=time.time())
            with open(_summary_path(), "w", encoding="utf-8") as f:
                json.dump(summary, f)
        except Exception as e:  # never hold up slicing
            return orca.ExecutionResult.skipped(f"3DVault: couldn't read the filament use: {e}")
        return orca.ExecutionResult.success()


class VaultTab(orca.pages.PagesPluginCapabilityBase):
    """A "3DVault" tab: the last slice's filament against the spools loaded in 3DVault."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._seen = 0.0
        self._preview_key = None
        self._preview = None
        self._fetched = 0.0
        self._synced = 0.0
        self._pending_restart = False

    def get_name(self):
        return "3DVault"

    def get_ui(self):
        return PAGE_UI

    def get_default_config(self):
        return dict(DEFAULTS)

    def has_config_ui(self):
        return True

    def get_config_ui(self):
        return SETTINGS_UI

    def _from_preview(self) -> dict | None:
        """The statistics of the G-code on screen, read again only when it has changed."""
        path = latest_gcode_from_log(os.path.join(data_dir(), "log"), os.getpid())
        if not path:
            return None
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            return None
        key = (path, mtime)
        if key != self._preview_key:
            summary = gcode_summary(path)
            summary.update(host=_print_host(), name=os.path.basename(path), at=mtime)
            self._preview_key, self._preview = key, summary
        return self._preview

    def on_message(self, data):
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = {}
        kind = (data or {}).get("type")
        if kind == "open":
            try:
                open_in_orca(str(data.get("url") or ""))
                self.post_message(json.dumps({"opened": True}))
            except Exception as e:
                self.post_message(json.dumps({"opened": False, "open_error": f"Couldn't open the file in OrcaSlicer: {e}"}))
            return
        if kind == "load_spools":
            self._load_spools()
            return
        if kind == "about":
            self.post_message(json.dumps({"about": {"version": own_version()}}))
            return
        if kind == "update_plugin":
            self._update_plugin()
            return
        if kind == "web":
            cfg = _settings(self)
            if not cfg["url"] or not cfg["api_key"]:
                self.post_message(json.dumps({"web": {"error": "Set the 3DVault address and API key under Plugins > 3DVault > Config to see 3DVault here."}}))
                return
            try:
                fetch_machines(cfg["url"], cfg["api_key"])
            except Exception as e:
                self.post_message(json.dumps({"web": {"error": str(e)}}))
                return
            self.post_message(json.dumps({"web": {"url": web_address(cfg["url"]), "key": cfg["api_key"]}}))
            return
        if kind == "sync" or (kind in ("poll", "refresh") and self._sync_due()):
            self._sync(manual=kind == "sync")
            if kind == "sync":
                return
        candidates = []
        try:
            with open(_summary_path(), encoding="utf-8") as f:
                candidates.append(json.load(f))
        except (OSError, ValueError):
            pass
        problem = ""
        try:
            preview = self._from_preview()
            if preview:
                candidates.append(preview)
        except PermissionError:
            problem = "OrcaSlicer didn't let the plugin read the sliced G-code. Reinstall the plugin and allow it to read OrcaSlicer's temporary folder when asked."
        except Exception as e:  # OrcaSlicer's permission check may raise its own errors
            problem = f"Couldn't read the sliced G-code: {e}"
        summary = max(candidates, key=lambda c: c.get("at", 0)) if candidates else None
        changed = summary is not None and summary.get("at", 0) > self._seen
        now = time.time()
        # Polls refresh the printers every 30 seconds, and the slice as soon as it changes.
        if kind == "poll" and not changed and now - self._fetched < 30:
            return
        out: dict = {"problem": problem}
        if summary is not None:
            self._seen = summary.get("at", 0)
            out["when"] = time.strftime("%H:%M", time.localtime(summary.get("at", now)))
            out["rows"] = report(summary, [])
        cfg = _settings(self)
        if not cfg["url"] or not cfg["api_key"]:
            out["error"] = "Set the 3DVault address and API key under Plugins > 3DVault > Config to see your printers and spools."
            self.post_message(json.dumps(out))
            return
        self._fetched = now
        try:
            machines = fetch_machines(cfg["url"], cfg["api_key"])
        except Exception as e:
            out["error"] = str(e)
            self.post_message(json.dumps(out))
            return
        out["printers"] = printers_view(machines)
        if summary is not None:
            target = printer_from_host(summary.get("host", ""))
            if target is not None and not any(m.get("id") == target for m in machines):
                target = None
            out["printer"] = next((m.get("name") for m in machines if m.get("id") == target), "")
            out["rows"] = report(summary, machines, target)
        self.post_message(json.dumps(out))

    def _update_plugin(self) -> None:
        cfg = _settings(self)
        if not cfg["url"] or not cfg["api_key"]:
            self.post_message(json.dumps({"plugin_update": {"error": "Set the 3DVault address and API key under Plugins > 3DVault > Config first."}}))
            return

        def run():
            try:
                self.post_message(json.dumps({"plugin_update": {"text": install_update(cfg["url"], cfg["api_key"]), "done": True}}))
            except Exception as e:
                self.post_message(json.dumps({"plugin_update": {"error": f"Couldn't install the update ({e}). Download the plugin from 3DVault's Settings > Get the apps instead."}}))

        import threading
        try:
            threading.Thread(target=run, daemon=True).start()
        except Exception:
            run()

    def _load_spools(self) -> None:
        """The plate's filaments from the printer's loaded spools. OrcaSlicer only lets preset
        changes run off its UI thread, where page messages arrive, so this uses a thread."""
        cfg = _settings(self)
        if not cfg["url"] or not cfg["api_key"]:
            self.post_message(json.dumps({"plate": {"error": "Set the 3DVault address and API key under Plugins > 3DVault > Config first."}}))
            return

        def run():
            try:
                text = load_spools_onto_plate(cfg["url"], cfg["api_key"])
                self.post_message(json.dumps({"plate": {"text": text}}))
            except Exception as e:
                self.post_message(json.dumps({"plate": {"error": f"Couldn't set the plate's filaments here ({e}). Run \"Use 3DVault's loaded spools\" from the Plugins window or the Speed Dial instead."}}))

        import threading
        try:
            threading.Thread(target=run, daemon=True).start()
        except Exception as e:
            self.post_message(json.dumps({"plate": {"error": f"Couldn't start ({e}). Run \"Use 3DVault's loaded spools\" from the Plugins window or the Speed Dial instead."}}))

    def _sync_due(self) -> bool:
        cfg = _settings(self)
        return cfg["auto_sync"] and bool(cfg["url"] and cfg["api_key"] and cfg["sync_kinds"]) and time.time() - self._synced >= SYNC_EVERY

    def _sync(self, manual: bool = False) -> None:
        cfg = _settings(self)
        self._synced = time.time()
        if not cfg["url"] or not cfg["api_key"]:
            self.post_message(json.dumps({"only_sync": True, "sync": {"error": "Set the 3DVault address and API key under Plugins > 3DVault > Config first."}}))
            return
        if not cfg["sync_kinds"]:
            self.post_message(json.dumps({"only_sync": True, "sync": {"error": "Choose which presets to share under Plugins > 3DVault > Config."}}))
            return
        try:
            data = data_dir()
        except Exception:
            data = default_data_dir()
        current = ""
        try:
            current = str(orca.host.preset_bundle().current_printer_preset().config_value("printer_settings_id") or "")
        except Exception:
            pass
        folder = user_folder(data, current, os.getpid())
        if folder is None:
            self.post_message(json.dumps({"only_sync": True, "sync": {"error": "Couldn't find OrcaSlicer's user presets folder."}}))
            return
        try:
            done = sync_presets(cfg["url"], cfg["api_key"], folder, cfg["sync_kinds"], _storage(), platform.node())
        except PermissionError:
            self.post_message(json.dumps({"only_sync": True, "sync": {"error": "OrcaSlicer didn't let the plugin read or write your presets. Reinstall the plugin and allow access to OrcaSlicer's user presets folder when asked."}}))
            return
        except Exception as e:
            self.post_message(json.dumps({"only_sync": True, "sync": {"error": f"Couldn't share presets: {e}"}}))
            return
        def names(keys):
            return ", ".join(f"{n} ({KIND_LABELS[k]})" for k, n in keys[:6]) + (f" and {len(keys) - 6} more" if len(keys) > 6 else "")
        parts = []
        if done["sent"]:
            parts.append("Sent to 3DVault: " + names(done["sent"]) + ".")
        if done["received"]:
            parts.append("Brought in: " + names(done["received"]) + ".")
        if done["removed"]:
            parts.append("Removed, as in another OrcaSlicer: " + names(done["removed"]) + ".")
        if done["removed_remote"]:
            parts.append("Removed from 3DVault: " + names(done["removed_remote"]) + ".")
        if done["received"] or done["removed"]:
            self._pending_restart = True
        text = " ".join(parts) if parts else "Up to date."
        text = time.strftime("%H:%M ") + text
        if parts or manual:
            self.post_message(json.dumps({"only_sync": True, "sync": {"text": text, "restart": self._pending_restart}}))

    def on_lifecycle_event(self, event, ctx):
        """Show a new slice as soon as it's done, rather than at the next poll."""
        try:
            if event in (orca.LifecycleEvent.SlicingJobComplete, orca.LifecycleEvent.PlateSelected):
                self.on_message({"type": "refresh"})
        except Exception:
            pass


class LoadSpools(orca.script.ScriptPluginCapabilityBase):
    """Run from the Plugins window or the Speed Dial: the plate's filaments become the
    3DVault presets of the spools loaded in the printer the printer preset sends to."""

    def get_name(self):
        return "Use 3DVault's loaded spools"

    def execute(self):
        try:
            with open(os.path.join(_storage(), CONNECTION_NAME), encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            return orca.ExecutionResult.skipped("Open the 3DVault tab once after setting the 3DVault address and API key under Plugins > 3DVault > Config.")
        try:
            return orca.ExecutionResult.success(load_spools_onto_plate(cfg["url"], cfg["api_key"]))
        except Exception as e:
            return orca.ExecutionResult.skipped(f"3DVault: {e}")


@orca.plugin
class VaultPlugin(orca.base):
    def register_capabilities(self):
        # Read access to OrcaSlicer's temporary folder, where the sliced plates' G-code is.
        # Asked once, rather than for each plate.
        try:
            orca.request_permissions(fs_read=[p + "/*" for p in temp_folders()])
        except Exception:
            pass
        # Read and write access to OrcaSlicer's user presets, to share them through 3DVault.
        try:
            try:
                data = data_dir()
            except Exception:
                data = default_data_dir()
            users = os.path.join(data, "user")
            orca.request_permissions(fs_readwrite=sorted({users + "/*", os.path.realpath(users) + "/*"}))
        except Exception:
            pass
        # A thread for the OrcaSlicer page's "Use loaded spools" button (preset changes can't run
        # on the UI thread, where page messages arrive).
        try:
            orca.request_permissions(threading=True)
        except Exception:
            pass
        # Running the system's "open" to hand orcaslicer:// links from the 3DVault tab to OrcaSlicer.
        try:
            if open_commands():
                orca.request_permissions(process=open_commands())
        except Exception:
            pass
        orca.register_capability(SliceSummary)
        orca.register_capability(VaultTab)
        orca.register_capability(LoadSpools)
