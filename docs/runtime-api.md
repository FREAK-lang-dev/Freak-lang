# V3.5 runtime API compatibility and history

The runtime API marker is a **capability level**, not the FREAK release
version. It identifies the native runtime entry points and contracts that
a V3.5 compiler or standard-library bundle can require. A level can change
when a feature introduces a new native helper, even if the existing ABI
and existing FREAK source programs remain compatible. The numbers are not a
sequence of separately published runtime releases.

## What the three markers mean

| Marker | Purpose | Compatibility check |
| --- | --- | --- |
| `freak-v3-abi-1` | Compiler/runtime ABI identity | Exact match |
| `freak-v3-runtime-api-N` | Native runtime capability level | Exact compiler/runtime match; standard-library bundles require at least their declared level |
| `freak-v3-std-api-1` | Standard-library API identity | Exact match |

The live compiler expectations are defined by
[`src/compiler/v3/globals.fk`](../src/compiler/v3/globals.fk).
The packaged native runtime declares its markers in
[`freakc/runtime/freak_runtime_api`](../freakc/runtime/freak_runtime_api)
and [`freakc/runtime/freak_abi`](../freakc/runtime/freak_abi).
The standard-library bundle metadata lives in
[`std/std.toml`](../std/std.toml), with its own
[`std/freak_std_api`](../std/freak_std_api). The historical values below
are intentional records, not another source of the current marker.

The ordinary native build preflight in
[`src/cli/build.fk`](../src/cli/build.fk) requires the installed runtime
API marker to equal the compiler's expectation. Even a numerically higher
marker does not satisfy this exact-match check. A missing marker is not a
wildcard. Independently updated standard-library bundles use a different
rule: [`cli_std_fit_problem` in `src/cli/std_store.fk`](../src/cli/std_store.fk)
compares numeric runtime API levels and rejects a bundle if the installed
runtime is older than its required level; that is in addition to the ABI,
stdlib API, compiler-version range and other bundle checks. This does not
relax the native build's exact-match requirement.

## Runtime API history

The following transitions are taken from the marker file's history on
`main`, rather than inferred from the number in a release note.

| Level | Change that required the marker | Evidence |
| --- | --- | --- |
| 3 | Initial tracked V3 runtime/platform campaign | [`3fa16384`](https://github.com/FREAK-lang-dev/Freak-lang/commit/3fa16384ca843c4c3f50db4de2fe3e60f8020be4) |
| 4 | Native FFI helpers (`freak_ffi_*`) | [`f42bbb57`](https://github.com/FREAK-lang-dev/Freak-lang/commit/f42bbb5785541c9274bc4a77683144a6b67dd2ec) |
| 6 | Native `std::random` and `std::crypto`; the same change also optimized ByteBuffer and TCP operations | [`32a00e4e`](https://github.com/FREAK-lang-dev/Freak-lang/commit/32a00e4efa23b3d3d2e4e478122e52cbbaab6ada) |
| 7 | Oni green-task runtime hooks; the commit explicitly reconciles its marker with the preceding FFI and runtime/std changes | [`11056c2d`](https://github.com/FREAK-lang-dev/Freak-lang/commit/11056c2d1c4bf2e7ade87735215569f55df4a637) |
| 8 | Shape-list `min_by` and `max_by` shared runtime scan | [`f9fc4a2b`](https://github.com/FREAK-lang-dev/Freak-lang/commit/f9fc4a2bc44494560a5ccdd734ae4dfa0df2d5a6) |
| 9 | `ui::draw_pixels` | [`ee86e9e8`](https://github.com/FREAK-lang-dev/Freak-lang/commit/ee86e9e856e6e506874f70a8c94bab6bdf154697) |
| 10 | `freak_crypto_wipe` | [`225f07ae`](https://github.com/FREAK-lang-dev/Freak-lang/commit/225f07ae29743ada2b5438e3c6cdf4dd48316e9b) |
| 11 | `freak_byte_buffer_byte_at` and `freak_byte_buffer_set_byte` | [`21b05391`](https://github.com/FREAK-lang-dev/Freak-lang/commit/21b053912ddbfa491c4dcf139c697ad57817f2ff) |
| 12 | Byte-sized `List<bool>` storage and scalar list iteration (`freak_v3_array_push_bool`, `freak_v3_array_bool_next`, `freak_v3_array_bool_count`, `freak_v3_array_scalar_next`, `freak_v3_array_scalar_ro_view`) | Introduced with this row; not released yet |

The file was introduced at level 3, not 1. Its tracked history changes
directly from 4 to 6. Levels 1, 2 and 5 do not occur in that history; this
does not rule out earlier experiments or unmerged branches. Do not invent
a capability list for them.

### Released source snapshots

These are the marker contents at the named release tags, not an assertion
that every intermediate level was distributed.

| FREAK release | Runtime API level |
| --- | --- |
| [0.14.2](https://github.com/FREAK-lang-dev/Freak-lang/blob/v0.14.2/freakc/runtime/freak_runtime_api) | 3 |
| [0.15.0](https://github.com/FREAK-lang-dev/Freak-lang/blob/v0.15.0/freakc/runtime/freak_runtime_api) | 3 |
| [0.15.1](https://github.com/FREAK-lang-dev/Freak-lang/blob/v0.15.1/freakc/runtime/freak_runtime_api) | 3 |
| [0.15.2](https://github.com/FREAK-lang-dev/Freak-lang/blob/v0.15.2/freakc/runtime/freak_runtime_api) | 3 |
| [0.16.0](https://github.com/FREAK-lang-dev/Freak-lang/blob/v0.16.0/freakc/runtime/freak_runtime_api) | 7 |
| [0.16.1](https://github.com/FREAK-lang-dev/Freak-lang/blob/v0.16.1/freakc/runtime/freak_runtime_api) | 11 |

This distinction explains why a source-compatible patch release can still
require an updated native runtime payload: the newer compiler may emit
calls that the previous payload does not provide.

## Diagnose an installation

Run:

```sh
freak doctor --json
```

The report's `checks.runtime_api` object shows `expected`, `runtime`
and `ok`, independently of the ABI and stdlib API checks. Inspect
`checks.runtime.path` to identify the runtime that this compiler actually
selected. For a normal managed installation use the supported installer,
upgrade, or `freak doctor --fix`. With `FREAK_HOME` unset, an extracted release
archive or source-checkout compiler can take precedence over the default
installation; `doctor --fix` may repair the default installation rather than
the selected runtime. Repair or replace the selected distribution as a whole
(or rebuild the checkout), or switch to the newly installed matching compiler
and check again. Do not edit the marker file to make an older runtime appear
compatible: the level is a declaration of a contract, not proof that the
required functions exist or that the bytes are authentic.

## When changing the runtime API

When a compiler or stdlib change requires new runtime entry points or a
different native capability contract, document why it needs a marker
transition. Record the new level and its capability in the history above
in the same PR. Audit the compiler expectation, runtime marker, stdlib
bundle requirement, distribution packaging, bootstrap, runtime cache
identity and affected validation fixtures together. Preserve deliberately
pinned historical and mismatch-test expectations; do not generate test
answers from the implementation being tested. An implementation-only
optimization that preserves all existing contracts does not by itself
require a new level.

This document describes the existing V3/V3.5 distribution mechanism. It
does not define the standalone [Runtime2Freak ABI-1](runtime-library.md),
the V4 capability contracts, or a new compatibility promise for native
third-party libraries.
