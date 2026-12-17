"""File type detection and metadata extraction for 3D printing formats."""

import base64
import io
import re
import struct
import zipfile
from pathlib import Path

MESH_EXTS = {"stl", "obj", "ply", "3mf"}
CAD_EXTS = {"step", "stp"}
GCODE_EXTS = {"gcode", "bgcode", "ufp"}
IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "gif"}
DOC_EXTS = {"md", "txt", "pdf", "html"}
PREVIEWABLE = MESH_EXTS | CAD_EXTS


def file_ext(path: str) -> str:
    return Path(path).suffix.lower().lstrip(".")


def classify(path: str) -> str:
    ext = file_ext(path)
    name = Path(path).name.lower()
    if ext in CAD_EXTS:
        return "cad"
    if ext in GCODE_EXTS:
        return "gcode"
    if ext == "3mf":
        return "mesh"
    if ext in MESH_EXTS:
        return "mesh"
    if ext in IMAGE_EXTS:
        return "image"
    if ext in DOC_EXTS or name.startswith(("license", "readme")):
        return "doc"
    return "other"


def is_slicer_project(path: Path) -> bool:
    """True for 3MF files written by Bambu/Orca/Prusa/Cura that carry slicer settings."""
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
    except zipfile.BadZipFile:
        return False
    return any(
        n.startswith("Metadata/") and (n.endswith(".config") or n.endswith("Slic3r_PE.config"))
        for n in names
    )


# ---------------------------------------------------------------- thumbnails


def _largest(images: list[bytes]) -> bytes | None:
    from PIL import Image

    best, best_px = None, 0
    for data in images:
        try:
            with Image.open(io.BytesIO(data)) as im:
                px = im.width * im.height
        except Exception:
            continue
        if px > best_px:
            best, best_px = data, px
    return best


def embedded_thumbnail(path: Path) -> bytes | None:
    """Return the best embedded preview image from a 3MF, G-code, bgcode or UFP file."""
    ext = file_ext(path.name)
    try:
        if ext in ("3mf", "ufp"):
            return _zip_thumbnail(path)
        if ext == "gcode":
            return _gcode_thumbnail(path)
        if ext == "bgcode":
            return _bgcode_thumbnail(path)
    except Exception:
        return None
    return None


def _zip_thumbnail(path: Path) -> bytes | None:
    with zipfile.ZipFile(path) as z:
        names = {n.lower().lstrip("/"): n for n in z.namelist()}
        # Bambu/Orca: plate_N.png renders plate N. A file sliced for one plate keeps every
        # plate's picture, so use the picture of the plate it holds G-code for, else plate 1.
        # Prusa/Cura: thumbnail.png.
        sliced = sorted(
            int(m.group(1)) for low in names if (m := re.fullmatch(r"metadata/plate_(\d+)\.gcode", low))
        )
        keys = [f"metadata/plate_{n}.png" for n in sliced] + ["metadata/plate_1.png", "metadata/thumbnail.png", "metadata/thumbnail.jpg"]
        for key in keys:
            if key in names:
                return z.read(names[key])
        candidates = [
            orig
            for low, orig in names.items()
            if low.startswith("metadata/")
            and low.endswith((".png", ".jpg"))
            and not any(s in low for s in ("small", "pick_", "no_light"))
        ]
        if not candidates:
            return None
        return _largest([z.read(n) for n in candidates[:8]])


_THUMB_RE = re.compile(
    rb"; thumbnail(?:_(?:JPG|PNG|QOI))? begin \d+x\d+ \d+\s*\n(.*?); thumbnail(?:_(?:JPG|PNG|QOI))? end",
    re.S,
)


def _gcode_thumbnail(path: Path) -> bytes | None:
    # Thumbnails live in the header; 4 MB covers every slicer seen in practice.
    with open(path, "rb") as f:
        head = f.read(4 * 1024 * 1024)
    images = []
    for m in _THUMB_RE.finditer(head):
        b64 = b"".join(line.lstrip(b"; ").strip() for line in m.group(1).splitlines())
        try:
            images.append(base64.b64decode(b64))
        except Exception:
            continue
    return _largest(images)


def _bgcode_thumbnail(path: Path) -> bytes | None:
    """Parse Prusa binary G-code (libbgcode spec) and return the largest PNG/JPG thumbnail."""
    with open(path, "rb") as f:
        data = f.read(8 * 1024 * 1024)
    if data[:4] != b"GCDE":
        return None
    _, checksum_type = struct.unpack_from("<IH", data, 4)
    checksum_size = 4 if checksum_type == 1 else 0
    pos = 10
    images = []
    while pos + 8 <= len(data):
        block_type, compression, uncompressed = struct.unpack_from("<HHI", data, pos)
        pos += 8
        compressed = uncompressed
        if compression != 0:
            (compressed,) = struct.unpack_from("<I", data, pos)
            pos += 4
        param_size = 6 if block_type == 5 else 2
        params = data[pos : pos + param_size]
        pos += param_size
        payload = data[pos : pos + compressed]
        pos += compressed + checksum_size
        if block_type == 5:
            fmt = struct.unpack_from("<H", params, 0)[0]
            if fmt in (0, 1):  # PNG, JPG (QOI unsupported by Pillow)
                images.append(payload)
        elif block_type == 1:
            break  # G-code blocks follow thumbnails; stop reading.
    return _largest(images)


# ---------------------------------------------------------------- gcode metadata

_GCODE_META = [
    ("print_time", re.compile(rb";\s*estimated printing time(?: \(normal mode\))?\s*=\s*(.+)")),
    ("print_time", re.compile(rb";\s*total estimated time:\s*(.+)")),
    ("print_time_s", re.compile(rb";TIME:(\d+)")),
    ("filament_g", re.compile(rb";\s*(?:total )?filament used \[g\]\s*=\s*([\d.]+)")),
    ("filament_mm", re.compile(rb";\s*(?:total )?filament used \[mm\]\s*=\s*([\d.]+)")),
    ("filament_m", re.compile(rb";Filament used:\s*([\d.]+)m")),
    ("layer_height", re.compile(rb";\s*layer_height\s*=\s*([\d.]+)")),
    ("filament_type", re.compile(rb";\s*filament_type\s*=\s*(.+)")),
    ("printer_model", re.compile(rb";\s*printer_model\s*=\s*(.+)")),
    ("slicer", re.compile(rb"; generated by (\S+ ?[\d.]*)", re.I)),
    ("slicer", re.compile(rb";Generated with (\S+ ?[\d.]*)")),
]


def gcode_metadata(path: Path, any_name: bool = False) -> dict:
    if not any_name and file_ext(path.name) != "gcode":
        return {}
    size = path.stat().st_size
    chunks = []
    with open(path, "rb") as f:
        chunks.append(f.read(512 * 1024))
        if size > 1024 * 1024:
            f.seek(size - 512 * 1024)
            chunks.append(f.read())
    text = b"\n".join(chunks)
    meta: dict = {}
    for key, rx in _GCODE_META:
        if key in meta:
            continue
        m = rx.search(text)
        if m:
            meta[key] = m.group(1).decode(errors="replace").strip()
    if "print_time_s" in meta and "print_time" not in meta:
        s = int(meta.pop("print_time_s"))
        meta["print_time"] = f"{s // 3600}h {s % 3600 // 60}m"
    else:
        meta.pop("print_time_s", None)
    return meta


_DURATION = re.compile(r"(\d+(?:\.\d+)?)\s*([dhms])", re.I)
_UNIT_S = {"d": 86400, "h": 3600, "m": 60, "s": 1}


def parse_duration(text: str | None) -> int | None:
    """Seconds in a slicer's time, such as "1d 2h 3m 4s" or "2h 5m"."""
    if not text:
        return None
    total = sum(float(n) * _UNIT_S[u.lower()] for n, u in _DURATION.findall(str(text)))
    return int(total) or None


# ---------------------------------------------------------------- sliced files

_PLATE_GCODE = re.compile(r"^Metadata/plate_(\d+)\.gcode$")


def sliced_3mf_info(path: Path) -> dict | None:
    """Plates in a sliced Bambu/Orca .gcode.3mf, with time, weight and filaments per plate.

    Returns None for a 3MF that carries no G-code (an unsliced project or a plain mesh).
    """
    from lxml import etree

    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            plates = sorted(int(m.group(1)) for n in names if (m := _PLATE_GCODE.match(n)))
            if not plates:
                return None
            info = {p: {"index": p, "time_s": None, "weight_g": None, "filaments": []} for p in plates}
            if "Metadata/slice_info.config" in names:
                root = etree.fromstring(z.read("Metadata/slice_info.config"))
                for plate in root.iter("plate"):
                    meta = {m.get("key"): m.get("value") for m in plate.findall("metadata")}
                    idx = int(meta.get("index", 0) or 0)
                    if idx not in info:
                        continue
                    if meta.get("prediction"):
                        info[idx]["time_s"] = int(float(meta["prediction"]))
                    if meta.get("weight"):
                        info[idx]["weight_g"] = round(float(meta["weight"]), 2)
                    info[idx]["filaments"] = [
                        {
                            "id": int(f.get("id", 0) or 0),
                            "type": f.get("type", ""),
                            "color": f.get("color", ""),
                            "used_g": float(f.get("used_g", 0) or 0),
                        }
                        for f in plate.findall("filament")
                    ]
    except (zipfile.BadZipFile, etree.XMLSyntaxError, ValueError, KeyError):
        return None
    return {"plates": [info[p] for p in plates]}


def print_format(rel_path: str, meta: dict | None) -> str | None:
    """How a file can be sent to a printer without slicing: gcode, bgcode or gcode3mf."""
    ext = file_ext(rel_path)
    if ext in ("gcode", "bgcode"):
        return ext
    if ext == "3mf" and (meta or {}).get("sliced"):
        return "gcode3mf"
    return None
