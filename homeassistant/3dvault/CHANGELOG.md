# Changelog

## Unreleased

- Update check: once a day the server asks GitHub for the latest 3DVault release, like the Android app. Admins see a banner when a newer one is out, and Settings > System > Software updates shows this server's version, the release notes, how to update (Home Assistant add-on or Docker) and a Check now button. Only the release is asked for; nothing about the server is sent. It can be turned off there.
- OrcaSlicer plugin 1.6.0: the OrcaSlicer page says when the server carries a newer plugin and installs it with one button (the old file is kept in the plugin's folder); restart OrcaSlicer to use it. Plugins before 1.6 can't do this, so install 1.6 once from Settings > Get the apps.

## 1.14.3

- OrcaSlicer plugin 1.5.2: OrcaSlicer doesn't let plugins read its settings file, so 1.5.1 still shared presets into the wrong folder when signed in to OrcaSlicer's cloud. The plugin now takes the folder from OrcaSlicer's log, and no longer asks to read the settings file.

## 1.14.2

- OrcaSlicer plugin 1.5.1: preset sharing uses the preset folder OrcaSlicer actually loads (your account's folder when signed in to OrcaSlicer's cloud), so the spool presets show up. It asks once to read OrcaSlicer's settings file for this.

## 1.14.1

- Fix: OrcaSlicer ignored the filament presets made from the spool library ("invalid version"). They now carry the same version as the presets shared from OrcaSlicer.

## 1.14.0

- Your spools in OrcaSlicer: each kind of spool in the spool library (same brand, material, name
  and colour) gets a filament preset, "3DVault <brand> <material> <name>", based on the closest
  filament in OrcaSlicer's library with the spool's colour, brand and price per kg. The OrcaSlicer
  plugin shares them into every OrcaSlicer, and slicing in 3DVault can use them. Settings you
  change on one in OrcaSlicer, such as temperatures, are kept. A preset goes once all its spools
  are used up or removed, and one you delete in OrcaSlicer stays deleted. How much is left on
  each spool stays in 3DVault.
- OrcaSlicer plugin 1.5: "Use loaded spools on the plate" on the OrcaSlicer page (and "Use
  3DVault's loaded spools" in OrcaSlicer's Plugins window and Speed Dial) sets the plate's
  filaments to the presets of the spools loaded in the printer the printer preset sends to, AMS
  slot 1 as filament 1 and so on. The filament check now matches these presets to their spools
  exactly.

## 1.13.2

- Settings > Get the apps has the OrcaSlicer plugin, served by your 3DVault so it always matches
  the server.
- OrcaSlicer plugin 1.4.2: the 3DVault tab goes straight to 3DVault instead of showing the
  plugin's old page first. That page now only appears when 3DVault can't be reached.

## 1.13.1

- OrcaSlicer plugin 1.4.1: the 3DVault tab opens on a new OrcaSlicer page in the web app's menu
  (only shown inside OrcaSlicer) with the last slice's filament against the loaded spools,
  preset sharing with Share Now and the shared presets, and each printer's loaded spools. The
  menu item shows "!" when a slice needs more filament than is loaded, replacing the Slice button.
- Fixed: files opened in OrcaSlicer whose names had a "+" were saved with "%2B" in the name, and
  the plugin asked for permission to write to /dev/null the first time it opened a file.

## 1.13.0

- Open in OrcaSlicer: each model file OrcaSlicer can load (STL, 3MF, OBJ, STEP, AMF, SVG) has an
  Orca button in the web app that puts it on OrcaSlicer's plate, through OrcaSlicer's own
  orcaslicer:// links.
- OrcaSlicer plugin 1.4: the 3DVault tab shows the 3DVault web app, signed in with the plugin's
  API key, so you can browse the library and open files straight into OrcaSlicer. The filament
  check and preset sharing are under the Slice button at the bottom left.

## 1.12.0

- Shared presets: Settings > Printers in the web app and Printer Setup > Shared Presets in the
  Mac, iPhone and iPad apps list the presets the OrcaSlicer plugin shares, with their settings,
  and can remove one. Slicing in 3DVault can use them too: shared printers, processes and
  filaments appear with the built-in ones.
- OrcaSlicer plugin 1.3: share your printer, process and filament presets between OrcaSlicers
  through 3DVault. Presets made or changed in one OrcaSlicer go to 3DVault, and the others
  bring them in at their next share (restart OrcaSlicer to see them). The later edit wins, and
  a replaced or deleted preset is copied into the plugin's folder first.
- Apps: the print controls on an iPhone show only their symbols, and the Mac speed menu lists
  the speeds straight away.
- OrcaSlicer plugin 1.2: the sliced G-code can be read again on a Mac, and the 3DVault tab
  lists your printers and the spools loaded on each.

## 1.11.1

- Fixed: saving a printer that had never had a plate cycler (such as an A1 mini) failed with
  "The cycler must hold between 1 and 100 plates", in every app. The Mac, iPhone and iPad apps
  now show why a printer couldn't be saved instead of a line at the bottom of the form.
- Android: set night mode hours from the printer card ("Night mode" under the controls).

## 1.11.0

- Night mode: set night hours on a printer (Settings > Printers in the web app, or the printer
  settings in the Mac, iPhone and iPad apps). In those hours a print runs at the slowest speed
  (Silent on a Bambu Lab printer), and when they end it goes back to the speed it had. A print
  started during the night is slowed too. Set a faster speed during the night and that print
  stays at it. The printer card shows when night mode is slowing a print.

## 1.10.0

- Print speed: while a Bambu Lab printer is printing, set its speed to Silent, Standard, Sport
  or Ludicrous from the printer card in the web app, the Mac, iPhone and iPad apps and Android,
  as on the printer's screen. The Home Assistant integration (1.3.1) adds a "Print speed" select.
- OrcaSlicer plugin 1.1: the 3DVault tab now picks up a plain slice. OrcaSlicer only runs the
  plugin's slicing step on export or upload, so the tab now finds the sliced G-code through
  OrcaSlicer's log.

## 1.9.9

- Prints started outside 3DVault on a Bambu Lab printer (from OrcaSlicer, Bambu Studio or
  Bambu Handy) now count their filament. 3DVault copies the print's file from the printer's SD
  card into Print Uploads and takes the filament off the spools as for any other print. For a
  printer with an AMS, each filament is matched to the one slot holding the same material and
  colour.
- A multi-colour print stopped partway takes each colour's real share off its spool, worked
  out from the colour changes in the G-code. Before, every colour was charged the same share.
- Fixed the server running out of memory and stopping when a long print started: working out
  the filament a print had used read its whole G-code into memory at once, which for a
  multi-day print is a gigabyte or more. G-code is now read a line at a time, in the background.
- New OrcaSlicer plugin (OrcaSlicer 2.5 and later): after each slice it shows the filament the
  plate needs beside the spools loaded in your printers, and warns when one is short. Download
  `3dvault.py` from the GitHub release.

## 1.9.8

- Files sliced for one plate of a multi-plate project showed plate 1's picture, so every plate
  sliced from the same project looked the same. They now show the plate they were sliced for.
  Files already uploaded get the right picture when the add-on starts.
- The apps and web page fetch thumbnails again once, to replace the old pictures they kept.

## 1.9.7

- Rename prints in a printer's queue or history, to tell apart prints sent under the same
  name. In the web app, the Mac, iPhone and iPad apps (right-click or swipe a print) and Android.
- Android: load, change or unload the spool in each AMS slot and on the printer's own holder by
  tapping it on the printer card.
- Prints sent from a slicer under a name already used join that earlier upload. The upload now
  shows the newest print's picture, not the first one's.
- Bambu A1 and P1 printers report AMS changes one slot or one detail at a time. Those updates
  are now merged, so a slot no longer loses its material and colour when only one detail changes.
- The log now notes each change of a printer's state and which AMS slots it reports, to help
  track down status updates that arrive late or AMS units that don't show.
- iPhone and iPad: tapping a print notification no longer closes the app, and opens Printers.

## 1.9.6

- Spools in the AMS: each AMS slot can now hold a spool from the spool library, as well as the
  printer's own holder (the external spool). The printer card lists the slots with the colour
  and material the AMS reports, the spool loaded in each and what's left on it, and marks the
  slot feeding the printer. Load or change a slot's spool from the card in the web app and the
  Mac, iPhone and iPad apps; Android shows them.
- A print sent with its filaments mapped to AMS slots takes each filament's share, as the
  slicer worked it out, off the spool in that slot. Swapping a slot's spool partway through a
  print splits the filament between the two spools.
- The queue's warnings and the "load a new spool" prompt when clearing the bed check every
  slot a print uses, and say which slot needs a new spool. The print screen shows the spool
  and what's left in each slot when matching filaments to slots, and warns when one is short.
- A card warns when the AMS reports a different material in a slot, or reports it empty.
- Spools can have a nickname, such as "Red #2", shown in place of the maker and colour to
  tell apart spools that are otherwise alike.

## 1.9.5

- Cameras: a USB webcam plugged into the Home Assistant machine (or the NAS running the Docker
  image) can now watch a printer. When adding a camera to a printer, the web app and the Mac,
  iPhone and iPad apps list the USB cameras the server can see. The add-on now asks Home
  Assistant for access to video devices; restart it after plugging a camera in.

## 1.9.4

- Printers: a Bambu printer switched back on shows as online within seconds of it starting up.
  The server had been waiting up to a minute between attempts to reconnect. A printer switched
  off at the wall is also noticed sooner, in about 15 seconds rather than 45.

## 1.9.3

- Printers: when the next print in the queue needs more filament than is left on the loaded
  spool, the apps say so where they ask you to clear the bed. Confirming the bed is clear asks
  which spool you've loaded (iPhone, iPad and Mac), or whether to start anyway (web and Android).

## 1.9.2

- Spools: what's left on a spool now goes down while a print runs, instead of all at once
  when the print ends. Entering what's left by hand during a print (after weighing the spool,
  say) is no longer counted twice when the print finishes.

## 1.9.1

No server changes; this release carries the Android app.

- Android: print notifications. One ongoing notification shows every print in progress: a
  progress bar for a single print, or a line per printer when several are running, counting
  down to the next finish. Each print that finishes or fails gets its own notification. The app
  checks while it's open and every 15 minutes in the background.
- iPhone: prints running at the same time share one Live Activity, with a row per printer on
  the Lock Screen and the soonest finish (plus a count of the others) in the Dynamic Island.

## 1.9.0

- A light button next to Pause and Stop turns the printer's light on and off, in the web app,
  the iPhone, iPad, Mac and Android apps, and the Home Assistant card. It shows for printers
  that report a light 3DVault can switch: Bambu Lab printers' chamber light.
- The Home Assistant integration (1.3.0) adds a Light entity for each such printer.

## 1.8.1

- Settings > Account has a Get the Apps section with a link to the latest Android release.
  The iPhone, iPad and Mac apps are listed as coming soon until they are on the App Store.

## 1.8.0

- Keep the library on a USB drive: Settings > System > Storage lists the drives plugged into
  the Home Assistant machine. Use This Drive copies the library and inbox to the drive, checks
  every file, and switches over, with the library usable meanwhile. Move Back to Internal
  Storage does the reverse, and the old copy is kept until you delete it.
- While the library drive is unplugged, a banner says so on every page. Models can be browsed,
  and files can't be opened, uploaded or printed. Queued prints and background jobs wait
  rather than fail, and nothing is written where the drive was mounted. A renamed drive is still
  recognised.
- Stop Using This Drive goes back to the internal storage if the drive is lost or broken.

## 1.7.1

- First release of the Android app. Download `3DVault-1.7.1.apk` from this release and open it on
  the phone to install. It finds 3DVault servers on your network, and has the library, model
  pages and a Printers tab with cameras, progress, pause, stop, power off after print and Home
  Assistant switches.
- The Android app updates itself from GitHub releases: it checks once a day, and Settings >
  Updates checks now. Releases are signed on the maintainer's Mac, never on GitHub. Each download is checked against its checksum and the app's signing key
  before it installs.
- No server changes.

## 1.7.0

- The web app works better on phones: the pages are in a tab bar along the bottom, the search
  fills the top bar, a model's name and Print button come straight after its preview, dialogs
  open from the bottom, wide tables scroll sideways, and the plate editor puts its settings
  below the 3D view.
- On touch screens, buttons and fields are larger, the select box shows on every model card, and
  fields no longer zoom the page when tapped.
- It can be added to the home screen and opens full screen.

## 1.6.0

- Power off after this print: a button on each printer with a Home Assistant power switch, in the
  apps, the web app and the Home Assistant card. When the print ends and the nozzle has cooled,
  the printer is turned off, even with prints waiting in the queue, which wait until it's back on.
- Pause, stop, and turning a printer's power switch off ask first, everywhere.
- 3DVault integration 1.2.0: a "Power off after print" switch for each printer.

## 1.5.3

- A printer whose power switch is off shows as offline ("Switched off") straight away, in the
  apps, the web app and Home Assistant, instead of looking online until its connection times out.
- 3DVault integration 1.1.1: the dashboard card loads even when 3DVault was slow to answer while
  Home Assistant started, which showed "Custom element not found: vault3d-card".

## 1.5.2

- 1.5.1 didn't build; this is the same release.

## 1.5.1

- Saving a smart collection lists every filter it will keep, and a smart collection shows the
  filters it matches, so one that matches nothing can be explained (such as a category that was
  still selected when it was saved).

## 1.5.0

- 3DVault announces itself on the local network, so Home Assistant's 3DVault integration finds
  any 3DVault server, not only the add-on. The add-on and a server found both ways show once.
- 3DVault integration 1.1.0: sets up servers found on the network.

## 1.4.0

- New 3DVault integration for Home Assistant (install through HACS from this repository): each
  printer becomes a device with progress, time left, temperatures, spool, cost and queue
  sensors, pause/resume/stop/bed cleared buttons, a spool picker and cameras.
- New dashboard card, `custom:vault3d-card`, added by the integration.
- The add-on announces itself, so Home Assistant offers to set up the integration.

## 1.3.4

- Restoring a print upload from the trash says it went back to Print Uploads.

## 1.3.3

- Same as 1.3.2, whose image didn't finish building. Includes the 1.3.1 and 1.3.2 changes.

## 1.3.2

- Saving a Home Assistant switch confirms it was added, and says when an entity still needs choosing.

## 1.3.1

- Settings > Printers > Home Assistant checks the connection by itself and says what's missing.

## 1.3.0

- Home Assistant switches on printer cards: attach power, light and fan switches to a printer
  in Settings > Printers, and switch them from the web app, Mac app and iPhone app.
- Optional auto-off after a print ends, once the nozzle has cooled and nothing is waiting.
- The add-on connects to Home Assistant by itself; no token needed.

## 1.2.1

- New categories can be made from the library sidebar (+ next to Categories) and from any
  category picker (New category…).

## 1.2.0

- First Home Assistant add-on release.
- Spool library with filament costs, Print Uploads section, queue time estimates.
