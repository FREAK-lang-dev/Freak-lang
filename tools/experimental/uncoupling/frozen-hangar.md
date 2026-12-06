# Linux x86-64 frozen local Hangar admission pilot

This is a new, optional input lane in the isolated Clang-free application
overlay, not a change to the default CLI or release payload. It admits a
source-only Hangar graph prepared offline before the build. Eligibility is
strict: project working directory with a declared root entry basename, one
canonical in-project .freak/graphs/<sha256>.lock snapshot, the matching
hangar.lock, and transitive local path dependencies within that root. An
ancestor manifest, alternate manifest, unqualified std, explicit link
settings, or link/runtime FFI and TLS are still outside this experiment.
Git, registry-backed packages, package refresh, arbitrary output paths, and
custom std selection are not part of this bounded slice.

Prepare with the ordinary CLI, and opt into the pilot only when running or
building:

```sh
freak hangar install --offline
sha=$(sha256sum hangar.lock | cut -d' ' -f1)
FREAK_STD=bundled FREAK_EXPERIMENTAL_ELF=phase2 freak run main.fk \
  --llvm-text --opt=2 --lto=off --frozen --graph-snapshot=".freak/graphs/$sha.lock"
```

The same flags work with build or --llvm, subject to the pinned installation
and signed runtime pack already required by the core lane. An ordinary edit
refuses the stale frozen snapshot. Run ordinary Hangar install offline
again deliberately, select the newly created snapshot, and rebuild. The lane
does not implicitly update or search for a different snapshot.

## Boundaries and cache proof

- The accepted compiler already verifies every original declared input and
  its immutable stored copy with bounded held-handle reads; the normal
  binder selects exact imports and dependency bytes from that checked graph.
  The overlay rejects non-local edges and escaped path roots before they
  enter resolver handling. This is not a second solver or cache.
- A digest covers the canonical graph (root, origins, exact manifests,
  source/test bytes including unimported inputs, edges, facts) and the
  actual merged FREAK source consumed by code generation. The executable
  installation and its bundled std are separately pinned by the existing
  worker. The package digest joins the existing source/route/profile/borrow/
  pack identity, and the worker records it in the link proof. Standalone
  requests keep the original fingerprint material and input flags.
- At link time the worker independently calls the pinned same compiler's
  graph/binder proof mode and compares to the digest computed over the actual
  compilation source. The worker rechecks live graph inputs before publishing
  the executable. Cache lookup, receipt verification, and final launch
  similarly re-admit the current graph using the pinned same compiler.
  No digest is accepted from a caller-authored lock without checking actual
  package bytes and choices.
- The pilot uses an owned private working tree and the existing signed core
  pack, loader inspection and native publication assumptions. It is not
  security isolation against the owner modifying their own project/install.
  It adds re-verification process cost; it does not claim fast cache hits.
  Consolidating reads would need Reclamation review and must keep the same
  closure. No bits enter the Lightweight packaging lanes.
- Output identity includes live resolved origins and compiler/installation
  pins. A moved project must be reassessed, not treated as the same cached
  executable. No dual-root byte equality claim is made for apps with embedded
  debug source paths. Rebuild and compare logical behavior on independent
  roots; do not strip source location metadata to force binary equality.

Regression harness: `/usr/bin/python3 -B tools/experimental/uncoupling/verify-frozen-hangar.py INSTALL NEW-OUTPUT`.
It runs the public entry point in a mount root without the host C tools. It
asserts exact stdout from a transitive diamond and compares both artifact
and receipt hashes (and unchanged artifact inode on a verified hit).
