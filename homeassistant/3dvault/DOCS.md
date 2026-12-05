# 3DVault

3DVault is a self-hosted library for 3D models, with a print queue, printer cameras and a
filament spool library. This add-on runs the 3DVault server inside Home Assistant.

## First start

1. Start the add-on and open it from the sidebar, or with **Open Web UI**.
2. Create the first account. It becomes the admin account. 3DVault keeps its own accounts:
   signing in to Home Assistant does not sign you in to 3DVault.

## Where files are kept

- **Library:** `/share/3dvault/library` by default. Each model is a folder of files, so the
  library can be browsed over the network with the Samba add-on.
- **Inbox:** `/share/3dvault/inbox` by default. Files copied here are imported automatically.
- **Database, thumbnails and previews:** the add-on's own storage, included in Home Assistant
  backups. Library files are in `/share`, so include the share folder in backups too.

The library and inbox folders can be changed in the add-on's configuration. They must be under
`/share` or `/media`.

## Mac, iPhone and iPad apps, slicers and printers

The sidebar page goes through Home Assistant. The apps, slicers and printers connect to
3DVault directly on port 8000 of your Home Assistant machine, for example
`http://homeassistant.local:8000`.

- In the apps, enter that address as the server.
- To send prints from OrcaSlicer, use the print host address shown in 3DVault's settings.

The add-on uses the host network, so that 3DVault can find Bambu Lab printers and cameras on
your network. Port 8000 must be free on the Home Assistant machine.

## Home Assistant switches

3DVault can switch printer power, lights and fans that Home Assistant controls. Edit a printer
in Settings > Printers and use **Add switch**. Each switch shows as a button on the printer's
card in the web app and the Mac and iPhone apps. A power switch asks before turning off while
the printer is printing.

**Turn off after a print ends** waits the chosen number of minutes, then for the nozzle to cool
below 60 °C. It stays on while prints are waiting in the queue, and a new print cancels it.

Only the switches attached to a printer can be changed from 3DVault.

## Printers in Home Assistant

Install the **3DVault** integration through HACS: add `https://github.com/Sausagerolls/3DVault`
as a custom repository of type Integration, install it and restart Home Assistant. Home
Assistant then finds this add-on by itself under Settings > Devices & services; sign in with
your 3DVault account. Each printer becomes a device, and the **3DVault printer** dashboard card
shows its camera, progress, spool and controls. See the integration's README for details.

## Options

| Option | Meaning |
| --- | --- |
| `library_folder` | Where model folders are kept. |
| `inbox_folder` | Folder checked for new files to import. |
| `trash_days` | Days deleted models stay in the trash. |
| `inbox_poll_seconds` | How often the inbox is checked. |
| `secure_cookies` | Only for reaching port 8000 over HTTPS, through a reverse proxy. |

## Slicing on the server

Server-side slicing uses OrcaSlicer, which is only built for amd64. On a Raspberry Pi or other
aarch64 machine the library, print queue, cameras and spools all work, but models must be
sliced on your computer first.
