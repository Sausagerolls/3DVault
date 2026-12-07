# 3DVault for Android

Native Android app (Kotlin, Jetpack Compose, Material 3) for Android 10 and later, phones,
foldables and tablets. The plan and feature checklist are in [docs/android-plan.md](../docs/android-plan.md).

## Build

Needs JDK 21 and the Android SDK (platform 37.2, build-tools 36 or later). Then:

```sh
cd android
./gradlew assembleDebug
```

To keep the SDK, Gradle cache and build output off the main disk, point these at another drive
before building:

```sh
export JAVA_HOME=/path/to/jdk-21/Contents/Home
export ANDROID_HOME=/path/to/android-sdk
export GRADLE_USER_HOME=/path/to/gradle
export VAULT_ANDROID_BUILD=/path/to/build/3dvault   # build output, read by build.gradle.kts
./gradlew --project-cache-dir "$VAULT_ANDROID_BUILD/.gradle" assembleDebug
```

Debug builds install as "3DVault" alongside a release build (package `com.vault3d.app.debug`) and
don't update themselves.

## Versions and releases

The version comes from `homeassistant/3dvault/config.yaml`, or from `-PvaultVersion=v1.2.3` in CI,
so the app shares one version number with the server and add-on. `versionCode` is
major × 10000 + minor × 100 + patch.

Release builds are signed only when `VAULT_KEYSTORE`, `VAULT_KEYSTORE_PASSWORD`,
`VAULT_KEY_ALIAS` and `VAULT_KEY_PASSWORD` are set. `release.sh vX.Y.Z` sets them from the key
kept on the Mac, builds the tag, checks the signing certificate and attaches the APK to the
GitHub release. The key never goes to GitHub.

## Layout

- `api/`: the REST client and models, ported from `VaultKit`.
- `data/`: the signed-in session (token encrypted with the Android Keystore), settings, and
  network discovery of servers (`_3dvault._tcp`).
- `update/`: checking GitHub releases and installing updates.
- `ui/`: Compose screens.
