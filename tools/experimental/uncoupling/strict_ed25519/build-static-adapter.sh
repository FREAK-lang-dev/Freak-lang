#!/bin/bash
# Review/test build only: do not install or activate this adapter.
# Authenticate upstream's detached publisher signature separately before
# making the exact archive available here. The digest below is an intentional
# security pin; changing vendor sources requires requalification and review.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
tarball=$(realpath -- "${1:?release archive preverified against the publisher GPG key required}")
out=$(realpath -m -- "${2:?fresh build directory required}")
if (( $# > 3 )) || [[ -n ${3:-} && ${3:-} != --with-test-bridge ]]; then
  echo 'usage: build-static-adapter.sh archive fresh-output [--with-test-bridge]' >&2
  exit 2
fi
expected=adbdd8f16149e81ac6078a03aca6fc03b592b89ef7b5ed83841c086191be3349
# Pinned upstream source release and its published epoch for deterministic
# archives. Update both with a reviewed libsodium revision, never per build.
vendor_version=1.0.22
source_epoch=1775774793
[[ $(uname -sm) == 'Linux x86_64' && $(sha256sum < "$tarball" | cut -d' ' -f1) == "$expected" ]]
mkdir -- "$out"
tar -xzf "$tarball" --directory "$out" --no-same-owner --no-same-permissions
vendor="$out/libsodium-$vendor_version"
# Do not inherit caller CFLAGS/CPPFLAGS/MAKEFLAGS (or a foreign PATH) into the
# pinned backend. ED25519_COMPAT must remain disabled for canonical scalar S.
run_env=(/usr/bin/env -i PATH=/usr/bin:/bin LC_ALL=C TZ=UTC
         "SOURCE_DATE_EPOCH=$source_epoch"
         CC=/usr/bin/gcc AR=/usr/bin/ar RANLIB=/usr/bin/ranlib
         CPPFLAGS=-UED25519_COMPAT)
(
  cd -- "$vendor"
  "${run_env[@]}" "CFLAGS=-O2 -g0 -fPIC -ffunction-sections -fdata-sections -ffile-prefix-map=$PWD=/libsodium" \
    ./configure --disable-shared --enable-static --disable-minimal --disable-asm > "$out/vendor-configure.log" 2>&1
  "${run_env[@]}" /usr/bin/make -j2 -C src/libsodium > "$out/vendor-make.log" 2>&1
)
archive="$vendor/src/libsodium/.libs/libsodium.a"
cd -- "$out"
build_dso() {
  local source=$1 exports=$2 name=$3
  "${run_env[@]}" /usr/bin/gcc -std=c17 -O2 -g0 -fPIC -fvisibility=hidden \
    -fstack-protector-strong -D_FORTIFY_SOURCE=2 -ffunction-sections -fdata-sections \
    -Wall -Wextra -Werror -I "$vendor/src/libsodium/include" -c "$here/$source" -o "$name.o"
  "${run_env[@]}" /usr/bin/gcc -shared -pthread \
    -Wl,-z,defs,-z,relro,-z,now,-z,noexecstack,--gc-sections,--exclude-libs,ALL \
    -Wl,"--version-script=$here/$exports",-Map="$name.map" \
    -o "$name.before-strip.so" "$name.o" "$archive"
  /usr/bin/strip --strip-unneeded -o "$name.so" "$name.before-strip.so"
  local needed
  needed=$(/usr/bin/readelf -d "$name.so" | sed -n 's/.*(NEEDED).*\[\(.*\)\].*/\1/p')
  if [[ $needed != libc.so.6 ]]; then
    echo "$name: expected only libc as a dynamic dependency, got: $needed" >&2
    exit 1
  fi
}
build_dso verify.c exports.map verifier
if [[ ${3:-} == --with-test-bridge ]]; then
  build_dso verify-test-bridge.c test-exports.map verifier-test
fi
sha256sum "$archive" verifier.so
stat -c '%s B %n' "$archive" verifier.so
