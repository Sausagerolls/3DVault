# Android app plan

A native Android app with the same features as the iPhone and iPad app, installed and updated
straight from this repository's GitHub releases instead of a store.

Status: planned. Work starts once an external drive is connected for the Android SDK, Gradle
cache and emulator (see [Setup](#setup-on-the-mac)).

## Decisions

| | Choice | Why |
|---|---|---|
| Language and UI | Kotlin, Jetpack Compose, Material 3 | Native, and the closest match to SwiftUI, so screens can follow the iOS views one for one. |
| Devices | Android 10 (API 29) and later, phones and tablets | Covers nearly every phone in use. Tablets get the two-pane layout and the plate editor, as iPad does. |
| Networking | OkHttp, Retrofit, kotlinx.serialization | Mirrors `VaultKit/APIClient.swift`: the same `/api/v1` calls, bearer token, multipart uploads with progress. |
| Sign-in token | Android Keystore (encrypted DataStore) | Equivalent of `Keychain.swift`. |
| Offline copies | Room for model records, app files directory for downloads | Equivalent of `FileCache.swift` and the offline library. |
| Images | Coil | Thumbnails with a disk cache, like `ThumbnailLoader.swift`. |
| 3D preview | SceneView (Google Filament) loading the server's GLB previews | The server already makes GLB previews for the iOS app (`GLB.swift`, `MeshScene.swift`). |
| Plate editor | WebView with the server's editor, signed in with the device token | Same approach as `Shared/Printing/PrepareView.swift`. |
| Background work | WorkManager | Periodic print checks and update checks, with no push service (no data passes through anyone else's server). |
| Updates | GitHub releases, installed with `PackageInstaller` | See [Updates from GitHub](#updates-from-github). |

## Project layout

```
android/
  settings.gradle.kts, build.gradle.kts, gradle/libs.versions.toml
  app/                 Compose UI, navigation, widgets, share target, updater
  core/api/            API client and models (port of VaultKit)
  core/data/           Room database, file cache, settings, sign-in storage
  core/print/          Print tracking, notifications, alarms
```

Build with `./gradlew assembleDebug`. Release builds are made by CI only (see below).

## Feature parity checklist

Taken from the iOS app (`ios/App`, `Shared`, `VaultKit`, `ios/Widgets`, `ios/Share`).

### Sign-in and server
- Server address and sign-in; token stored securely; sign out with confirmation.
- Find servers on the network by themselves using the server's mDNS announcement
  (`_3dvault._tcp`) with `NsdManager`, so the address doesn't need typing.
- Offline mode when the server can't be reached, showing models kept offline.

### Library
- Navigation drawer (phone) or permanent side pane (tablet) with sections, pinned items,
  collections, categories as a tree, and tags.
- Pin and unpin; new, rename, move and delete categories (with subcategories); new, rename,
  share and delete collections; smart collections from the current filters, with the
  "only in this category or all categories" choice; rename and delete tags.
- Search, sort, filters, pull to refresh, endless scrolling, grid of cards with status pills,
  favourite and rating.
- Touch and hold a model: spinning 3D preview plus actions (share, keep offline, favourite,
  status, category, collection, trash).
- Select several models and apply bulk actions (the iOS `BulkSheet`).

### Model page
- 3D viewer with the file filmstrip, files list with download and delete, download all (zip).
- Print photos from the gallery or the camera; the first becomes the cover.
- Details, edit, category, tags editor, status, rating, favourite, flags, print history.
- Share the printable files (slicer project if there is one, otherwise every mesh) through the
  Android share sheet, which includes Quick Share for sending to another device.

### Upload
- Pick files or a whole folder with the system picker (Storage Access Framework, which also
  reaches Google Drive and SMB providers), then the same review and grouping step as iOS.
- Share target: "Share to 3DVault" from a browser download, Files, Gmail or Photos, and
  "Open with 3DVault" for STL, 3MF, OBJ, STEP and ZIP files.
- Uploads continue in the background with a progress notification.

### Printers
- Printer cards: status, progress, time left, finish time, temperatures, alerts, active job.
- Cameras: the printer's own and network cameras, switching between them, full screen.
- Pause, resume, stop, power off after this print, Home Assistant switches, bed cleared. Pause,
  stop and turning a power switch off ask first.
- Queue: view, reorder, remove, add a file to the queue.
- Spools: load a spool, the spool library.
- Printer setup for admins (`PrinterSetupView`), plate cycler settings.

### Print sheet
- Choose the file or plate, slice on the server, layer preview, filament slot (AMS) mapping, then
  send or queue. The plate editor opens on tablets, as on iPad.

### Following prints (no push service)
- Done (1.9.1): one ongoing notification for every print in progress, counting down to the
  next finish. A single print shows a progress bar (Android 16 progress style, asking to be a
  Live Update); several show a line per printer, the ones needing someone first. Equivalent of
  the Live Activity, which also has a row per printer when several are running.
- Done (1.9.1): a notification when each print finishes or fails. Still to do: one scheduled for
  the estimated finish.
- Optional alarm for the finish that rings through Do Not Disturb (`AlarmManager.setAlarmClock`
  with a full-screen alarm screen), moved as the estimate changes. Equivalent of `PrintAlarms`.
- "Follow all prints", including ones started elsewhere (setting, on by default).
- WorkManager checks every 15 minutes while prints are running (Android's minimum), and the app
  checks whenever it's open.

### Widgets
- Printer widget with a chosen printer (Jetpack Glance), equivalent of `PrinterWidget`.
- Print progress widget, equivalent of the Live Activity widget.

### Settings
- Account, appearance (system, light, dark), follow all prints, library options, clear download
  cache, sign out, and the update settings below.

## Updates from GitHub

### Releases
- Every `v*` tag already makes a GitHub release (the add-on and HACS use them). A new job in
  `android/release.sh vX.Y.Z`, run on the Mac at that tag, builds the signed release APK and
  attaches `3DVault-<version>.apk` and `3DVault-<version>.apk.sha256` to that release. One version number
  covers the server, add-on, integration and Android app.
- `versionName` comes from the tag; `versionCode` is computed from it (for example
  1.7.0 = 10700), so every release is an upgrade.
- Running the script again re-attaches the APK (`--clobber`).

### Signing key
- One release key, made once with `keytool`, kept by you and backed up somewhere safe (a password
  manager). It stays on the Mac (`~/Library/Android-tools/release`) and never goes to GitHub,
  neither the repository nor Actions secrets, so releases are signed locally.
- If it is lost, installed copies can't be updated and everyone must uninstall and reinstall.

### In the app
1. On launch and once a day (WorkManager), ask
   `https://api.github.com/repos/Sausagerolls/3DVault/releases/latest` (no account needed; well
   within GitHub's 60 requests an hour limit). Releases marked as pre-releases are skipped unless
   a "Beta updates" setting is on.
2. If its version is newer than the installed one and it has an APK attached, show "Update
   available" with the release notes, as a banner in the app and a notification.
3. On "Install", download the APK to the app's cache, check its SHA-256 against the `.sha256`
   file, and check that it is signed with the same certificate as the running app.
4. Install with a `PackageInstaller` session. Android shows its own confirmation. The first time,
   Android asks you to allow "Install unknown apps" for 3DVault, and the app links straight to
   that setting.
5. Settings show the installed version, "Check for updates", automatic checks on or off, and
   beta updates on or off.

Notes:
- Android itself refuses an update signed with a different key, so a tampered APK can't replace
  the app. The app's own signature and checksum checks catch it earlier with a clear message.
- From Android 12, once 3DVault has installed an update itself, later updates can install with
  less prompting (`setRequireUserAction`). Android decides when that applies.
- First install: download the APK from the GitHub release page on the phone and open it. The
  README will say how.

## Phases

1. **Foundation:** Gradle project, API client, sign-in with discovery, library grid, model page
   without 3D, CI building debug APKs on pull requests and pushes.
2. **Updater and releases:** signing key, release job attaching APKs, in-app update check and
   install. Done early so every later build reaches your phone by itself.
3. **Library parity:** sidebar, organising, smart collections, bulk actions, touch and hold
   preview, 3D viewer, photos, sharing.
4. **Upload:** picker, folders, review step, share target, background uploads.
5. **Printers:** cards, cameras, controls with confirmations, queue, spools, Home Assistant
   switches, printer setup.
6. **Print sheet:** slicing, layer preview, slot mapping, plate editor on tablets.
7. **Following prints:** notifications, Live Updates, alarms, background checks.
8. **Widgets, offline mode, settings, tablet layout polish.**
9. **Testing and release:** run against 3DVault-Demo and a local server with made-up data, on the
   emulator and a real phone; then tag a release.

## Setup on the Mac

The SDK, Gradle cache and emulator need roughly 15 GB, so they go on the external drive:

```sh
export ANDROID_HOME=/Volumes/<drive>/android-sdk
export ANDROID_AVD_HOME=/Volumes/<drive>/android-avd
export GRADLE_USER_HOME=/Volumes/<drive>/gradle
brew install --cask temurin@21          # Java for Gradle (about 300 MB on the Mac)
# Android command-line tools unpacked into $ANDROID_HOME/cmdline-tools/latest, then:
sdkmanager "platform-tools" "platforms;android-36" "build-tools;36.0.0" \
           "emulator" "system-images;android-36;google_apis;arm64-v8a"
```

Android Studio isn't needed; the command-line tools and Gradle are enough. A real phone can be
used over Wi-Fi with `adb pair` instead of, or as well as, the emulator.

Until the drive is connected, CI on GitHub can build the app (GitHub's runners have the SDK), so
code can be written and compiled without anything installed here. Running and testing it still
needs a phone or the emulator.

## Devices

Tested on a Samsung phone, but it must work on any Android phone or tablet from Android 10 up:

- Stick to standard Android APIs and Material 3. No Samsung-only features.
- Handle what Samsung's One UI does differently: its aggressive battery management (ask to be
  excluded from "Sleeping apps" for print tracking, and explain why), its own app-install prompt
  for "Install unknown apps", and edge-to-edge layouts with its gesture bar.
- Test on the emulator at small phone, large phone, foldable and tablet sizes, at Android 10 and
  the newest version, as well as on the Samsung phone.
- Layouts follow window size classes (compact, medium, expanded), not device models, so foldables
  and tablets get the two-pane layout when unfolded or wide enough.
- Light and dark themes, dynamic colour (Material You) where available, large font sizes and
  TalkBack labels on every control.

## Decided

- An APK is attached to every `v*` release, whether or not the Android app changed.
