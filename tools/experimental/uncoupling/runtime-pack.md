# Experimental runtime-pack verification

The consumer checks one exact Linux x86-64 ABI, sysroot identity, build
profile, producer identity and externally pinned Ed25519 public key. It
requires the exact configured pack version and stages verified object and
license bytes in an owned private directory. This is not a release trust
root or key distribution policy. A pack cannot select its own trusted key.

The fixture signer uses an ephemeral in-memory test key. Do not use it to
sign a release. The prototype is not shipped with the normal compiler and
does not change existing cache or toolchain policy. It assumes the caller
has authenticated its own installation, policy and verifier tooling.

The core verifier only checks that `producer_manifest_sha256` is a well-formed
digest inside the signed manifest; it does not compare it with an expected
producer. Only the R1.5 add-on below checks producer evidence against an
independent pin. The pack tests and installer need Python 3.11 or newer
(`unittest.TestCase.enterContext`, `hashlib.file_digest`).

```sh
/usr/bin/python3 -B tools/experimental/uncoupling/test_runtime_pack.py -v
```

## Qualified Runtime2Freak R1.5 add-on

A disposable Linux x86-64 install can explicitly qualify one closed standalone
ELF relocatable or one deterministic regular GNU archive per optimization
profile. The original signed core pack remains the default. The variant uses
its own signature context, manifest schema and pack/cache lane; the existing
CLI route and artifact suffix do not change. There is no artifact- or
environment-selected key, provider, or policy. An R1.5 config with an absent
profile or a failed check refuses the build, rather than trying the core pack.

Use the reviewed standalone compiler/coordinator to produce a fresh
`standalone.o` or `standalone.a` in an owned candidate directory and save its
returned plan and receipt as `plan.json` and `receipt.json`. The output is not
recompiled or rebuilt by the pack producer. In the same directory supply
`provenance.json` from the trusted producer with these fields:

- `schema`: `freak-runtime2freak-r15-producer/1`
- `compiler_commit`: full source revision of the standalone producer
- `compiler_sha256`, `coordinator_sha256`, `admitter_sha256`: digests of the
  actual compiler binary, coordinator, and admission implementation
- `backend`: `c`, `llvm` (external LLVM driver), `embedded-llvm` (text),
  or `native-irbuilder`
- `tool_sha256`: external C or LLVM code-generation tool digest; null for
  both built-in LLVM routes. Their producer pins remain distinct even when
  their final objects are byte-identical.
- `profile`: `O0`, `O2`, or `O3`; `target`: `x86_64-unknown-linux-gnu`
- `sources`: map of planned object basenames to the source input digests

From the same trusted lab host that builds and qualifies the compiler and
sysroot, run:

```sh
/usr/bin/python3 -B tools/experimental/uncoupling/prepare-ci-install.py \
  SOURCE INSTALL LLD APP_COMPILER_COMMIT \
  --r15-admitter /absolute/path/to/reviewed/admit.py \
  --r15-flavor additive --r15-profile O2=/absolute/path/to/candidates
```

Repeat `--r15-profile` only for actually qualified profiles of the same
flavor. Use a fresh install (no existing `phase2` directory). The
`bytebuffer` flavor opts in to the private integer byte-swap provider; it
requires an exact single `bytebuffer.o` module, the
`r2f_bb_bswap64: i64(i64)` ABI, no imports, and the digest of
`freakc/runtime/experimental/bytebuffer_swap64.fk` from SOURCE. Only that
flavor enables the C caller seam, and the producer checks the resulting
strong undefined provider reference. `additive` keeps the baseline C core
flags. Separate disposable installations keep the reference C pack intact.

The installer canonicalizes the trusted producer's plan, receipt and
provenance, re-admits the exact candidate bytes and records independent
per-profile pins in the protected installation config. Since the standalone
receipt is deterministic evidence, not a signature, these digests and the
trusted compiler-sidecar provenance additionally bind it to the authorized
pack signer and qualification. The signer is ephemeral and test-only. This
flow does not issue release keys or independently establish how an operator
obtained the standalone compiler or declared provenance.

The consumer snapshots and authenticates the canonical manifest with the
configured key, verifies compatibility pins, checks the exact declared
artifact and evidence digests, and runs the pinned R1.5 admission implementation
on those snapshots. A bounded archive walk recovers members only in memory;
the actual R1.5 module graph, ELF relocations and GNU archive index are
rechecked. Typed declarations are not inferred from ELF. The compiler producer accepts
i64 results only; opaque borrowed pointers are input-only. Native laboratory
witnesses with other result types are not compiler producer evidence. The same snapshots
are staged privately, including the evidence, and rechecked with the core
pack on cache hits and around linking. The existing ELF link planner admits
the one extra typed input after the legacy engine; there are no new generic
native link switches. The link audit records the different pack/cache lane,
provenance and artifact digests.

Run the pack tests with the system Python, the standalone admission source
available in the same checkout (or set `FREAK_R15_ADMIT` to its reviewed path):

```sh
cd tools/experimental/uncoupling
/usr/bin/python3 -m unittest -v test_runtime_pack test_runtime_pack_r15 test_elf_planner
```


### Hosted integration and release boundary

The core-only hosted lane must pass without the standalone sources. Once the
maintained LLVM routes and ByteBuffer source are present, the same driver runs
the convergence gate automatically; set `FREAK_UNCOUPLING_REQUIRE_R15=1` for
a composite acceptance run to refuse missing prerequisites. The gate builds
real embedded-text archives and native IRBuilder objects at O0/O2/O3, checks
two-root artifact/provenance equality, signs lab packs, and exercises both
application backends and C → selected → C cache transitions in a
compiler-absent namespace. The unit test with relabeled provenance only
checks policy identity and does not replace this gate.

A lab qualification file is not independent release trust: the base worker
and its base Python imports belong to the already trusted compiler
installation; a self-check after import is not that trust boundary. Before
distribution, require independently authenticated compiler/worker install
metadata, separate release-signer authorization, pinned reviewed producer
and build recipe, reproducible rebuild evidence, and a rotation/revocation
and minimum-version policy. Admission and content validation stay in place
after release authentication. The C runtime provider remains the default.
