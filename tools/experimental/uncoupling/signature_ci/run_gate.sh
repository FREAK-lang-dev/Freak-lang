#!/usr/bin/env bash
# Exact-source strict vector and trust-role gates. Fails rather than skipping unsupported pieces.
set -euo pipefail
export LC_ALL=C TZ=UTC
readonly here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly tools="$(cd -- "$here/.." && pwd)"
if (( $# < 3 || $# > 4 )); then
  printf '%s\n' "usage: run_gate.sh NEW_WORK_DIRECTORY ADAPTER_BUILD_SCRIPT REVIEWED_R15_ADMIT [LOCAL_SIGNED_VENDOR_INPUTS_DIR]" >&2
  exit 2
fi
[[ $(uname -sm) == 'Linux x86_64' ]] || { echo "unsupported strict signature gate target" >&2; exit 1; }
readonly work="$(realpath -m -- "$1")"
readonly builder="$(realpath -- "$2")"
readonly admit="$(realpath -- "$3")"
# This is the exact independently reviewed R1.5 dependency/policy fixture, not an observed hash.
readonly expected_admit=3278e866b9a3b1b06a35d2e84e00c6724220c335a7cd9a4ab65fb8a347087da3
printf '%s  %s\n' "$expected_admit" "$admit" | sha256sum --strict -c
test -f "$builder"
test -f "$tools/run-strict-trust-tests.py"
mkdir -m 700 -- "$work"
vendor_args=("$work/vendor")
if (( $# == 4 )); then vendor_args+=("$4"); fi
archive="$(bash "$here/verify_vendor.sh" "${vendor_args[@]}")"
bash "$builder" "$archive" "$work/build" --with-test-bridge
readonly verifier="$work/build/verifier.so"
readonly raw="$work/build/verifier-test.so"
for artifact in "$verifier" "$raw"; do
  test -s "$artifact"
  readelf -Wd "$artifact" > "$artifact.dynamic.txt"
  if grep -Ei 'NEEDED.*(sodium|libcrypto|libssl)' "$artifact.dynamic.txt"; then
    echo "strict verifier has a forbidden dynamic crypto dependency" >&2; exit 1
  fi
done
/usr/bin/python3 -B "$here/check_vectors.py" --adapter "$verifier" \
  --raw-test-bridge "$raw" --result "$work/vector-decisions.json"
# The local build's computed identity selects only this test output. It is not a trusted
# installation pin, an expected vector result or a substitute for verified distribution.
readonly local_build_sha="$(sha256sum < "$verifier" | cut -d' ' -f1)"
FREAK_R15_ADMIT="$admit" /usr/bin/python3 -B "$tools/run-strict-trust-tests.py" "$verifier" "$local_build_sha"
echo "PASS: strict signature vectors and authenticated trust-role regression suite"
