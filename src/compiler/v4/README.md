# Maverick: the V4 compiler

Compiler name **Maverick**, architecture codename **00-Unit**. This directory
is the V4 FREAK compiler: a query-backed compiler written in FREAK, split into
small crates, that lowers through HIR, TY and MIR, checks ownership with
Meiya, and emits LLVM IR.

The design it builds toward is `freakc-v4-00-unit-architecture.md` (repository
root). The language it compiles is `freak-full-bible.md`; when the two
disagree with the code, the bible wins. This page is the map. The detail lives
in [`docs/`](docs).

## Where V4 stands

- **Self-hosting.** V4 compiles its own crates to a fixed point: the stage 2
  module is byte-identical to stage 0 (`self_host.py`, CI lane "V4 self-host").
  The V4 build path has no Python compiler in it: the native V3.5 compiler,
  rebuilt from committed seed C, builds the first V4 tool (`v35_seed.py`).
- **Shipping as a preview.** Release archives (0.16.0 and later) carry a
  prebuilt V4 under `v4/`. `freak build|run|check|test file.fk --v4` and
  `freak v4 ...` reach it. V3.5 stays the default compiler.
- **What it covers.** `freak-conformance-audit.md` marks a bible contract
  as done on V4 only when a program built here proves it; `tests/v4_safety`
  holds most of those programs.
- **Replacing V3 is the open line.** Tiers 0 to 2 of the release checklist
  are done; tier 3 (native lowering) is nearly done and tier 4 ("everything
  V3 ships") is in progress. Live row counts are in
  [`RELEASE_CHECKLIST.md`](docs/release/RELEASE_CHECKLIST.md); this page does not copy
  them, so it cannot drift.

## Layout

```text
src/compiler/v4/
|-- README.md               this page
|-- docs/                   architecture, pipeline, query system, Meiya, codegen,
|   |                       runtime, bootstrap, contributing, qualification
|   |-- release/            RELEASE_CHECKLIST.md and RELEASE_PROGRESS.md
|   `-- contracts/          backend checkpoint and delivery, runtime contracts,
|                           the A2 type text inventory
|-- crates/                 the compiler crates, one lib.fk each, in
|                           crate-sources.manifest order
|-- railgun/                RAILGUN, FREAK's own backend: V4 module -> x86-64 object
|                           or executable with no LLVM (rgir, CONDENSER, MAGNETO, FUSE)
|-- tests/                  smoke fixtures that check_v4.py runs against the crates
|-- examples/               native programs every backend gate builds and runs
|-- tools/                  build_llvm.fk (the compiler), lsp_server.fk,
|                           preview_launcher.fk, freak_doc.fk, LLVM bridge probes,
|                           and the Python drivers: check_v4, build_v4, v35_seed,
|                           self_host, build_lsp, build_doc and the backend gates
|-- llvm_bridge/  wasm/     in-process LLVM bridge (B2) and the wasm32 runner
`-- *.manifest *.lock *.toml  crate order, native runtime inventory, locked bootstrap
```

The native runtime V4 links lives with the other runtimes in
`freakc/runtime/` (see [docs/RUNTIME.md](docs/RUNTIME.md)). Repository-level
V4 test suites live in `tests/v4_*` (see
[docs/QUALIFICATION.md](docs/QUALIFICATION.md)).

## The pipeline in one line

```text
source -> module graph -> lex -> parse -> expand -> HIR -> resolve -> TY
       -> MIR -> Meiya -> Runtime MIR -> LLVM IR -> clang (or the bridge) -> binary
```

Each stage is a crate with its own storage, diagnostics and snapshot format.
`tools/build_llvm.fk` runs them in order and stops after the first stage that
reports an error. [docs/COMPILER-PIPELINE.md](docs/COMPILER-PIPELINE.md)
walks through every stage.

## Quick start

Run these from the repository root. Clang 15 or newer is required.

```sh
python src/compiler/v4/tools/check_v4.py --fast                          # structure, boundaries, fixture transpiles
python src/compiler/v4/tools/check_v4.py --smoke closures                # one family of executable smokes
python src/compiler/v4/tools/build_v4.py src/compiler/v4/examples/hello_world.fk -o build/hello-v4
python src/compiler/v4/tools/build_v4.py prog.fk -o prog.ll --emit-llvm  # stop at LLVM IR
python src/compiler/v4/tools/self_host.py                                # stage 0 -> 1 -> 2 fixed point (~20 min)
python src/compiler/v4/tools/build_lsp.py                                # build/freak-lsp
python src/compiler/v4/tools/build_doc.py                                # build/freak-doc
python -u tests/v4_safety/run_safety.py                                  # Meiya and safety corpus
python -u tests/v4_parity/run_parity.py                                  # tests/suite + V3 golden corpus on V4
```

From an installed release: `freak build prog.fk --v4`, `freak run prog.fk --v4`,
or `freak bootstrap-v4 --source=... --output=... --locked` to rebuild the
preview from the locked source.

## Documentation map

| Doc | Read it when |
| --- | --- |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | You need the crate map, the dependency order or the boundary rules |
| [COMPILER-PIPELINE](docs/COMPILER-PIPELINE.md) | You are adding or changing a language form anywhere from lexer to MIR |
| [QUERY-SYSTEM](docs/QUERY-SYSTEM.md) | You touch caching, invalidation, snapshots, editor facts, the language server or freak doc |
| [MEIYA](docs/MEIYA.md) | You touch ownership, borrows, lifetimes, drops or the Runtime MIR handoff |
| [CODEGEN](docs/CODEGEN.md) | You touch LLVM lowering, ABI, targets, the LLVM bridge, wasm32 or RAILGUN |
| [RUNTIME](docs/RUNTIME.md) | You touch the C runtime V4 programs link, panics or the word/array ABI |
| [BOOTSTRAP](docs/BOOTSTRAP.md) | You build V4 from nothing, self-host it, or change the locked preview |
| [CONTRIBUTING](docs/CONTRIBUTING.md) | You are about to send a V4 change |
| [QUALIFICATION](docs/QUALIFICATION.md) | You need to know which gate proves what, and what CI runs |

Other records in this directory: [`RELEASE_CHECKLIST.md`](docs/release/RELEASE_CHECKLIST.md)
(the V4 release plan, tiers 0 to 8 and the A/B/W lanes),
[`RELEASE_PROGRESS.md`](docs/release/RELEASE_PROGRESS.md),
[`BACKEND_DELIVERY.md`](docs/contracts/BACKEND_DELIVERY.md) and
[`BACKEND_CHECKPOINT.md`](docs/contracts/BACKEND_CHECKPOINT.md) (backend evidence), the
`*_CONTRACT.md` runtime contracts, and
[`A2_TYPE_TEXT_INVENTORY.md`](docs/contracts/A2_TYPE_TEXT_INVENTORY.md). For users moving
programs from V3.5, see [`docs/v4-migration.md`](../../../docs/v4-migration.md).

## Ground rules

1. **The bible wins.** A V4 behavior the bible does not describe is a bug or
   a bible amendment, never a silent extension.
2. **Crates keep their lanes.** Facts live in the crate that owns the domain;
   `freak_snapshot` owns wire formats; `freak_lsp` only wraps. `check_v4.py`
   enforces these boundaries ([ARCHITECTURE](docs/ARCHITECTURE.md)).
3. **No syntax past HIR, no type text past TY, no ownership questions past
   Runtime MIR.** Later stages read facts, not tokens or names, and the
   remaining exceptions are exact allowlists that may only shrink.
4. **Unsupported means named.** A form V4 cannot lower yet fails with a
   diagnostic that says so. It never turns into invalid LLVM or a silent
   miscompile.
5. **Every fixture is registered and every contract is written down.** A new
   `tests/*.fk` needs an `EXECUTABLE_SMOKES` entry; a new contract gets its
   paragraph in the matching doc under `docs/`.

The contract text that used to fill this README now lives in those docs.
`check_v4.py` reads this page and `docs/*.md` as one text; `freak
audit-conformance` pins some sentences in a named doc (`freakc/auditor.py`).
