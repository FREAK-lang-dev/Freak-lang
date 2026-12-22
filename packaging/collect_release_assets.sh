#!/usr/bin/env bash
# Usage: collect_release_assets.sh <artifacts directory>
# Turns the downloaded release-build.yml artifacts into publishable assets:
# moves each gated archive to the top of the directory (refusing one that is
# not byte-for-byte what the release gate tested) and writes SHA256SUMS, which
# install.sh and install.ps1 verify against. Shared by release.yml and
# dev-release.yml.
set -euo pipefail
cd "$1"

for dir in freak-*/; do
  target=$(basename "$dir")
  if echo "$target" | grep -q windows; then
    archive="$target.zip"
  else
    archive="$target.tar.gz"
  fi
  test -s "$dir/$archive"
  sidecar="$dir/$archive.tested.sha256"
  test -s "$sidecar"
  expected=$(awk '{print $1}' "$sidecar")
  actual=$(sha256sum "$dir/$archive" | awk '{print $1}')
  test "$actual" = "$expected"
  mv "$dir/$archive" "$archive"
  mv "$sidecar" "$archive.tested.sha256"
done
ls -la ./*.tar.gz ./*.zip 2>/dev/null || true

: > SHA256SUMS
# Release downloads are flattened to their basenames by GitHub.
# Record those exact public asset names, not artifact-directory paths.
# Release assets sit at most one directory deep (archives here,
# standalone binaries and editor packages in their artifact folder).
# Deeper files are archive payload (freak/v4/freak-v4, ...) or
# gate evidence, which are not assets and repeat per platform.
while IFS= read -r -d '' file; do
  hash=$(sha256sum "$file" | awk '{print $1}')
  printf '%s  %s\n' "$hash" "$(basename "$file")" >> SHA256SUMS
done < <(find . -maxdepth 2 -type f \( -name "freak-*" -o -name "hangar-*" \) \
  ! -name "*.tested.sha256" ! -path "./v35-http-release-*" -print0)

# The standalone compatibility path downloads the tagged manifest
# and its raw payload files.  Bind those bytes to this release too.
payload_root="freak-linux-x64/freak"
manifest="$payload_root/distribution-files.manifest"
test -s "$manifest"
printf '%s  %s\n' "$(sha256sum "$manifest" | awk '{print $1}')" \
  "raw/packaging/distribution-files.manifest" >> SHA256SUMS
while IFS='|' read -r source destination || [[ -n "$source$destination" ]]; do
  source=${source%$'\r'}
  destination=${destination%$'\r'}
  if [[ -z "$source" || "$source" == \#* ]]; then continue; fi
  test -s "$payload_root/$destination"
  printf '%s  %s\n' "$(sha256sum "$payload_root/$destination" | awk '{print $1}')" \
    "raw/$source" >> SHA256SUMS
done < "$manifest"
sort -k2,2 -o SHA256SUMS SHA256SUMS
duplicate=$(awk '{count[$2] += 1} END {for (name in count) if (count[name] != 1) print name}' SHA256SUMS)
test -z "$duplicate" || { echo "::error::duplicate checksum asset(s): $duplicate"; exit 1; }
cat SHA256SUMS
