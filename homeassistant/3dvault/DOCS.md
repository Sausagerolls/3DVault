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

## Keeping the library on a USB drive

Home Assistant OS mounts USB drives by itself, under `/media/<drive name>`. To keep the library
on one, open 3DVault's **Settings > System > Storage** (admins only):

1. Plug the drive into the Home Assistant machine and press **Refresh**. Each drive shows its
   free space and file system.
2. Press **Use This Drive**. 3DVault copies the library and inbox to `3dvault/` on the drive,
   reads every copied file back to check it, then switches over. The library stays usable while
   it copies; uploads and changes pause for a moment at the end. Large libraries take a while.
3. The copy on the internal storage is kept. Once you're happy, press **Delete Old Copy** to free
   the space.

**Move Back to Internal Storage** does the same in the other direction.

While the drive is unplugged, every page shows a banner. Models can still be browsed, but files
can't be opened, uploaded or printed, and queued prints and background jobs wait. Nothing is
marked missing or deleted, and nothing is written to where the drive was mounted. Plug it back
in and everything carries on. 3DVault recognises the drive by a small `.3dvault-drive` file at
its top, so renaming the drive is fine.

If the drive is lost or broken, **Stop Using This Drive** goes back to the internal storage
without copying, using the old copy if it wasn't deleted. Delete Old Copy is refused while the
drive is unplugged, since that copy may be the only one.

Things to know:

- Home Assistant backups don't include the drive. Back it up separately.
- FAT32 drives can't hold files over 4 GB. exFAT, NTFS or ext4 are better.
- A drive chosen here takes the place of the `library_folder` and `inbox_folder` options.
- Only Home Assistant OS mounts drives this way. On other installs the Storage page finds none.

## Mac, iPhone and iPad apps, slicers and printers

The sidebar page goes through Home Assistant. The apps, slicers and printers connect to
3DVault directly on port 8000 of your Home Assistant machine, for example
`http://homeassistant.local:8000`.

- In the apps, enter that address as the server.
- To send prints from OrcaSlicer, use the print host address shown in 3DVault's settings.
- The OrcaSlicer plugin (OrcaSlicer 2.5 and later, `3dvault.py` on the GitHub release) shows
  the filament a sliced plate needs beside the spools loaded in your printers. Give it the same
  address and the print host API key.

The add-on uses the host network, so that 3DVault can find Bambu Lab printers and cameras on
your network. Port 8000 must be free on the Home Assistant machine.

## USB cameras

A USB webcam plugged into the Home Assistant machine (a Raspberry Pi, say) can watch a printer.
Plug it in and restart the add-on, then edit the printer in Settings > Printers and use
**Add camera**. The cameras plugged into the machine are listed under the address; pick one,
press **Test** and save. It then shows on the printer's card next to the printer's own camera.

- Webcams that send MJPEG, which is most of them, work best. Ones that only send raw YUYV are
  converted on the server, which is hard work for a Raspberry Pi: keep those at a low frame
  rate and resolution.
- A camera can only be read by one program at a time, so it can't also be used by another
  add-on.
- Raspberry Pi camera modules on the ribbon cable aren't supported; they need libcamera.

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
