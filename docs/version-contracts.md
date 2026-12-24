# FREAK version contracts and history

Historical source audit, 22 December 2026. These are names and compatibility identities found in the repository, not a count of public product releases. Many distinguish a serialized file's compatibility, a hash domain, or a cache key; others describe an API/ABI. A number can remain unchanged while implementation improves. Not all markers are enforced by the same mechanism.

Pinned main: [`71d41ea6327aa151ba3013c04e091e7bf8a96c44`](https://github.com/FREAK-lang-dev/Freak-lang/commit/71d41ea6327aa151ba3013c04e091e7bf8a96c44). Inspected the complete reachable commit history (3084 commits), exact marker-changing diffs, associated commit messages and current consumers. For merged branches, distinguish individual ancestor commits from the net change on main. This inventory covers the named contracts found in compiler, CLI, runtime, package, bootstrap and tooling sources; it is not a claim to enumerate every benchmark fixture, vendored dependency or independently released ecosystem package.

## Inspect a running distribution

`freak --version --verbose` reports V3.5 distribution markers and internal identities. `freak v4 --version --verbose` (on a compatible newly built preview) reports the actual admitted V4 engine’s snapshot and wire constants. The locked bootstrap source pin in this audit, `b43127c4e0d3beb9fc3b11b082799c3ef6e0403a`, has HIR v11 and MIR v9; the main checkout has HIR v15 and MIR v10. Do not equate checkout values with installed or locked preview values. Ordinary version output is unchanged. The verbose V3.5 report marks unreadable compatibility markers and does not present the resolver’s legacy fallback version as an observed bundled identity. Bounded metadata inspection can refuse a symlink or other unreadable control file that an ordinary build may follow; an incomplete inspection is not a claim that the ordinary resolver would reject the bundle. V4 verbose reporting requires a compatible builder and launcher: current bootstraps verify the advertised report before publication; older builders combined with a newer launcher are not qualified for that option. Other identities in this historical inventory belong to separate producers, authenticated packs or development harnesses; the CLI does not claim to qualify or load them.

## HIR snapshot v15

Authority: [`src/compiler/v4/crates/freak_hir/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_hir/src/lib.fk).

| Level | Commit | What was versioned |
| ---: | --- | --- |
| 1 | [9b7e5c95](https://github.com/FREAK-lang-dev/Freak-lang/commit/9b7e5c95ec53b9a14f04696eaa9a6d08471a4d2d) | Initial HIR arena snapshot serialization and restore. |
| 2 | [94f99708](https://github.com/FREAK-lang-dev/Freak-lang/commit/94f99708a9789c39771f0ea7b2a73a500a428232) | Parse→Expand→HIR identity expansion, expansion provenance in HIR. |
| 3 | [b6a0042c](https://github.com/FREAK-lang-dev/Freak-lang/commit/b6a0042c72a5fcdb4920a6f27078de76bdf1f0f8) | Versioned macro API, typed macro/alias provenance and source facts. |
| 5 | [0da725ea](https://github.com/FREAK-lang-dev/Freak-lang/commit/0da725ea5acc8f175315910f3f7a8f124918dbf8) | Local annotation surface type and statement/type spans; ordinary task return facts, carried through TY and MIR. |
| 6 | [e77b3c0c](https://github.com/FREAK-lang-dev/Freak-lang/commit/e77b3c0cf6ac2c586d702c4f85fff08f4913fb19) | Task-parameter facts survive HIR lowering. |
| 7 | [b3bc156f](https://github.com/FREAK-lang-dev/Freak-lang/commit/b3bc156fa99e10e7ffeb26ab86a4349e6da4b667) | Shape-field declaration facts. |
| 8 | [a5ba8a75](https://github.com/FREAK-lang-dev/Freak-lang/commit/a5ba8a75ae071d3e5fab6b2f41cc4a81a4e565e4) | Root constant declaration facts. |
| 9 | [19c87d73](https://github.com/FREAK-lang-dev/Freak-lang/commit/19c87d73c06d34566c1ef3db4f4d96762635430f) | Route declaration facts. |
| 10 | [87fabadd](https://github.com/FREAK-lang-dev/Freak-lang/commit/87fabadd9d087b911d8b7f9c53a5f13e3da193ad) | Declared extern return facts. |
| 11 | [edbbf2fe](https://github.com/FREAK-lang-dev/Freak-lang/commit/edbbf2fe6f8fdeae91cf27fa10b14539d419706d) | Persist interpolation plans for validation. |
| 12 | [86e9db31](https://github.com/FREAK-lang-dev/Freak-lang/commit/86e9db3135d4d6a70129e7e25472cb9f09a73560) | Preserve fixed and grounded binding immutability. |
| 13 | [fabdd9ba](https://github.com/FREAK-lang-dev/Freak-lang/commit/fabdd9ba2940f5be44a3abcf1a26e758b95ed482) | Impl/doctrine method return facts. |
| 14 | [df313ab9](https://github.com/FREAK-lang-dev/Freak-lang/commit/df313ab98de1f1afa9d64d13dd9a56d78c976b23) | Extern member parameter facts. |
| 15 | [9df97d34](https://github.com/FREAK-lang-dev/Freak-lang/commit/9df97d34713dbec21b2742e2990bf21de795b1ad) | Method type arguments as HIR facts. |

There are 14 recorded marker-setting commits. The main ancestry jumps from v3 to v5; no declaration of v4 was found in the examined marker history. The v5 commit explicitly integrates local annotation and task-return facts.

## MIR snapshot v10

Authority: [`src/compiler/v4/crates/freak_mir/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_mir/src/lib.fk).

| Level | Commit | What was versioned |
| ---: | --- | --- |
| 1 | [7b954714](https://github.com/FREAK-lang-dev/Freak-lang/commit/7b954714fe7b51866127a155ac2139b3ab589763) | Initial MIR arena snapshots. |
| 2 | [24a733df](https://github.com/FREAK-lang-dev/Freak-lang/commit/24a733df1062c3b3d50493920d2c1b7c2b5fd20f) | Thread call operands into LLVM code generation. |
| 3 | [e055fe5b](https://github.com/FREAK-lang-dev/Freak-lang/commit/e055fe5b1d54d4d9b47fd890c1aa7eb5ae1d9009) | Scope locals to lexical ranges. |
| 4 | [913c39a6](https://github.com/FREAK-lang-dev/Freak-lang/commit/913c39a632f6e28340df808bd8a24239341d3549) | Lend parameter contracts. |
| 5 | [e9a0df61](https://github.com/FREAK-lang-dev/Freak-lang/commit/e9a0df6122f4eec9cd0591cdd91f3395781d5b43) | Projection-sensitive fixed aggregate loan storage. |
| 6 | [511cf0ea](https://github.com/FREAK-lang-dev/Freak-lang/commit/511cf0ea946d87b93de98a46b5ace9b94a0e9d82) | Owned word contracts and lexical cleanup scopes. |
| 7 | [b6483dc9](https://github.com/FREAK-lang-dev/Freak-lang/commit/b6483dc983dd9e2be53f565a32661a9b6de257c0) | Owned Unicode word lowering with validated call provenance. |
| 8 | [dee2c807](https://github.com/FREAK-lang-dev/Freak-lang/commit/dee2c807d4ef55de5ab975f23001fd2c87f52e1b) | Explicit panic abort represented in terminal MIR. |
| 9 | [ba8dda92](https://github.com/FREAK-lang-dev/Freak-lang/commit/ba8dda9280491edd51707a01f8a2dfcb775cb9f2) | Bounded native scalar Sum ownership and typed bridges. |
| 10 | [86e9db31](https://github.com/FREAK-lang-dev/Freak-lang/commit/86e9db3135d4d6a70129e7e25472cb9f09a73560) | Fixed/grounded binding immutability. |

All ten markers occur in reachable commits. Main’s October 5 merge #143 moves v5 directly to v9, but the individual v6–v8 changes are visible inside its ancestry. These version serialized MIR facts, not ten releases of MIR.

## Whole-program run-cache v8

Authority: [`src/cli/run.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/run.fk).

| Level | Commit | What was versioned |
| ---: | --- | --- |
| 3 | [bf11eae5](https://github.com/FREAK-lang-dev/Freak-lang/commit/bf11eae53ba12a6562f526aed3a5ae3535365622) | Initial tracked run freshness schema: compiler and payload fingerprints, stale-build detection and executable proof checks. |
| 6 | [3fa16384](https://github.com/FREAK-lang-dev/Freak-lang/commit/3fa16384ca843c4c3f50db4de2fe3e60f8020be4) | SHA-256 file fingerprints, fail-closed unhashable tools, linker identities, optimization/LTO/runtime profile and link-plan inputs. |
| 7 | [5c85a651](https://github.com/FREAK-lang-dev/Freak-lang/commit/5c85a651713bc12130bfddadce90e4afee6fc301) | Re-admit package graph before cache decisions; include bound source/graph hashes, lock and snapshot identities. |
| 8 | [87777ab2](https://github.com/FREAK-lang-dev/Freak-lang/commit/87777ab2fc9ba389685cdc23d6ab7491f6382c0d) | Add runtime-object cache qualification context to verified run fingerprints; preserve explicit legacy context for unsupported tools. |

The named constant is introduced at v3 and jumps to v6; v1, v2, v4 and v5 were not found as declarations in this path’s reachable history. The cache key uses the schema to distinguish what evidence was qualified.

## 00-Unit workspace snapshot v3

Authority: [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk).

| Level | Commit | What was versioned |
| ---: | --- | --- |
| 1 | [ce2b1720](https://github.com/FREAK-lang-dev/Freak-lang/commit/ce2b1720e19781c59299cb02f9f84d69b760e3cb) | Unit snapshot crate and workspace snapshot envelope. |
| 2 | [db214c12](https://github.com/FREAK-lang-dev/Freak-lang/commit/db214c12fdf5655cf039fdccbc871cd86ea9420d) | Meiya returned-loan source sets, lifetime relations, structural validation and atomic restore improvements. |
| 3 | [94f99708](https://github.com/FREAK-lang-dev/Freak-lang/commit/94f99708a9789c39771f0ea7b2a73a500a428232) | Add identity expansion to full workspace snapshot, manifests, diffs, health and invalidation. |

This is the composite workspace snapshot, separate from individual HIR/MIR formats.

## Meiya borrow-check snapshot v2

Authority: [`src/compiler/v4/crates/freak_borrowck/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_borrowck/src/lib.fk).

| Level | Commit | What was versioned |
| ---: | --- | --- |
| 1 | [1f9c3179](https://github.com/FREAK-lang-dev/Freak-lang/commit/1f9c3179d4b4b9b3f57cf09e9cc71583d7b9f38a) | Initial borrow-check arena snapshot. |
| 2 | [d3727516](https://github.com/FREAK-lang-dev/Freak-lang/commit/d3727516287887280390ca76cd039c1972423a1e) | Loop-carried loan-provenance fixed points; per-borrow convergence/resource telemetry, bounded worklists. Validated v1 restore retained. |

The reader retains explicit legacy v1 support; other schema bumps do not imply this compatibility policy.

## Other product and tooling contracts

| Current identity | What it versions | Authority | Introduction/evidence |
| --- | --- | --- | --- |
| V3 ABI 1 | Compiler / packaged runtime binary interface; exact match, separate from callable API. | [`freakc/runtime/freak_abi`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/freakc/runtime/freak_abi) | [bf11eae5](https://github.com/FREAK-lang-dev/Freak-lang/commit/bf11eae53ba12a6562f526aed3a5ae3535365622) |
| V3 runtime API 11 | Native runtime callable capability floor; compiler requires exact installed match. | [`freakc/runtime/freak_runtime_api`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/freakc/runtime/freak_runtime_api) | [3fa16384](https://github.com/FREAK-lang-dev/Freak-lang/commit/3fa16384ca843c4c3f50db4de2fe3e60f8020be4) |
| Stdlib API 1 | Source standard-library compatibility identity; independently versioned bundle may impose compiler range and minimum runtime API. | [`std/freak_std_api`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/std/freak_std_api) | [3fa16384](https://github.com/FREAK-lang-dev/Freak-lang/commit/3fa16384ca843c4c3f50db4de2fe3e60f8020be4) |
| Stdlib bundle version | Standalone bundle release selection and project std.lock; semver independent of compiler release. The pinned checkout declares 0.16.0 while VERSION is 0.16.1. | [`std/std.toml`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/std/std.toml) | [b6a89c5c](https://github.com/FREAK-lang-dev/Freak-lang/commit/b6a89c5c166ea207948642810527732e0c6a59f4) |
| Hangar source-only lock v2 | Immutable source package graph, exact package identities, input/manifest digests and capabilities; legacy package records are a separate format. | [`src/cli/package_lock.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/package_lock.fk) | [76f52eff](https://github.com/FREAK-lang-dev/Freak-lang/commit/76f52eff9691f27c3f85d2d79df8803a24dc1e11) |
| Source-input-tree v2 | Domain prefix for canonical declared input-tree hash. The current v2 prefix first appears directly; no v1 string in that named path’s history. | [`src/cli/package_inputs.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/package_inputs.fk) | [3b8329f0](https://github.com/FREAK-lang-dev/Freak-lang/commit/3b8329f09362c09811572c17c5448ba7a55474ac) |
| Git-source-index v2 | Domain prefix for offline Git source index, bound to URL, commit and subpath. No v1 string found in this path’s history. | [`src/cli/package_sources.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/package_sources.fk) | [cfcf9acd](https://github.com/FREAK-lang-dev/Freak-lang/commit/cfcf9acd1f7313991aa0adff82467b3be7ee2575) |
| Hangar package capability v1 family | Lock requires package-scopes-v1, checked-fs-rooted-v1, process-argv-v1, bytes-v1 and source-library-v1. These are capability names, not package release versions. | [`src/cli/package_lock.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/package_lock.fk) | [76f52eff](https://github.com/FREAK-lang-dev/Freak-lang/commit/76f52eff9691f27c3f85d2d79df8803a24dc1e11) |
| Runtime-object cache v1 | Qualified runtime-object cache material/receipts; identity binds toolchain, source/headers, profile, dependencies and object bytes. | [`src/cli/runtime_cache.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/runtime_cache.fk) | [87777ab2](https://github.com/FREAK-lang-dev/Freak-lang/commit/87777ab2fc9ba389685cdc23d6ab7491f6382c0d) |
| Run-tool fingerprints v1 | Persist proven toolchain facts between runs under a separate versioned schema. | [`src/cli/run.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/run.fk) | [61acb399](https://github.com/FREAK-lang-dev/Freak-lang/commit/61acb399f9df1f120c00a2d01c9a006bfe1840fe) |
| Link-plan v1 | Serialized native linker plan record plus SHA-256; direct LLD/driver planning, not the general run cache. | [`src/cli/build.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/build.fk) | [10b07c62](https://github.com/FREAK-lang-dev/Freak-lang/commit/10b07c6210474aa6c51c3f4988b2388cd12ba090) |
| V4 incremental 1 | Per-module native object incremental build schema. | [`src/compiler/v4/tools/v4_incremental.py`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/tools/v4_incremental.py) | [d2c552ba](https://github.com/FREAK-lang-dev/Freak-lang/commit/d2c552ba33cff1081349d33bc4dc59dafd8145c7) |
| Stdlib signing domains v1 | Distinct signed messages for manifest and index (freak-std-manifest-v1 and freak-std-index-v1). | [`src/cli/std_commands.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/std_commands.fk) | [b6a89c5c](https://github.com/FREAK-lang-dev/Freak-lang/commit/b6a89c5c166ea207948642810527732e0c6a59f4) |
| Runtime2Freak standalone ABI-1; plan/receipt v1 | Restricted standalone object/library ABI plus typed admission plan and verified native artifact receipt. | [`freakc/runtime/runtime2freak/admit.py`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/freakc/runtime/runtime2freak/admit.py) | [045573b0](https://github.com/FREAK-lang-dev/Freak-lang/commit/045573b0bf33f673a45cdd3651c5cd050c5820d4) |
| Authenticated runtime-pack /1 | Experimental Linux runtime pack manifest/admission schema. | [`tools/experimental/uncoupling/runtime_pack.py`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/tools/experimental/uncoupling/runtime_pack.py) | [7e3877b8](https://github.com/FREAK-lang-dev/Freak-lang/commit/7e3877b88b660d01241f55631fca19b69cde777c) |
| Authenticated runtime-pack-r15 /1 | Separate standalone R1.5 pack/producer identities; distinct provider provenance. | [`tools/experimental/uncoupling/runtime_pack_r15.py`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/tools/experimental/uncoupling/runtime_pack_r15.py) | [0f8c1fb1](https://github.com/FREAK-lang-dev/Freak-lang/commit/0f8c1fb19d2b0b119d0210b56240236d694a14d5) |
| V4 bootstrap lock/native identities v1 | Native-v4-bootstrap-v1, v4-host-bootstrap-v1, FREAK-V4-BOOTSTRAP-LOCK-1, FREAK-V4-NATIVE-1; lock and source/builder qualification for separately shipped native preview. | [`src/cli/bootstrap.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/bootstrap.fk) | [ba8a0595](https://github.com/FREAK-lang-dev/Freak-lang/commit/ba8a0595605b9b4866a6b7308217d3b62ddc1bf5) |
| V4 LLVM lock 1 | Pinned LLVM bridge SDK inventory format, not LLVM’s own product version. | [`src/compiler/v4/llvm.lock`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/llvm.lock) | [019a668e](https://github.com/FREAK-lang-dev/Freak-lang/commit/019a668ef499841746b32ded890e54199e00c8f5) |
| Doctor JSON v1 | Machine-readable installation diagnostics, freak.doctor.v1. | [`src/cli/doctor.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/doctor.fk) | [60a394b8](https://github.com/FREAK-lang-dev/Freak-lang/commit/60a394b84e23f66357d7fb65081b9446f63fcd4d) |
| FREAK timings /1 | JSON monotonic phase timing report (not a cache or ABI). | [`src/cli/stopwatch.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/stopwatch.fk) | [6cc2138c](https://github.com/FREAK-lang-dev/Freak-lang/commit/6cc2138c134141772cffa137f2013e849948a0e1) |
| Run target probe v1 | Structured diagnostic receipt for target/native tool forwarding. | [`src/cli/run.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/cli/run.fk) | [474fcc6f](https://github.com/FREAK-lang-dev/Freak-lang/commit/474fcc6f412224bd161a7a46ef8efe93a710f7b9) |
| Doc JSON v1 | Machine-readable API documentation generator export. | [`src/compiler/v4/tools/freak_doc.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/tools/freak_doc.fk) | [2bfe8e52](https://github.com/FREAK-lang-dev/Freak-lang/commit/2bfe8e526b122d780b2f5d548ad10d868d4340e6) |
| Runtime stats v1 | Machine-readable V3 runtime work/ownership counter report. | [`freakc/runtime/freak_runtime.c`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/freakc/runtime/freak_runtime.c) | [3fa16384](https://github.com/FREAK-lang-dev/Freak-lang/commit/3fa16384ca843c4c3f50db4de2fe3e60f8020be4) |
| V3 performance-lab, compile-observation and recording-wrapper v2 | Benchmark results/evidence protocols; v2 strings appear in the runtime/platform campaign, not new product releases. | [`tools/v3_performance_lab.py`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/tools/v3_performance_lab.py) | [3fa16384](https://github.com/FREAK-lang-dev/Freak-lang/commit/3fa16384ca843c4c3f50db4de2fe3e60f8020be4) |

## V4’s still-v1 snapshot/wire family

These independently identify each layer’s serialized facts (except the macro and target wire contracts). The snapshot crate owns the editor-facing envelopes and composite manifest/diff/health formats. The first commit shown is the introduction in the current owning file, not necessarily the earliest prototype elsewhere.

| Identity | Owner | First marker in owner |
| --- | --- | --- |
| `freak-expand-snapshot-v1` | [`src/compiler/v4/crates/freak_expand/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_expand/src/lib.fk) | [94f99708](https://github.com/FREAK-lang-dev/Freak-lang/commit/94f99708a9789c39771f0ea7b2a73a500a428232) |
| `freak-lex-snapshot-v1` | [`src/compiler/v4/crates/freak_lex/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_lex/src/lib.fk) | [5e7efcbb](https://github.com/FREAK-lang-dev/Freak-lang/commit/5e7efcbb4e6264dacba595e672dccd6e0dcf9fea) |
| `freak-macro-api-contract-v1` | [`src/compiler/v4/crates/freak_macro_api/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_macro_api/src/lib.fk) | [b6a0042c](https://github.com/FREAK-lang-dev/Freak-lang/commit/b6a0042c72a5fcdb4920a6f27078de76bdf1f0f8) |
| `freak-parse-snapshot-v1` | [`src/compiler/v4/crates/freak_parse/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_parse/src/lib.fk) | [c2082bf8](https://github.com/FREAK-lang-dev/Freak-lang/commit/c2082bf83b4e00ab00100663024eef41c6746bb2) |
| `freak-query-snapshot-v1` | [`src/compiler/v4/crates/freak_query/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_query/src/lib.fk) | [0eecb05e](https://github.com/FREAK-lang-dev/Freak-lang/commit/0eecb05ebdd775e30894f45fbb0e9d46658339bd) |
| `freak-resolve-snapshot-v1` | [`src/compiler/v4/crates/freak_resolve/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_resolve/src/lib.fk) | [6d5248f7](https://github.com/FREAK-lang-dev/Freak-lang/commit/6d5248f7033236cd22be0e4817bde3035f6d94a5) |
| `freak-diagnostics-snapshot-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [e12b8363](https://github.com/FREAK-lang-dev/Freak-lang/commit/e12b8363bd30538c4625ebc361e36a6f456d0001) |
| `freak-semantic-snapshot-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [e12b8363](https://github.com/FREAK-lang-dev/Freak-lang/commit/e12b8363bd30538c4625ebc361e36a6f456d0001) |
| `freak-hover-snapshot-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [e12b8363](https://github.com/FREAK-lang-dev/Freak-lang/commit/e12b8363bd30538c4625ebc361e36a6f456d0001) |
| `freak-definition-snapshot-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [e12b8363](https://github.com/FREAK-lang-dev/Freak-lang/commit/e12b8363bd30538c4625ebc361e36a6f456d0001) |
| `freak-document-symbols-snapshot-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [e12b8363](https://github.com/FREAK-lang-dev/Freak-lang/commit/e12b8363bd30538c4625ebc361e36a6f456d0001) |
| `freak-completion-snapshot-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [e12b8363](https://github.com/FREAK-lang-dev/Freak-lang/commit/e12b8363bd30538c4625ebc361e36a6f456d0001) |
| `freak-00-unit-manifest-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [ce2b1720](https://github.com/FREAK-lang-dev/Freak-lang/commit/ce2b1720e19781c59299cb02f9f84d69b760e3cb) |
| `freak-00-unit-snapshot-diff-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [ce2b1720](https://github.com/FREAK-lang-dev/Freak-lang/commit/ce2b1720e19781c59299cb02f9f84d69b760e3cb) |
| `freak-00-unit-snapshot-diff-input-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [ce2b1720](https://github.com/FREAK-lang-dev/Freak-lang/commit/ce2b1720e19781c59299cb02f9f84d69b760e3cb) |
| `freak-00-unit-health-v1` | [`src/compiler/v4/crates/freak_snapshot/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_snapshot/src/lib.fk) | [ce2b1720](https://github.com/FREAK-lang-dev/Freak-lang/commit/ce2b1720e19781c59299cb02f9f84d69b760e3cb) |
| `freak-target-spec-v1` | [`src/compiler/v4/crates/freak_target/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_target/src/lib.fk) | [0cd5404f](https://github.com/FREAK-lang-dev/Freak-lang/commit/0cd5404fed18ab8f38b7229cf8eb6cbfa2895940) |
| `freak-ty-snapshot-v1` | [`src/compiler/v4/crates/freak_ty/src/lib.fk`](https://github.com/FREAK-lang-dev/Freak-lang/blob/71d41ea6327aa151ba3013c04e091e7bf8a96c44/src/compiler/v4/crates/freak_ty/src/lib.fk) | [7dc72905](https://github.com/FREAK-lang-dev/Freak-lang/commit/7dc72905db5b5a376c7bae54c7c14565b791f739) |

## Test and development cache namespaces

Do not confuse test cache keys with product cache formats. Four V4 harness cache namespaces moved from v1 to v2 in the same [task-parameter/runtime-linking change](https://github.com/FREAK-lang-dev/Freak-lang/commit/e77b3c0c): `v4-runtime-smoke`, `v4-llvm-runtime-primitives`, `v4-native-snapshot-lines`, and `v4-v3-llvm-substring-pipeline`. Earlier v1 introductions: runtime smoke [7c2daeb7](https://github.com/FREAK-lang-dev/Freak-lang/commit/7c2daeb7), LLVM primitives and substring pipeline [db214c12](https://github.com/FREAK-lang-dev/Freak-lang/commit/db214c12), native snapshot lines [25ecabdd](https://github.com/FREAK-lang-dev/Freak-lang/commit/25ecabdd). The tool was moved into `src/compiler/v4/tools` by [31a1d397](https://github.com/FREAK-lang-dev/Freak-lang/commit/31a1d397), not bumped by that move.

Other named build/test cache domains include `v35-compiler-v1`, `v35-tool-v1`, `v4-runtime-obj-v1`, `v4-crates-base-obj-v1`, `v4-runtime-smoke-ext-v1`, `v4-runtime-platform-cache-contract-v1`, and `checked-source-runtime-v1`. Their identities scope cached intermediate objects or test outputs. The workspace snapshot also hashes distinct `source-content-v1` and `checkpoint-content-v1` domains. Experimental frozen local graph admission and direct ELF linker routes distinguish `frozen-local-path-v1` and `phase2-elf-v1`. These are pinned key domains, not public version promises.

The proposed shared code graph has a separate `freak-graph-v2` artifact contract in PR [#557](https://github.com/FREAK-lang-dev/Freak-lang/pull/557); it was not present in the pinned main snapshot.

## Engineering implication

Keep these identities distinct. When a contract changes, document what the old and new representations mean, how readers/consumers respond (reject, invalidate, migrate or retain explicit legacy support), and what required tests enforce that choice. Never change a marker by copying an unrelated release number; do not make a version report or a changelog an additional source of an active constant.
