# /// script
# requires-python = ">=3.12"
# dependencies = []
# [tool.orcaslicer.plugin]
# name = "3DVault"
# description = "Checks the filament a sliced plate needs against the spools loaded in your 3DVault printers."
# author = "3DVault"
# version = "1.2.0"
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

Set it up under Plugins > 3DVault > Settings: the 3DVault address (as in the print host
settings, such as http://192.168.1.10:8000) and an API key. The print host API key you use to
send prints from Orca to 3DVault works.
"""

import http.client
import json
import os
import re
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


# ------------------------------------------------------------------ talking to 3DVault


class VaultError(Exception):
    pass


def fetch_machines(base_url: str, api_key: str) -> list[dict]:
    """The printers from 3DVault, with their spools. http.client, so Orca's permission prompt
    names the host rather than every address."""
    parts = urlsplit(base_url.strip() if "://" in base_url else "http://" + base_url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise VaultError("Set the 3DVault address in the plugin settings, such as http://192.168.1.10:8000")
    conn_cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(parts.hostname, parts.port, timeout=TIMEOUT)
    # The address may include a path, such as Home Assistant's ingress or a reverse proxy.
    prefix = re.sub(r"/print-host/\d+/?$", "", parts.path.rstrip("/"))
    try:
        conn.request("GET", f"{prefix}/api/v1/machines", headers={"X-Api-Key": api_key, "Accept": "application/json"})
        r = conn.getresponse()
        body = r.read()
    except OSError as e:
        raise VaultError(f"Couldn't reach 3DVault at {parts.hostname}: {e}") from e
    finally:
        conn.close()
    if r.status == 401:
        raise VaultError("3DVault didn't accept the API key. Use the print host API key from 3DVault.")
    if r.status != 200:
        raise VaultError(f"3DVault answered {r.status}")
    return json.loads(body)


# ------------------------------------------------------------------ the plugin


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


def _settings(cap) -> dict:
    try:
        cfg = json.loads(cap.get_config() or "{}")
    except ValueError:
        cfg = {}
    return {"url": str(cfg.get("url") or "").strip(), "api_key": str(cfg.get("api_key") or "").strip()}


DEFAULTS = {"url": "", "api_key": ""}

SETTINGS_UI = """<!doctype html><html><head><meta charset="utf-8"><style>
body{font:13px -apple-system,system-ui,sans-serif;color:var(--orca-text,#222);background:var(--orca-bg,#fff);padding:14px}
label{display:block;margin:10px 0 4px}input{width:100%;box-sizing:border-box;padding:6px}
p{color:var(--orca-text-secondary,#666)}button{margin-top:14px;padding:6px 14px}
</style></head><body>
<label>3DVault address</label><input id="url" placeholder="http://192.168.1.10:8000">
<label>API key</label><input id="key" type="password" placeholder="The print host API key from 3DVault">
<p>The print host API key you send prints to 3DVault with works here.</p>
<button id="save">Save</button> <span id="done"></span>
<script>
Promise.resolve(window.orca.getConfig()).then(function (c) {
  if (typeof c === "string") { try { c = JSON.parse(c); } catch (e) { c = {}; } }
  c = c || {};
  document.getElementById("url").value = c.url || "";
  document.getElementById("key").value = c.api_key || "";
});
document.getElementById("save").onclick = function () {
  Promise.resolve(window.orca.saveConfig({
    url: document.getElementById("url").value.trim(),
    api_key: document.getElementById("key").value.trim()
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
</style></head><body>
<div style="display:flex;justify-content:space-between;align-items:center">
<div><h2>Filament for the last slice</h2><div id="sub" class="dim"></div></div><button id="refresh">Refresh</button></div>
<div id="out" class="dim" style="margin-top:12px">Loading…</div>
<h2 style="margin-top:22px">Printers in 3DVault</h2>
<div id="printers" class="dim">Loading…</div>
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
function render(d){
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
orca.onMessage(function(d){ if(typeof d==="string"){try{d=JSON.parse(d);}catch(e){return;}} render(d); });
document.getElementById("refresh").onclick=function(){orca.postMessage({type:"refresh"});};
orca.postMessage({type:"refresh"});
setInterval(function(){orca.postMessage({type:"poll"});},5000);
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

    def on_lifecycle_event(self, event, ctx):
        """Show a new slice as soon as it's done, rather than at the next poll."""
        try:
            if event in (orca.LifecycleEvent.SlicingJobComplete, orca.LifecycleEvent.PlateSelected):
                self.on_message({"type": "refresh"})
        except Exception:
            pass


@orca.plugin
class VaultPlugin(orca.base):
    def register_capabilities(self):
        # Read access to OrcaSlicer's temporary folder, where the sliced plates' G-code is.
        # Asked once, rather than for each plate.
        try:
            orca.request_permissions(fs_read=[p + "/*" for p in temp_folders()])
        except Exception:
            pass
        orca.register_capability(SliceSummary)
        orca.register_capability(VaultTab)
