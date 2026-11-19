"""Plate cyclers: swap the build plate at the end of a print so the queue can carry on unattended.

A plate cycler holds a stack of spare plates. At the end of a print the printer runs a sequence of
moves that unhooks the used plate, slides it off and pulls a fresh one onto the bed. The machine
does all the work with its own axes, so supporting one only means adding those moves to the end of
each print's G-code. That's what the cycler makers' own post-processing tools do.

The moves are set per printer. PRESETS holds known cyclers; the text can also be edited.
"""

import hashlib
import shutil
import tempfile
import zipfile
from pathlib import Path

from .config import settings

# Chitu's Platecycler for the Bambu Lab A1 mini. Taken from the sequence Chitu's post-processing
# tool appends to a print (the moves of a swap in their test file, with shorter waits).
CHITU_A1_MINI = """\
; Plate cycler: eject the used plate and load a fresh one
G90
G0 X-10 F5000 ; park the toolhead
G0 Z175 ; Z to the top
G0 Y-5 F2000
G0 Y186.5 F2000
G0 Y182 F10000 ; plate to the ejecting position
G0 Z186
G0 X180 F5000 ; trigger the lift
G0 Y120 F500 ; lift the plate
G0 Y-4 Z175 X-15 F3000 ; slide the used plate and hook the new one
G0 Y145 ; pull and fix the new plate
G0 Y115 F1000 ; jump over the hook
G0 Y25 F500 ; slide the used plate down
G0 Y85 F1000 ; gently push the used plate
G0 Y180 F1000 ; pull the new plate
G0 X-10 F5000
G4 P500
G0 Y186.5 F200 ; fix the new plate and release the used one
G4 P500
G0 Y3 F3000 ; ready to snap the new plate onto the bed
G0 Y-5 F200 ; snap the front
G4 P500
G0 Y10 F1000 ; snap the back
G0 Z100 Y186 F2000
G0 Y150
G4 P1000
"""

PRESETS = {
    "chitu-a1-mini": {"label": "Chitu Platecycler for Bambu Lab A1 mini", "gcode": CHITU_A1_MINI},
}

MARK = "; ===== 3DVault plate cycler ====="


class CyclerError(Exception):
    pass


def _block(gcode: str, cool_minutes: int) -> bytes:
    lines = [MARK]
    if cool_minutes > 0:
        # Parts come off a cool plate more easily. G4 is in milliseconds; a minute at a time
        # keeps each wait short enough for any firmware.
        lines.append(f"; let the plate cool for {cool_minutes} min")
        lines += ["G4 P60000"] * cool_minutes
    lines += [gcode.strip(), MARK, ""]
    return ("\n" + "\n".join(lines)).encode()


def supported(path: Path) -> bool:
    name = path.name.lower()
    return name.endswith(".gcode.3mf") or name.endswith((".gcode", ".gco", ".g"))


def with_swap(path: Path, plate: int, gcode: str, cool_minutes: int = 0) -> Path:
    """A copy of a print file with the plate swap added to the end. The caller deletes it.

    A .gcode.3mf gets the moves in the chosen plate's G-code, and that plate's checksum, which
    Bambu printers check, is updated to match.
    """
    if not gcode.strip():
        raise CyclerError("No plate swap G-code is set for this printer")
    block = _block(gcode, cool_minutes)
    fd, tmp_name = tempfile.mkstemp(dir=settings.staging_dir, suffix=path.suffix)
    tmp = Path(tmp_name)
    try:
        with open(fd, "wb") as out:
            if not path.name.lower().endswith(".3mf"):
                with open(path, "rb") as src:
                    shutil.copyfileobj(src, out, 1024 * 1024)
                out.write(block)
                return tmp
            target = f"Metadata/plate_{plate}.gcode"
            with zipfile.ZipFile(path) as zin, zipfile.ZipFile(out, "w") as zout:
                names = zin.namelist()
                if target not in names:
                    raise CyclerError(f"Plate {plate} isn't in this file")
                md5 = hashlib.md5()
                for info in zin.infolist():
                    if info.filename == target + ".md5":
                        continue  # written below, once the new checksum is known
                    with zin.open(info) as src, zout.open(_copy_info(info), "w") as dst:
                        while chunk := src.read(1024 * 1024):
                            if info.filename == target:
                                md5.update(chunk)
                            dst.write(chunk)
                        if info.filename == target:
                            md5.update(block)
                            dst.write(block)
                if target + ".md5" in names:
                    zout.writestr(_copy_info(zin.getinfo(target + ".md5")), md5.hexdigest())
        return tmp
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _copy_info(info: zipfile.ZipInfo) -> zipfile.ZipInfo:
    copy = zipfile.ZipInfo(info.filename, info.date_time)
    copy.compress_type = info.compress_type
    copy.external_attr = info.external_attr
    return copy
