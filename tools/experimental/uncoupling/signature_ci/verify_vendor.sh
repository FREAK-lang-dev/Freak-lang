#!/usr/bin/env bash
# Authenticate a fixed upstream release. No keyring or system installation changes.
set -euo pipefail
export LC_ALL=C
readonly here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly publisher="$here/fixtures/libsodium-publisher.asc"
# Intentionally pinned supply-chain policy. Replace only with reviewed upstream release/key evidence.
readonly version=1.0.22
readonly release="libsodium-$version.tar.gz"
readonly source_sha=adbdd8f16149e81ac6078a03aca6fc03b592b89ef7b5ed83841c086191be3349
readonly signature_sha=350191b0a5545158716e0e52f249c1511e203972edd61a7a2fec3d03653ea8a7
readonly publisher_sha=ddd820fc4097db9d7aed729643e6c3135e20643110dd1e2ace7c42c04358f825
readonly publisher_primary=54A2B8892CC3D6A597B92B6C210627AABA709FE1
readonly publisher_signer=0C7983A8FD9A104C623172CB62F25B592B6F76DA
readonly upstream=https://download.libsodium.org/libsodium/releases
if (( $# < 1 || $# > 2 )); then
  echo "usage: verify_vendor.sh NEW_WORK_DIRECTORY [LOCAL_SIGNED_VENDOR_INPUTS_DIR]" >&2
  exit 2
fi
readonly dest="$(realpath -m -- "$1")"
mkdir -m 700 -- "$dest"
if (( $# == 2 )); then
  cp -- "$2/$release" "$2/$release.sig" "$dest/"
else
  for name in "$release" "$release.sig"; do
    curl -q --proto '=https' --proto-redir '=https' --fail --silent --show-error \
      --location --connect-timeout 10 --max-time 60 --output "$dest/$name" "$upstream/$name"
  done
fi
printf '%s  %s\n' "$source_sha" "$dest/$release" "$signature_sha" "$dest/$release.sig" \
  "$publisher_sha" "$publisher" | sha256sum --strict -c >&2

readonly home="$dest/gnupg"
mkdir -m 700 -- "$home"
gpg --batch --homedir "$home" --no-autostart --import-options import-export \
  --import "$publisher" > "$home/vendor.gpg"
gpg --batch --homedir "$home" --no-autostart --no-default-keyring \
  --keyring "$home/vendor.gpg" --trust-model always --status-fd 1 \
  --verify "$dest/$release.sig" "$dest/$release" > "$dest/gpg-status.log"
awk -v signer="$publisher_signer" -v primary="$publisher_primary" '
  $2 == "VALIDSIG" { valid++; if ($3 == signer && $NF == primary) expected++ }
  $2 ~ /^(EXPSIG|EXPKEYSIG|REVKEYSIG|BADSIG|ERRSIG|KEYEXPIRED|SIGEXPIRED|NO_PUBKEY)$/ { bad++ }
  END { if (valid != 1 || expected != 1 || bad) exit 1 }
' "$dest/gpg-status.log"
printf '%s\n' "$dest/$release"
