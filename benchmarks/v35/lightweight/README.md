# Linux V3.5 runtime pack timing experiment

Can a **fresh** application build finish within 500 ms? This opt-in benchmark
builds a private compiler and disposable Uncoupling core packs. It changes no
installed compiler, cache, artifact policy or release process. The generated
compiler and its temporary signing identity are lab fixtures only. Do not
install them, reuse them across machines or point this at an existing install.

## Run

Use a trusted Linux x86-64 GNU host with two CPUs, pidfds, GCC, Clang and
Clang++, GNU binutils, OpenSSL, LLD and Python 3.11+ including a system
`/usr/bin/python3` with memfd seals. Set LLVM to the absolute path of the
repository-pinned SDK from `tools/irbuilder_cli.py fetch`. Set LLD to an
absolute path to a working `ld.lld`. The existing pack producer qualifies
LLD, although these application builds still link through Clang.

```bash
set -eu
bench=benchmarks/v35/lightweight
out=$(mktemp -d)
export FREAK_CLANG=$(command -v clang)
bash "$bench/prepare.sh" "$out/lab" "$LLVM" "$LLD"
python3 -B "$bench/controls.py" "$out/lab"
taskset -c 0,1 python3 -B "$bench/measure.py" "$out/lab" "$out/run.jsonl"
```

Use CPU numbers available in your cpuset. Run on an idle host. Preparation
uses the current HEAD by default. To reproduce the combined experiment,
use a new directory and run the following in a checkout containing the
exact commits pinned in prepare.sh. They are the d66b12ec base plus the
source changes from PRs 476, 477, 479 and 480. The wide stress case is
optional because the original checker can be very slow on it.

```bash
out=$(mktemp -d)
bash "$bench/prepare.sh" "$out/lab" "$LLVM" "$LLD" stack
python3 -B "$bench/controls.py" "$out/lab"
taskset -c 0,1 python3 -B "$bench/measure.py" "$out/lab" "$out/run.jsonl" --wide --parallel-probes
```

## Interpretation

Each group runs one excluded warm-up per arm then all six order permutations.
Columns are fixture, optimization, lowering, arm, median ms, maximum ms and
number over 500 ms. Raw values count from starting the Python driver through
its exit, including compiler startup, checks, emission, staging, linking,
publication and cleanup. Compiler timing JSON in the pack arms stops at the
user object. Use outer wall_ms for the full build. The app runs separately.
Linux wait4 CPU time includes waited-for children. RSS is a high-water mark
and can understate simultaneous memory use.

- **cache** uses the normal CLI with warm runtime objects. Each measured
  invocation must report both hits. A fresh application is linked every time.
- **serial** emits the IRBuilder object, then authenticates and privately
  stages a signed GCC-built runtime pack before linking via Clang.
- **overlap** starts the same compiler and checks that same pack while the
  compiler runs. The driver requires successful compilation and rechecks the
  staged pack immediately before and after the link. Only then does it publish
  the executable. It never writes a program cache receipt or falls back.

The benchmark requires identical user objects across arms, identical
executables between pack arms, stable executable hashes per arm and exact
program output. Cache and pack runtimes have different producers and debug
paths. Only the serial/overlap comparison isolates scheduling. No changes
to LLVM metadata. Selective rows use the existing experimental flag on
the freshly assembled adjacent payload. Full rows keep all standard code.

## Limits

This experiment trusts the checkout, generated install, its verifier,
qualification file, host tools, environment and private workspace. It uses
the existing test key producer, core pack verifier and sysroot pins. It
does not authenticate a release installation, prove the complete Clang
loader closure, qualify a new host, or supply an independent producer pin
for the core pack. It makes no claim of equivalence to the SDK invalidation
guarantees of the normal cache. The pack is an explicit input, with no
source-built cache reuse on this path. Use only these fixed standalone
fixtures, the native GNU target and IRBuilder. No support is claimed for
TLS, external libraries, packages, cross builds, LTO or sanitizer runtimes.
Preparation, pack production and signing are outside the build timer.
A sample maximum cannot establish a hard real-time bound.
