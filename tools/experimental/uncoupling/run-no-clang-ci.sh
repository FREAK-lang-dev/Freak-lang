#!/bin/bash
# Build the disposable compiler/pack with GCC, then run in an empty root.
set -euo pipefail
export PATH=/usr/bin:/bin LC_ALL=C LANG=C
unset LD_LIBRARY_PATH LD_PRELOAD GCC_EXEC_PREFIX COMPILER_PATH LIBRARY_PATH CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH LDEMULATION GNUTARGET
umask 077
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$here/../../.." && pwd)
sdk=$(realpath -- "$1")
lld=$(realpath -- "$2")
work=$(realpath -m -- "$3")
[[ $(uname -sm) == 'Linux x86_64' ]]
[[ $(<"$sdk/.freak-llvm") == "22.1.8 linux-x86_64 df0e1ecf16caf3489a272a5eea4eec9b0d82878f6477fa309504f918a0006384 layout-2" ]]
mkdir -- "$work"
mkdir -- "$work"/{source,build,install,home}
export HOME="$work/home" TMPDIR="$work/build"
git_cmd=(git -c "safe.directory=$repo" -C "$repo")
revision=$("${git_cmd[@]}" rev-parse HEAD)
"${git_cmd[@]}" archive "$revision" | tar -x -C "$work/source"
source="$work/source"
build="$work/build"
rt="$source/freakc/runtime"
bridge="$source/src/compiler/v3/llvm_builder"
cd "$source"
while IFS='|' read -r from to || [[ -n "$from$to" ]]; do
    case "$from" in ''|'#'*) continue;; esac
    install -D "$from" "$work/install/$to"
done < packaging/distribution-files.manifest
mkdir -p "$work/install/bin"
/usr/bin/python3 -B "$here/patch_sources.py" "$source"
# The older app-only stack needs its experimental text bridge overlay.
# Once the maintained standalone LLVM bridge exists, both callers share it.
bridge_flag=-DFREAK_IB2_PHASE2_TEXT
if [[ -f "$bridge/ib_linux_x64_object.inc" ]]; then
    bridge_flag=-DFREAK_IB2_EMBEDDED_OBJECT
else
    /usr/bin/python3 -B "$here/apply-overlay.py" "$source"
fi
flags=(-O2 -w -D_CRT_SECURE_NO_WARNINGS -I"$rt")
if [[ ${FREAK_LAB_REUSE_SEED:-} != "" ]]; then
    # For local iteration only. CI never sets this override.
    seed=$(realpath -- "$FREAK_LAB_REUSE_SEED")
else
    cat src/compiler/v3/{globals,helpers,lexer,parser,checker,emit_c,emit_llvm,main}.fk > "$build/compiler.fk"
    gcc "${flags[@]}" -o "$build/seed1" build/freakc_v3.fk.c "$rt/freak_runtime.c" -lm
    "$build/seed1" "$build/compiler.fk" --c
    gcc "${flags[@]}" -o "$build/seed2" "$build/compiler.fk.c" "$rt/freak_runtime.c" -lm
    "$build/seed2" "$build/compiler.fk" --c
    gcc "${flags[@]}" -o "$build/seed3" "$build/compiler.fk.c" "$rt/freak_runtime.c" -lm
    seed="$build/seed3"
fi
while IFS= read -r from || [[ -n "$from" ]]; do cat "$from"; done < packaging/cli-sources.manifest > "$build/freakc-cli.fk"
mapfile -t llvm_components < <(PYTHONPATH=tools /usr/bin/python3 -B -c 'from irbuilder_cli import COMPONENTS; print(*COMPONENTS, sep="\n")')
read -r -a llvm_libs <<< "$("$sdk/bin/llvm-config" --link-static --libs "${llvm_components[@]}" irreader)"
cd "$build"
"$seed" "$build/freakc-cli.fk" --c
gcc -c "${flags[@]}" freakc-cli.fk.c -o cli.o &
p1=$!
gcc -c "${flags[@]}" -DFREAK_IB2_LINKED "$bridge_flag" "$rt/freak_runtime.c" -o cli-runtime.o &
p2=$!
gcc -c "${flags[@]}" -DFREAK_IB2_LINKED "$bridge_flag" -I"$sdk/include" "$bridge/ib_bridge.c" -o ib_bridge.o &
p3=$!
gcc -c -O2 "$bridge/zstd_unavailable.c" -o zstd_unavailable.o
wait "$p1"; wait "$p2"; wait "$p3"
g++ -o "$work/install/bin/freak" cli.o cli-runtime.o ib_bridge.o zstd_unavailable.o -L"$sdk/lib" "${llvm_libs[@]}" -lz -lpthread -ldl -lrt -lm -static-libstdc++ -static-libgcc -Wl,--gc-sections -s
# hangar is freak under another name; verify-frozen-hangar.py runs it.
cp "$work/install/bin/freak" "$work/install/bin/hangar"
"$work/install/bin/freak" --version
/usr/bin/python3 -B "$here/prepare-ci-install.py" "$source" "$work/install" "$lld" "$revision"
legacy_preflight=()
if grep -Fq 'task cli_clang_preflight() -> word {' "$source/src/cli/build.fk"; then
    legacy_preflight=(--legacy-preflight)
fi
/usr/bin/python3 -B "$here/verify-integration.py" "$work/install" "$work/matrix" --namespace "${legacy_preflight[@]}"
/usr/bin/python3 -B "$here/verify-switches.py" "$work/install" "$work/switches"
/usr/bin/python3 -B "$here/verify-frozen-hangar.py" "$work/install" "$work/frozen-hangar"

# This PR stays independent of the standalone and ByteBuffer PRs. When the
# combined stack is present, exercise real LLVM artifacts, not metadata relabels.
if [[ -f "$bridge/ib_linux_x64_object.inc" && -f "$rt/experimental/bytebuffer_swap64.fk" \
      && -f "$rt/runtime2freak/admit.py" ]]; then
    /usr/bin/python3 -B "$here/verify-r15-convergence.py" "$source" "$work/install" "$lld" \
        "$work/r15-convergence" "$revision"
elif [[ ${FREAK_UNCOUPLING_REQUIRE_R15:-0} == 1 ]]; then
    echo "Required R1.5 convergence prerequisites missing from the candidate" >&2
    exit 1
else
    echo "R1.5 convergence not assessed: standalone LLVM and ByteBuffer PRs are separate."
fi
