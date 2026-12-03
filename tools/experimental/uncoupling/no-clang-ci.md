# Linux x86-64 no-Clang integration check

This lab applies compiler overlays to a temporary source tree. Normal
compiler builds, installation and the legacy cache are unchanged. The gate
explicitly selects the lab install and tests both LLVM code generation
routes at O0, O2 and O3 in a new root containing the staged install and
an enumerated set of dependencies, not the host tools or their directories.
Every row checks actual stdout and exit status, verifies a cache hit,
changes source without changing size or modification time, verifies a
miss with changed output, then verifies a new hit. A separate same-project
test checks that route and optimization changes do not share receipts.

On Linux x86-64 GNU, fetch the repository-pinned LLVM SDK using
`tools/irbuilder_cli.py fetch`, and run this with Bash, a compatible standalone
LLD, GCC/G++, OpenSSL, system Python 3 and bubblewrap:

```sh
bash tools/experimental/uncoupling/run-no-clang-ci.sh \
  /absolute/path/to/llvm-sdk /absolute/path/to/ld.lld /tmp/new-freak-lab
```

The runner signs only disposable test packs using an ephemeral key and
records the measured host and source revision. It is not a trusted
distribution or a security boundary against a malicious local user, and
does not qualify remote packages, TLS, FFI, ARM64 or non-GNU systems.
The producer uses GCC and the pinned SDK before testing application builds
without access to a C compiler. There is no fallback to Clang in the gate.
