# App Store listing

Copy these into App Store Connect. Both apps share the same text unless noted.

## Name and subtitle

- **Name:** 3DVault
  - App Store Connect rejects names that are already taken. Fallback: "3DVault: 3D Print Library".
- **Subtitle (30 characters max):** Your self-hosted print library

## Categories and pricing

- **Primary category:** Productivity
- **Secondary category:** Utilities
- **Price:** Free
- **Age rating:** 4+. Answer "None" to every content question. Unrestricted web access: No.

## URLs

- **Privacy policy:** https://github.com/Sausagerolls/3DVault/blob/main/PRIVACY.md
- **Support:** https://github.com/Sausagerolls/3DVault/issues
- **Marketing (optional):** https://github.com/Sausagerolls/3DVault

## Promotional text (170 characters max)

Organise every 3D print file on your own server, send prints to your printers and watch them live. No cloud and no account with us.

## Description

3DVault is the companion app for 3DVault, a free, open-source library and print manager for your 3D printing files that runs on your own server, NAS or Docker host.

Requires a 3DVault server. Setup instructions are at github.com/Sausagerolls/3DVault.

BROWSE AND FIND
• Every STL, 3MF, OBJ, STEP and G-code file in one place
• Real 3D previews you can spin, zoom and view full screen
• Search by name, tag or file, and filter by category, status, rating or favourite
• Collections, including smart collections that update themselves

ORGANISE
• Nested categories, tags and flags such as "To print" and "Printed"
• Rate models and keep notes
• Edit many models at once
• Pin your favourite collections and tags to the sidebar

UPLOAD FROM ANYWHERE
• Upload single files, whole folders or zip archives
• Share files from other apps straight into your library (iPhone and iPad)
• Add photos of your prints from the camera or your photo library (iPhone and iPad)
• Watch a folder and upload anything saved into it (Mac)
• Duplicate files are detected and skipped

PRINT AND WATCH
• Send prints straight to Bambu Lab (LAN mode), Klipper, Prusa and OctoPrint printers on your network, with no cloud account
• Your server slices STL, 3MF and STEP files with OrcaSlicer, with a layer-by-layer preview
• A queue per printer that waits until you've cleared the bed; reorder it and retry failed prints
• Live progress, layers, temperatures and estimated finish time
• Printer cameras and network cameras, full screen
• Pause or stop a print, and switch the printer off through Home Assistant when it finishes
• Printer errors explained in plain words
• A Live Activity on the Lock Screen and Dynamic Island (iPhone), and a Home Screen widget with the printer camera
• Open models in Bambu Studio, OrcaSlicer, PrusaSlicer or Cura with one click (Mac)
• Send files to your Mac with AirDrop (iPhone and iPad)
• Keep models offline for when you're away from your server

FILAMENT
• A spool library with colours, materials and costs
• Filament left counts down as you print, split between spools changed partway through

3DVAULT PRO
An optional one-time purchase adds colour themes with matching app icons, an All Printers widget (iPhone and iPad) and a menu bar print monitor (Mac). Everything else is free.

PRIVATE BY DESIGN
Your files and printers stay on your own network. The app has no accounts with us, no analytics and no tracking.

## Keywords (100 characters max, comma separated, no spaces)

3d print,stl,3mf,slicer,printables,thingiverse,gcode,model,library,bambu,prusa,orca,self-hosted,nas

## What's new (first release)

First release.

## App Review notes

Paste this into App Review Information > Notes, after filling in the demo details:

> 3DVault is a client for a self-hosted server (https://github.com/Sausagerolls/3DVault). A demo server and account are provided below; enter the server address on the sign-in screen.
>
> Server: https://demo3dvault.giantmushroom.studio
> Username: <DEMO USERNAME>
> Password: <DEMO PASSWORD>
>
> NSAllowsArbitraryLoads: users run the server on their own home network or VPN, usually at a plain-HTTP IP address or local hostname that cannot have a public TLS certificate. The app only connects to the server address the user enters.
>
> To test sharing on iPhone/iPad: open an STL file in Files, tap Share, and choose 3DVault.
>
> To test 3DVault Pro: open Settings (the gear at the top of the sidebar) and tap the 3DVault Pro banner, or on the Mac choose 3DVault > Settings > Pro. Pro is a one-time, non-consumable purchase that adds accent colours with matching app icons, the All Printers widget (iPhone and iPad) and a menu bar print monitor (Mac). Restore Purchase is on the same screen. Everything else in the app is free.
>
> To test printing without a 3D printer: the demo server has a simulated printer called "Demo A1 mini". Open any model, tap Print, keep the default settings and tap Slice, then Print. The Printers screen (in the sidebar) shows the simulated print's progress and camera, and Pause/Stop work. After a print finishes, tap Bed Cleared to let the next queued print start. Real printers are added by the server owner on their own network.

Also fill in the sign-in fields under "Sign-in required" with the same demo account.
