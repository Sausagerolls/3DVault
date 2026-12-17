# 3DVault plugin for OrcaSlicer

For OrcaSlicer 2.5 and later, whose plugin system is still marked experimental.

After each slice, the plugin reads how much of each filament the plate needs. Its **3DVault**
tab shows that beside the spools loaded in your 3DVault printers, on their own holders and in
their AMS slots. It warns when the matching spool, by material and colour, hasn't enough left.
When you slice for a 3DVault print host, it only looks at that printer's spools.

## Install

1. Download `3dvault.py` from this folder, or from the 3DVault release on GitHub.
2. In OrcaSlicer, open the Plugins window and choose **Install local plugin**, then pick the file.
3. In the plugin's settings, enter:
   - the 3DVault address, such as `http://192.168.1.10:8000` (on Home Assistant, port 8000 of
     the Home Assistant machine);
   - an API key: the print host API key you send prints to 3DVault with works.
4. The first time the tab talks to 3DVault, OrcaSlicer asks whether the plugin may connect to
   that address. Choose Yes.

Slice a plate and open the 3DVault tab. It updates by itself after each slice; **Refresh**
checks the spools again.

OrcaSlicer doesn't give plugins a slice's statistics, so the tab finds the G-code of the plate
on screen through OrcaSlicer's own log and reads it. The first time for each plate, each time
OrcaSlicer is opened, OrcaSlicer asks whether the plugin may read that file: choose Yes.

Optional: choose **3DVault filament check** under Process > Others > Slicing Pipeline Plugin
(Advanced mode) in your process presets. G-code you export or send is then read as it's
written, without asking.

## What it reads

Only the statistics and settings OrcaSlicer writes at the start and end of the G-code:
`filament used [g]`, `filament_type`, `filament_colour` and `filament_settings_id`. It sends
nothing to 3DVault: it only reads the printers and their spools.
