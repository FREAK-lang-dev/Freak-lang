#!/usr/bin/env bash
# Produce only a disposable lab tree. Run from a trusted checkout.
set -euo pipefail
umask 077
bench=$(cd "$(dirname "$0")" && pwd)
cd "$bench/../../.."
root=$(realpath -m "${1:?new private lab directory}")
llvm=$(realpath -e "${2:?LLVM SDK}")
lld=$(realpath -e "${3:?ld.lld}")
mkdir "$root"
mkdir "$root"/{src,fast,fast/bin}
base=$(git rev-parse HEAD)
case ${4:-main} in
    main) ;;
    stack) base=d66b12ec71b104e23999340efeb9fcea147bd451 ;;
    *) echo "choose main or stack" >&2; exit 1 ;;
esac
git archive "$base" | tar -xf - -C "$root/src"
if [[ ${4:-main} = stack ]]; then
    # Compiler and CLI changes only. Never change the signed runtime sources.
    for head in 3e189d0b35a12a2fb0e1026c97e68445983466b4 \
                e88d2d3cf073f3327ca55c7ddf2f611b7526726d \
                12552a0b37b625ab8c9012631debaf15aea54414 \
                f9c80cee1565c8b3fdcccd66713bd36dc7fff912; do
        git diff cf43bcd42b4e776cb2d98eed98b15638e04699d4 "$head" -- src/ |
            (cd "$root/src" && git apply -)
    done
fi
cd "$root/src"
while IFS='|' read -r from to; do
    case "$to" in
        runtime/*|std/*|templates/*) install -Dm644 "$from" "$root/fast/$to" ;;
    esac
done < packaging/distribution-files.manifest
rt=$PWD/freakc/runtime
cat src/compiler/v3/{globals,helpers,lexer,parser,checker,emit_c,emit_llvm,main}.fk > "$root/compiler.fk"
gcc -O2 -w -I"$rt" -c "$rt/freak_runtime.c" -o "$root/runtime.o"
gcc -O1 -w -I"$rt" build/freakc_v3.fk.c "$root/runtime.o" -lm -o "$root/seed"
"$root/seed" "$root/compiler.fk" --c
gcc -O1 -w -I"$rt" "$root/compiler.fk.c" "$root/runtime.o" -lm -o "$root/stage1"
"$root/stage1" "$root/compiler.fk" --c
gcc -O2 -w -I"$rt" "$root/compiler.fk.c" "$root/runtime.o" -lm -o "$root/compiler"
python3 -B "$bench/overlay.py" "$root/fast.fk"
"$root/compiler" "$root/fast.fk" --c
python3 tools/irbuilder_cli.py link --cc clang --llvm "$llvm" --cli-c "$root/fast.fk.c" --out "$root/fast/bin/freak"
cp "$bench/link.py" "$root/fast/"
/usr/bin/python3 -B tools/experimental/uncoupling/prepare-ci-install.py "$PWD" "$root/fast" "$lld" "$base"
