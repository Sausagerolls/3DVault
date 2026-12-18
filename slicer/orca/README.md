# 3DVault plugin for OrcaSlicer

For OrcaSlicer 2.5 and later, whose plugin system is still marked experimental.

After each slice, the plugin reads how much of each filament the plate needs. Its **3DVault**
tab shows that beside the spools loaded in your 3DVault printers, on their own holders and in
their AMS slots. It warns when the matching spool, by material and colour, hasn't enough left.
When you slice for a 3DVault print host, it only looks at that printer's spools.

## Install

1. Download `3dvault.py` from Settings > Get the apps in 3DVault, from this folder, or from the
   3DVault release on GitHub.
2. In OrcaSlicer, open the Plugins window and choose **Install local plugin**, then pick the file.
3. In the plugin's settings, enter:
   - the 3DVault address, such as `http://192.168.1.10:8000` (on Home Assistant, port 8000 of
     the Home Assistant machine);
   - an API key: the print host API key you send prints to 3DVault with works.
4. The first time the tab talks to 3DVault, OrcaSlicer asks whether the plugin may connect to
   that address. Choose Yes.

Open the 3DVault tab. It lists your 3DVault printers and the spools loaded on each, and after
each slice, the filament the plate needs next to those spools. **Refresh** checks again.

OrcaSlicer doesn't give plugins a slice's statistics, so the tab finds the G-code of the plate
on screen through OrcaSlicer's own log and reads it from OrcaSlicer's temporary folder. When
OrcaSlicer loads the plugin it asks once whether the plugin may read that folder: choose Yes.
With more than one OrcaSlicer window open, each tab follows its own window's slices.

Updating from plugin 1.1: install the new file the same way, then quit and reopen OrcaSlicer.
Plugin 1.1 asked to read each plate's file, and on a Mac OrcaSlicer then blocked the file
anyway (it checks /private/var/... against the /var/... it was given).

Optional: choose **3DVault filament check** under Process > Others > Slicing Pipeline Plugin
(Advanced mode) in your process presets. G-code you export or send is then read as it's
written, without asking.

## 3DVault in the tab

From plugin 1.4 and 3DVault 1.13, the 3DVault tab shows the 3DVault web app itself, signed in
with the plugin's API key. Each model's file list has an **Orca** button that puts the file on
OrcaSlicer's plate. The tab opens on the web app's **OrcaSlicer** page, shown only in OrcaSlicer: the filament
check, preset sharing and loaded spools described here.

**Orca** works through OrcaSlicer's own `orcaslicer://open?file=` links, the kind Printables
and MakerWorld use, so it also works from the web app in any browser on a computer with
OrcaSlicer. 3DVault gives OrcaSlicer a link to the file that lasts 10 minutes. In the tab, the
plugin hands the link to the system with `open` (Mac) or `xdg-open` (Linux). When OrcaSlicer
loads the plugin it asks whether the plugin may run that command: choose Yes.

If the tab can't reach 3DVault, it shows the plugin's own page with the reason and an
**Open 3DVault** button to try again.

## Your spools in OrcaSlicer

3DVault 1.14 and later make a filament preset for each kind of spool in the spool library,
named "3DVault <brand> <material> <name>" (with the colour added when two kinds would share a
name). It is based on the closest filament in OrcaSlicer's own library (the brand's own preset
if OrcaSlicer has one, otherwise a generic one) and has the spool's colour, brand and price per
kg. The plugin brings these in like any other shared preset; restart OrcaSlicer to see them.

- Settings you change on one in OrcaSlicer, such as temperatures, are kept.
- A preset goes once all its spools are used up or removed. Delete one in OrcaSlicer and it
  stays deleted.
- How much is left on each spool stays in 3DVault; the filament check shows it.

**Use loaded spools on the plate**, on the OrcaSlicer page, sets the plate's filaments to the
presets of the spools loaded in the printer your printer preset sends to: AMS slot 1 becomes
filament 1, and so on; a printer without an AMS uses its own holder as filament 1. It doesn't
add filaments to the plate, so add them first for a full AMS. The same action is in OrcaSlicer's
Plugins window and Speed Dial as **Use 3DVault's loaded spools**. When OrcaSlicer loads the
plugin it asks whether the plugin may start threads, which the page's button needs: choose Yes.

## Sharing presets between OrcaSlicers

The 3DVault tab also shares your own presets (printers, processes and filaments; choose which
in the plugin's settings) with every other OrcaSlicer that has the plugin and the same 3DVault.
It needs 3DVault 1.12 or later.

- Presets made or changed in this OrcaSlicer go to 3DVault, and ones changed in another come in
  here. When the same preset changed in both, the later edit wins.
- A preset deleted here is deleted in the other OrcaSlicers too, at their next share.
- It shares when the tab opens and every 5 minutes while it's open (turn this off in the
  settings), and when you press **Share Now**.
- OrcaSlicer reads presets when it starts, so restart it to see presets brought in.
- Before a preset is replaced or deleted, the plugin copies it into its own folder,
  `orca_plugins/plugin_data/3dvault/preset_backups` in OrcaSlicer's data folder.
- A printer preset includes its print host settings, API key included, so the other
  OrcaSlicers can send prints to 3DVault too. They're kept in 3DVault's database.
- Presets based on a system preset need that system preset in the other OrcaSlicer too, which
  OrcaSlicer installs with each printer brand.

When OrcaSlicer loads the plugin it asks for read and write access to its user presets folder:
choose Yes.

## What it reads

Only the statistics and settings OrcaSlicer writes at the start and end of the G-code:
`filament used [g]`, `filament_type`, `filament_colour` and `filament_settings_id`. From the
G-code it sends nothing to 3DVault. Preset sharing sends the presets you chose to share.

## Updating the plugin

From 1.6 on, the OrcaSlicer page in the 3DVault tab says when your 3DVault server carries a
newer plugin and installs it with **Update plugin**. The old file is kept in the plugin's own
folder (`plugin_data/3dvault/plugin_backups`). Restart OrcaSlicer to use the new version.

