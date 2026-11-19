"""Plate cyclers: swap the build plate at the end of a print so the queue can carry on unattended.

A plate cycler holds a stack of spare plates. At the end of a print the printer runs a sequence of
moves that unhooks the used plate, slides it off and pulls a fresh one onto the bed. The machine
does all the work with its own axes, so the moves are plain G-code. The cycler makers' tools add
them to the end of each print file.

3DVault runs the swap as a short job of its own once a print has finished and the next one in the
queue is due, so it works whatever started the last print. The moves are set per printer: PRESETS
holds known cyclers, and the text can also be edited.
"""

import tempfile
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


class CyclerError(Exception):
    pass


def swap_gcode(gcode: str, cool_minutes: int = 0) -> str:
    lines = ["; 3DVault plate cycler: swap the plate before the next print"]
    if cool_minutes > 0:
        # Parts come off a cool plate more easily. G4 is in milliseconds; a minute at a time
        # keeps each wait short enough for any firmware.
        lines.append(f"; let the plate cool for {cool_minutes} min")
        lines += ["G4 P60000"] * cool_minutes
    lines += [gcode.strip(), ""]
    return "\n".join(lines)


def swap_file(gcode: str, cool_minutes: int, formats: set[str]) -> tuple[Path, str]:
    """A print file that only swaps the plate, in a format the printer takes, and the name to
    give it on the printer. The caller deletes the file."""
    from .api_printhost import wrap_gcode  # imported here, as that module imports this one's users

    if not gcode.strip():
        raise CyclerError("No plate swap G-code is set for this printer")
    fd, name = tempfile.mkstemp(dir=settings.staging_dir, suffix=".gcode")
    plain = Path(name)
    with open(fd, "w") as f:
        f.write(swap_gcode(gcode, cool_minutes))
    if "gcode" in formats:
        return plain, "plate_swap.gcode"
    if "gcode3mf" in formats:
        wrapped = plain.with_suffix(".gcode.3mf")
        try:
            wrap_gcode(plain, wrapped)
        finally:
            plain.unlink(missing_ok=True)
        return wrapped, "plate_swap.gcode.3mf"
    plain.unlink(missing_ok=True)
    raise CyclerError("This printer doesn't take plain G-code")
