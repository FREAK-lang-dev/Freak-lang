#!/usr/bin/env bash
# Usage: stamp_package_manifests.sh <version> <repository checkout> <artifacts directory>
# Writes the real archive checksums from SHA256SUMS into the Homebrew, Scoop
# and WinGet files and puts the finished set in <artifacts>/package-manager.
# Runs after collect_release_assets.sh. Shared by release.yml and
# release-prebuild.yml, so a prebuild finds a broken manifest before the tag.
set -euo pipefail
VERSION=$1
repo=$2
artifacts=$3

HASH_MACOS=$(awk '$2 == "freak-macos-arm64.tar.gz" {print $1}' "$artifacts/SHA256SUMS")
HASH_LINUX_X64=$(awk '$2 == "freak-linux-x64.tar.gz" {print $1}' "$artifacts/SHA256SUMS")
HASH_LINUX_ARM64=$(awk '$2 == "freak-linux-arm64.tar.gz" {print $1}' "$artifacts/SHA256SUMS")
HASH_WIN=$(awk '$2 == "freak-windows-x64.zip" {print $1}' "$artifacts/SHA256SUMS")
for hash in "$HASH_MACOS" "$HASH_LINUX_X64" "$HASH_LINUX_ARM64" "$HASH_WIN"; do
  if [ -z "$hash" ]; then
    echo "::error::missing distribution checksum"
    exit 1
  fi
done
sed -i "s/HOMEBREW_SHA256_MACOS_ARM64_PLACEHOLDER/$HASH_MACOS/g" "$repo/packaging/homebrew/freak.rb"
sed -i "s/HOMEBREW_SHA256_LINUX_X64_PLACEHOLDER/$HASH_LINUX_X64/g" "$repo/packaging/homebrew/freak.rb"
sed -i "s/HOMEBREW_SHA256_LINUX_ARM64_PLACEHOLDER/$HASH_LINUX_ARM64/g" "$repo/packaging/homebrew/freak.rb"
sed -i "s/SCOOP_HASH_PLACEHOLDER/$HASH_WIN/g" "$repo/packaging/scoop/freak.json"
sed -E -i "s/version \"[0-9]+\.[0-9]+\.[0-9]+\"/version \"$VERSION\"/" "$repo/packaging/homebrew/freak.rb"
sed -E -i "s/\"version\": \"[0-9]+\.[0-9]+\.[0-9]+\"/\"version\": \"$VERSION\"/" "$repo/packaging/scoop/freak.json"
sed -E -i "s#/download/v[0-9]+\.[0-9]+\.[0-9]+/#/download/v$VERSION/#" "$repo/packaging/scoop/freak.json"
# Patch the winget manifest for the version we're releasing.
# Manifests live under packaging/winget/manifests/F/FREAK/freak/<VERSION>/
# and must exist before release; commit a new dir per bumped version.
WINGET_DIR="$repo/packaging/winget/manifests/F/FREAK/freak/$VERSION"
for manifest in FREAK.freak.yaml FREAK.freak.installer.yaml FREAK.freak.locale.en-US.yaml; do
  if [ ! -f "$WINGET_DIR/$manifest" ]; then
    echo "::error::required WinGet manifest missing: $WINGET_DIR/$manifest"
    exit 1
  fi
  tr -d '\r' < "$WINGET_DIR/$manifest" | grep -q "^PackageVersion: $VERSION$" || {
    echo "::error::WinGet manifest version mismatch: $manifest"
    exit 1
  }
done
sed -i "s/WINGET_HASH_PLACEHOLDER/$HASH_WIN/g" "$WINGET_DIR/FREAK.freak.installer.yaml"
tr -d '\r' < "$WINGET_DIR/FREAK.freak.installer.yaml" | grep -q "^    InstallerSha256: $HASH_WIN$" || {
  echo "::error::WinGet installer checksum was not patched"
  exit 1
}
if grep -R -q 'PLACEHOLDER' "$WINGET_DIR"; then
  echo "::error::unresolved WinGet placeholder"
  exit 1
fi
mkdir -p "$artifacts/package-manager/winget"
cp "$repo/packaging/homebrew/freak.rb" "$artifacts/package-manager/freak.rb"
cp "$repo/packaging/scoop/freak.json" "$artifacts/package-manager/freak.json"
# A WinGet submission is a version, installer, and locale manifest
# set. Publish the complete validated set with the patched hash.
cp "$WINGET_DIR"/*.yaml "$artifacts/package-manager/winget/"
echo "Checksums injected for $VERSION"
cat "$repo/packaging/scoop/freak.json"
