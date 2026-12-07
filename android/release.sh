#!/bin/bash
# Builds the signed Android app for a version tag and attaches 3DVault-<version>.apk and its
# .sha256 to that tag's GitHub release, where the app's updater finds it.
#
# Signing happens only on this Mac: the release key never goes to GitHub. The key and its
# password are read from ~/Library/Android-tools/release (or VAULT_RELEASE_DIR).
#
#   android/release.sh v1.7.1
set -euo pipefail

TAG="${1:?usage: android/release.sh vX.Y.Z}"
VERSION="${TAG#v}"
KEYS="${VAULT_RELEASE_DIR:-$HOME/Library/Android-tools/release}"
# SHA-256 of the release signing certificate. Installed apps refuse updates signed with any
# other key, so a build signed differently is never uploaded.
CERT_SHA256=df3b5975826e7d0e3f45413fe0304c1546234d76ecbd9233afb6d380099f251d

cd "$(dirname "$0")"
[ -f "$KEYS/3dvault-release.jks" ] || { echo "No release key in $KEYS" >&2; exit 1; }
git rev-parse -q --verify "refs/tags/$TAG" >/dev/null || { echo "No tag $TAG" >&2; exit 1; }
if [ "$(git rev-parse "$TAG^{commit}")" != "$(git rev-parse HEAD)" ]; then
  echo "HEAD isn't $TAG. Check out the tag first, so the APK matches the release." >&2
  exit 1
fi

[ -f "$HOME/Library/Android-tools/env.sh" ] && source "$HOME/Library/Android-tools/env.sh"
BUILD="${VAULT_ANDROID_BUILD:-$PWD/app/build}"
PASSWORD="$(cat "$KEYS/keystore-password.txt")"

VAULT_KEYSTORE="$KEYS/3dvault-release.jks" VAULT_KEYSTORE_PASSWORD="$PASSWORD" VAULT_KEY_PASSWORD="$PASSWORD" \
  ./gradlew -q ${VAULT_ANDROID_BUILD:+--project-cache-dir "$VAULT_ANDROID_BUILD/.gradle"} \
  clean assembleRelease -PvaultVersion="$VERSION"

OUT="$(mktemp -d)"
APK="$OUT/3DVault-$VERSION.apk"
cp "$BUILD/app/outputs/apk/release/app-release.apk" "$APK"

APKSIGNER="$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)/apksigner"
DIGEST="$("$APKSIGNER" verify --print-certs "$APK" | sed -n 's/^Signer #1 certificate SHA-256 digest: //p')"
[ "$DIGEST" = "$CERT_SHA256" ] || { echo "APK signed with the wrong key ($DIGEST)" >&2; exit 1; }

(cd "$OUT" && shasum -a 256 "3DVault-$VERSION.apk" > "3DVault-$VERSION.apk.sha256" && cat "3DVault-$VERSION.apk.sha256")

# The server image workflow makes the release when the tag is pushed; make it here if it hasn't yet.
gh release view "$TAG" >/dev/null 2>&1 \
  || gh release create "$TAG" --verify-tag --generate-notes --title "3DVault $VERSION" \
  || gh release view "$TAG" >/dev/null
gh release upload "$TAG" "$APK" "$APK.sha256" --clobber
rm -rf "$OUT"
echo "Attached 3DVault-$VERSION.apk to $TAG"
