# V4 architecture

Maverick is built as a set of small crates, each a single `lib.fk`, that sit
in one strict dependency order. This doc covers the shape of the whole:
which crate owns what, how the crates are put together into one program,
and the boundary rules `check_v4.py` enforces. The stage-by-stage flow is in
[COMPILER-PIPELINE.md](COMPILER-PIPELINE.md); the long-term design is the
manifesto, `freakc-v4-00-unit-architecture.md`.

## Three layers

```text
 services   freak_query  freak_driver  freak_editor  freak_snapshot  freak_lsp
                 |  memoized stage queries, diagnostics, editor facts,
                 |  snapshot formats, transport
 backend    freak_mir_transform  freak_codegen_llvm   (+ freak_target)
                 |  Runtime MIR, LLVM declarations, bodies, module text
 analysis   freak_lex  freak_parse  freak_expand  freak_hir  freak_resolve
            freak_ty  freak_mir  freak_mir_build  freak_borrowck (Meiya)
                 |  source -> tokens -> tree -> HIR -> names -> types -> MIR
 base       freak_span  freak_diag  freak_macro_api  freak_arena
            freak_intern  freak_session  freak_target
```

A crate may call only crates before it in `crate-sources.manifest`. The
services layer sits last because it composes the analysis crates; the
analysis crates never call back up into it.

## How the crates hold data

The crates are written in the FREAK subset the bootstrap compilers accept
("bootstrap mode", see [BOOTSTRAP.md](BOOTSTRAP.md)), so the data model is
deliberately plain:

- **Global handle arrays.** Each crate keeps its storage in module-level
  `pilot` globals that hold array handles (`v4_hir_signature_slots`,
  `v4_query_keys`, ...). A crate initializes them once (`v4_*_init`) and
  stages new arrays in locals first, so a failed allocation leaves the old
  state untouched.
- **Integer ids.** Every stage result is an integer id into its crate's
  arena: a lex stream id, a parse tree id, a HIR id, a TY id, a MIR id, a
  Meiya result id, a codegen id. Later stages take the earlier id, never a
  copy of the data.
- **Encoded words.** Small records travel as words with fixed separators. A
  span is `file@start:end` (byte offsets, file id `package:pathhash`). A
  diagnostic is `severity|span|message|help` (`freak_diag`; severities note
  0, warning 1, error 2, fatal 3). Snapshot payloads are newline-separated
  records with pipe-separated, escaped fields.
- **Globally unique names.** All crate symbols start with `v4_` (or
  `V4_`), because the crates are concatenated into one source before they
  are compiled.

Richer shapes, real arenas and a hashed fingerprint are the manifesto's
target. The plain model came first on purpose: it made the 00-Unit data
model executable before its internals get replaced.

## Building one program from many crates

`crate-sources.manifest` lists the crates in dependency order. Every tool
that builds V4 (`check_v4.py`, `build_v4.py`, `self_host.py`, `v35_seed.py`,
`build_lsp.py`) concatenates the crates in that order and appends one entry
tool from `tools/`:

| Entry tool | Builds |
| --- | --- |
| `tools/build_llvm.fk` | the compiler itself (`freak-v4` engine, stage 0/1/2) |
| `tools/lsp_server.fk` | `freak-lsp`, the JSON-RPC language server |
| `tools/preview_launcher.fk` | the preview launcher that verifies and runs the engine |
| `tools/llvm_bridge_probe.fk`, `tools/llvm_bridge_v4_probe.fk` | LLVM bridge probes (B2) |

The locked public bootstrap pins its own frozen crate list in
`bootstrap-sources.manifest`; the development list may grow past it but must
keep the frozen list as an ordered subsequence.

## Where to change what

| You are changing | Start in |
| --- | --- |
| Tokens, trivia, literals | `freak_lex` |
| Syntax, recovery, root modes | `freak_parse` |
| Items, desugaring, def ids, interpolation plans | `freak_hir` |
| Names, imports, duplicates | `freak_resolve` (module graph: `freak_driver`) |
| Types, signatures, generics, doctrines, layouts | `freak_ty` (target facts: `freak_target`) |
| MIR records and validation | `freak_mir` |
| Lowering HIR + TY to MIR | `freak_mir_build` |
| Moves, loans, lifetimes, drop plans | `freak_borrowck` (Meiya) |
| Explicit drops and cleanup blocks | `freak_mir_transform` |
| LLVM IR | `freak_codegen_llvm` |
| Caching and invalidation | `freak_query`, `freak_driver` |
| Hover, definition, completion, symbols | `freak_editor` |
| Any snapshot line format | `freak_snapshot` |
| A new editor/tool request | `freak_lsp` (wrapper only) and `tools/lsp_server.fk` |

The rest of this doc is the architecture record: the crate inventory, the
boundary rules, the bootstrap completion marker and the sequencing rule.

## Crate inventory and order

The first landing is intentionally small and isolated from the V3 compiler:

```text
crates/
  freak_span/      source ids, spans, line/column helpers
  freak_diag/      diagnostic encoding and severity helpers
  freak_macro_api/ versioned, capability-limited read views, diagnostics, and non-executing builders
  freak_arena/     append-only row arenas: fixed-width rows side by side in one array
  freak_intern/    intern tables: a distinct word gets a small number, found by hash
  freak_session/   source database and revision tracking
  freak_target/    canonical release-target identity and policy metadata
  freak_lex/       lossless token streams with trivia and diagnostics
  freak_parse/     resilient top-level syntax tree and recovery nodes
  freak_expand/    identity ExpandedFile/provenance forwarding into HIR
  freak_hir/       top-level item lowering, normalized alias-target type facts, and stable def ids
  freak_resolve/   file-local semantic index and duplicate diagnostics
  freak_ty/        item-level signatures and primitive type helpers
  freak_mir/       persistent Built-MIR bodies, CFG/storage accessors, validation, diagnostics, snapshots
  freak_mir_build/ stateless HIR+TY to Built-MIR construction and request-scoped lowering scratch
  freak_borrowck/  Meiya borrow-check paths and result scaffold over MIR bodies
  freak_mir_transform/ Runtime MIR stage: owns the Meiya handoff codegen lowers from
  freak_codegen_llvm/ LLVM-facing declaration and call-plan lowering over MIR/TY
  freak_query/     memoized query cache prototype
  freak_driver/    early driver facade over the V4 services
  freak_editor/    semantic-at, hover, definition, symbols, and completion analysis
  freak_snapshot/  00-Unit workspace snapshots, manifests, diffs, health, restore
  freak_lsp/       transport-facing LSP facade over editor analysis and diagnostics
```

Current FREAK compilation still works best with concatenated source files, so these crates use globally unique `v4_` names and a dependency order that can be flattened by a later bootstrap script:

```text
freak_span -> freak_diag -> freak_macro_api -> freak_arena -> freak_intern -> freak_session -> freak_target -> freak_lex -> freak_parse -> freak_expand -> freak_hir -> freak_resolve -> freak_ty -> freak_mir -> freak_mir_build -> freak_borrowck -> freak_mir_transform -> freak_codegen_llvm -> freak_query -> freak_driver -> freak_editor -> freak_snapshot -> freak_lsp
```

`crate-sources.manifest` is this development order; `check_v4.py`,
`build_v4.py` and the stage 1 self-host build read it. The locked public
bootstrap keeps its own `bootstrap-sources.manifest`, whose hash
`bootstrap.lock` pins together with the frozen source commit, so a new crate
(such as `freak_mir_transform`) is added to `crate-sources.manifest` only.
The boundary check requires the frozen list to remain an ordered subsequence
of the development list.

The boundary shape follows the architecture manifesto even though the initial code uses simple arrays and encoded words. That is deliberate: the first goal is to make the 00-Unit data model executable before replacing the internals with richer shapes, arenas, and persistent caches.

Token-boundary lookup uses a lexer-owned derived index of decoded start/end
offsets. Each column records its ordering during token construction, so ordinary
streams use binary search while unordered or malformed restored spans preserve
the first matching token in original order. Parser queries retain `end > offset`;
HIR, TY, and MIR construction retain `start >= offset`, including trivia and
zero-width EOF. Missing index storage falls back to the original span query.
Append and stream-slot restore maintain the index; restore releases the replaced
index array. It is derived storage, not an additional snapshot field or a new
TY/MIR token-facing dependency. `token_boundary_index_smoke.fk` compares both
contracts against their original linear queries over live, empty, malformed,
unordered, restored, appended, and reused streams.

`freak_target` is the host-independent authority for the four current release
target identities and their canonical metadata: architecture, OS/environment,
pointer width, endianness, C data model, object format, symbolic link/entry
policies, artifact suffixes, and the deliberately conservative
calling-convention acceptance matrix. It does not probe the host or toolchain,
calculate physical type layout, lower function ABI signatures, or select LLVM
calling-convention spellings. Those later subsystems must consume this target
identity rather than create parallel target tables.
The v1 record admission budget is 512 bytes, larger than every canonical
record. Validation and raw framed-field readers reject oversized input before
parsing, bounding bootstrap word-scanning work on malformed records.

`freak_mir` owns the persistent Built-MIR representation: stable file/body and
node identities, CFG/local/place/rvalue storage, validation, diagnostics, and
the byte-stable MIR snapshot v10 protocol. `freak_mir_build` is the stateless
construction policy layer over HIR and TY. It keeps only request-scoped loop,
scope, and trust-lowering scratch and preserves `v4_mir_lower_ty` as the public
driver entrypoint. Meiya, codegen, query, and snapshot code consume the
representation directly; Meiya and LLVM own their TY-backed interpretation of
stored call spellings through canonical TY queries and never call construction
tasks. Return-loan source mapping remains Meiya-owned interpretation of
Built-MIR plus TY facts; persisting that derived policy would require an
explicitly versioned semantic/snapshot slice rather than this mechanical move.
The builder
calls `freak_span` and `freak_diag` directly and reads no token. `freak_hir`
owns the source forms: tasks that take a stream and a pair of positions and say
how that region is written. TY, the builder and the editor ask those.
`check_v4.py` pins every direct span, diagnostic and span-sentinel symbol in an
exact allowlist and holds the lexer, parser, token-kind and expansion lists at
empty. HIR's literal scans are private to it, and its cursor and doc-comment
readers are for the editor alone. Source forms are computed when asked; they
are not HIR rows and are not in the HIR snapshot.

`freak_expand` is currently an identity-only architecture stage. Its internal
ExpandedFile arena records an internal arena id, source file, forwarded parse
tree, and deterministic `identity:fileN:treeN` provenance. HIR always lowers
that carrier, including through its compatibility tree entrypoint. The public
`ExpansionId` and generated-node provenance value contracts live only in
`freak_macro_api`; expansion exposes narrow delegating bridges instead of
defining competing types. This bootstrap does not define user macros, attribute
rewriting, hygiene, gensyms, or execution hooks, and preserves all existing
frontend semantics.

## Crate Boundary Rules

`freak_macro_api` is the single public ownership boundary for future macro
contracts. It owns `ExpansionId`, generated-node provenance, `MacroContext`,
immutable source/AST/node/span view handles, and structured macro diagnostics.
Its v1 capability set is closed to read-only views, diagnostic submission, and
syntax builders; unknown capabilities fail closed. Filesystem, network,
environment, clock, randomness, and process access are not capabilities.
Span views are canonical and bounded by their source metadata. Structured
diagnostics preserve their own length-prefixed fields; conversion to the
bootstrap pipe-delimited compiler diagnostic fails closed when a field cannot
be represented without corruption. A diagnostic span must name the same source
as its expansion identity in both construction and validation. Builder node
spans must likewise belong to the builder context's expansion source; a valid
span from a different source is an invalid contract, not an unsupported one.
Node views require their AST and span handles to name the exact same immutable
source view, including revision. Expansion identities use canonical numeric
fields and carry the owning ExpandedFile slot's semantic restore generation so
restored or reused arena slots cannot impersonate stale macro contexts.

The bootstrap exposes no macro host and executes no built-in or third-party
macro. Diagnostic submission and builder operations return deterministic
`unsupported` results without mutating compiler state. The major API version is
an exact compatibility boundary; hosts may accept only supported minor versions
within that major. Canonical contexts retain their encoded supported minor
version rather than requiring the host's newest minor. Future expansion code
consumes these public identities, while
dependency guards reject parser/query/TY/MIR/backend internals in the API crate
and reserved macro implementation internals in later compiler crates.

Future V4 work must preserve the split that 00-Unit exists to prove:

```text
storage/query owner -> freak_snapshot formats -> freak_lsp transport wrapper
```

- `freak_driver` orchestrates source setup, core compiler queries, and diagnostics. It must not own snapshot serializers, editor-facing arenas, hover data, completion data, definition records, or document-symbol records.
- `freak_editor` owns editor analysis: semantic-at, hover, definition, document-symbol, and completion arenas plus their query APIs.
- `freak_snapshot` owns all snapshot wire formats, validators, manifests, diffs, health reports, restore coordination, and invalidation contract reports.
- `freak_lsp` owns request dispatch and response envelopes only. It should call compiler APIs and wrap the result as `ok|` or `error|`; it should not store compiler facts or define snapshot formats.

When adding a new V4 tool endpoint:

1. Put the fact storage and query computation in the crate that owns the domain.
2. Put every line format, validator, restore helper, manifest field, diff field, and health field in `freak_snapshot`.
3. Add only the transport method name and wrapper in `freak_lsp`.
4. Add a smoke fixture under `src/compiler/v4/tests`.
5. Run `python src/compiler/v4/tools/check_v4.py`.

## Bootstrap Completion Marker

The **Bootstrap V4** finish line is considered met when all of the following remain true in the tree:

- `python src/compiler/v4/tools/check_v4.py` passes from the repository root.
- `freak_driver` stays limited to source orchestration, core query access, diagnostics, and restore accessors needed by snapshot restore.
- `freak_editor` owns semantic-at, hover, definition, document-symbol, and completion fact storage plus their query APIs.
- `freak_snapshot` owns snapshot formats, manifests, diffs, health reports, restore coordination, and invalidation contract reporting.
- `freak_lsp` stays transport-facing and wraps compiler results as line-protocol `ok|...` or `error|...` envelopes; `tools/lsp_server.fk` serves the same queries over JSON-RPC.
- `src/compiler/v4/tests` continues to exercise the bootstrap slice end to end, including query invalidation, LSP dispatch, unit snapshot restore/diff/health, and the current typed MIR lowering smoke set.

Anything beyond this marker belongs to the next phase: richer language coverage, deeper Meiya borrow analysis, and backend/codegen integration. Do not push those concerns back into `freak_driver` to move faster; that is how the rewrite loop returns.

## Post-Bootstrap Sequencing

After the bootstrap slice, V4 work advances by dependency strata rather than by
bible chapter order or by isolated crate ownership:

1. Semantic Core: stabilize value shapes, variants/routes, aliases, tuple/array
   type forms, and generic propagation as vertical slices across
   `lex -> parse -> expand -> HIR -> TY -> MIR -> editor/snapshot/LSP -> smokes`.
2. Borrow Checker: finish Meiya only after the semantic surface is stable enough
   that new value forms are no longer reopening ownership analysis every week.
3. FFI And Systems Boundary: extend ABI, layout, raw-pointer, and LLVM carriage
   once TY/MIR contracts are settled.
4. Concurrency: land `xm3`, `sortie`, `formation`, `briefing room`, and
   `wingman` only after ownership semantics are coherent.
5. Advanced And Anime Surface: enforce `mood`, `prob`, `power`, `causality`,
   narrative strictness, and richer error voices on top of the stabilized core.

The anti-rewrite rule is simple: do not try to "finish borrowck first" while
Semantic Core forms are still moving. Each new source form must become a full
vertical slice before the next dependency gate opens.
