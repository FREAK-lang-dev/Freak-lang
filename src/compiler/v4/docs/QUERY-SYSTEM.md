# Query system (00-Unit)

00-Unit is the name for V4's "compiler as a database" model: every answer is
a query result keyed by what it was computed from, cached, and thrown away
only when one of its inputs changes. This doc describes what is implemented
today, the gaps to the manifesto's design, and the tooling protocols that sit
on top (snapshots, restore, the language server).

## The pieces

| Crate | Owns |
| --- | --- |
| `freak_session` | The source database: path, text, revision and fingerprint per file id (`v4_source_set_text`, `v4_source_fingerprint`), plus the module table for multi-file builds |
| `freak_query` | The memo table: entries, dependency edges, generations, invalidation log, hit/miss/store telemetry, `explain`, and its own snapshot format (`freak-query-snapshot-v1`) |
| `freak_driver` | The stage queries: one cached entry point per front-end stage, and diagnostics collection |
| `freak_editor` | Editor queries: semantic-at, hover, definition, document symbols, completion |
| `freak_snapshot` | The 00-Unit workspace snapshot: every crate's section, manifest, diff, health and restore |
| `freak_lsp` | Transport: wraps all of the above as `ok|` / `error|` line responses |

## A query entry

`freak_query` stores one record per (key, input fingerprint):

```text
key                 "parse:/abs/prog.fk"
input fingerprint   the source fingerprint the answer was computed from
output              the answer, as a word (for stages: the stage's integer id)
state               valid | dirty
generations         stored-at, last-touched, last event (hit, store:new, miss:dirty, confirm:...)
```

`v4_query_get(key, fingerprint)` returns the output only for a `valid` entry
with that exact fingerprint, and records a hit or a miss.
`v4_query_store(key, fingerprint, output)` writes or updates the entry.
`v4_query_record_dep(from, to)` adds a dependency edge.

## Stage queries

`freak_driver` gives every front-end stage a per-file key and a cached entry
point that follows one pattern: register the text with the session, take its
fingerprint, return the cached id if there is one, otherwise compute the stage
from the previous stage's cached result, store the id and record the edge.

```text
source:<path>
  <- lex:<path> <- parse:<path> <- expand:<path> <- hir:<path>
  <- resolve:<path> <- ty:<path> <- mir:<path> <- borrowck:<path>
diagnostics:<path>  depends on source and every stage key
syntax:<path>       depends on source, every stage key and diagnostics
semantic-at:<path>:<offset>  (freak_editor) depends on source
```

## Invalidation

A change bumps the **generation** (a counter with a recorded reason) and walks
the dependency edges backwards from the changed key, marking every dependent
entry `dirty` at that generation:

- The language server's `didChange` bumps `didChange:<path>` and invalidates
  everything that depends on `source:<path>`
  (`v4_lsp_invalidate_document_queries`).
- Restoring a component from a snapshot bumps `restore:<component>` and
  invalidates the keys that read it.
- `v4_query_invalidate_prefix` dirties every key with a prefix.

A dirty entry is a miss on the next `get`, so the stage recomputes and stores
a fresh entry. `v4_query_explain(key)` prints one key's entries, edges,
dependents, telemetry and invalidation history; `workspace/queryExplain` and
`workspace/queryGraph` expose it to tools.

## Persistence: snapshot, import, restore, confirm

The whole compiler state can leave the process as text and come back:

1. `workspace/unitSnapshot` serializes every crate's section (lex, parse,
   expand, HIR, resolve, TY, MIR, Meiya, diagnostics, editor facts) plus the
   query cache into one 00-Unit payload.
2. `workspace/querySnapshotImport` validates a query payload without installing it.
3. `workspace/querySnapshotRestore` installs it. Restored entries arrive
   **dirty** (`restore:dirty:...`): they are known but not yet trusted.
4. `workspace/querySnapshotConfirm` compares each restored entry's input
   fingerprint with the current source and promotes the matching ones to
   `valid`. Only then do they hit.

Every section has its own validator, so a corrupt or hostile payload is
rejected before any state changes. The protocol details are below under
"Public Tooling Protocols".

## Gaps to the manifesto

The manifesto (`freakc-v4-00-unit-architecture.md`, section 3) describes a
salsa-style database. What exists is the executable skeleton of it:

- **Keys are per file and per stage**, not per item. An edit dirties the whole
  file's chain; there is no item-level or body-level reuse yet.
- **The fingerprint is the text itself** (`v4_text_fingerprint`: length,
  first and last character, then the body). It is exact but not a hash.
- **No early cutoff.** A recomputed stage does not compare its output with the
  old one to stop invalidation from spreading.
- **Lookups scan.** `v4_query_find` walks the entry table linearly.
- **One-shot builds bypass the cache** and call the stages directly (see
  [COMPILER-PIPELINE.md](COMPILER-PIPELINE.md)); only editor and tool
  requests use it. There is no on-disk cache between processes except
  explicit snapshots and the per-module native objects of
  `build_v4.py --incremental`, which also lets the compiler skip the bodies
  of unchanged modules (see "Per-module incremental objects" in
  COMPILER-PIPELINE.md), and no parallel (XM3)
  query execution.

These are the next steps for this subsystem, in roughly that order. The
boundary they must keep: storage and queries in the owning crate, wire
formats in `freak_snapshot`, transport in `freak_lsp`.

The rest of this doc is the protocol record: the language server, the line
protocol, the snapshot codec contract, and the snapshot and restore
endpoints.

## Language server (freak-lsp)

`tools/lsp_server.fk` is a stdio Language Server Protocol server built from
the V4 crates. It speaks JSON-RPC 2.0 with Content-Length framing and answers
from the same incremental queries as the `freak_lsp` facade.

```sh
python src/compiler/v4/tools/build_lsp.py          # writes build/freak-lsp(.exe)
python tests/v4_lsp_server.py                # builds, then runs the contracts
python tests/v4_lsp_server.py build/freak-lsp --compiler path/to/freak
```

Compiler archives containing `v4/freak-lsp` expose it as `freak lsp`. Run
`freak lsp --version` to identify the bundled server without opening an LSP
session. The server reports the same release version in `initialize`.

- Requests: `initialize`, `shutdown`, `textDocument/hover`, `definition`,
  `documentSymbol` and `completion` (trigger characters `.` and `:`).
- Member completion uses compiler type facts for simple local and parameter
  receivers, plus string literals. Set `initializationOptions.languageVersion`
  to `"v4"` to include preview methods and syntax such as named call arguments
  and lifetime names. The default filters these from shipping V3.5 suggestions.
  Both modes currently use V4 analysis, so V3.5-only syntax can limit results.
- Documents: full sync via `didOpen`, `didChange`, `didSave` and `didClose`.
  LSP UTF-16 columns are converted to the crates' byte offsets.
- Diagnostics: `freak check` runs on open and save, as in the Python server.
  Live Maverick diagnostics on every edit are opt-in
  (`maverickDiagnostics: true`), because strict V4 still rejects V3 forms
  such as root statements. `initializationOptions` also accepts the Python
  server's `compilerPath` and `compilerDiagnostics`.
- Memory: the bootstrap runtime does not reclaim words, so a supervisor
  process forwards traffic to an analysis worker and replaces it, replaying
  `initialize` and the open documents, when the worker passes
  `FREAK_LSP_WORKER_MB` (default 1024) or crashes. A request that was in
  flight during a crash receives error -32603.

`textDocument/signatureHelp` shows the declared parameter and return types of
ordinary task calls once both parentheses are present. It highlights the
active positional or named argument using compiler call and type facts.

`tools/lsp_stdio.c` holds the only C: byte-exact framing, JSON string
escapes, URI decoding, `freak check` capture and worker process control.
Protocol logic, JSON navigation and position mapping are FREAK.

## Documentation generator (freak-doc)

`tools/freak_doc.fk` is `freak doc`: it reads the entry through the module
graph, HIR, resolve and TY, takes `---` / `--!` doc comments and
declarations from the joined token stream, and writes a static HTML site
(plus `doc.json` with `--json`). The stylesheet and search script in
`tools/doc_assets/` are embedded by the build. Rules: bible section 13.1.

```sh
python src/compiler/v4/tools/build_doc.py          # writes build/freak-doc(.exe)
python tests/v4_doc.py                       # builds, then runs the contracts
build/freak-doc app/main.fk -o doc --std std --json
build/freak-doc app/main.fk --test --compiler <freak-v4>
```

`--test` builds and runs the doc examples instead of writing pages (bible
13.1): each one becomes `.freak-doctest-N.fk` beside the module it
documents (removed afterwards) and is built with
`<compiler> [--compiler-arg ...] build <src> --output=<program> --opt=0`, the
interface of the `v4/freak-v4` launcher it defaults to. From a checkout,
`tests/v4_doc.py` passes `tests/v4_doc_builder.py`, which builds with
`build_v4.py`; fixtures `tests/v4_doc/drills` (all pass) and
`tests/v4_doc/misfire` (all fail) pin the rules.

## Public Tooling Protocols

V4 tools speak small line protocols. Every transport-facing method is wrapped by `freak_lsp` as either:

```text
ok|<method>
<body>
```

or:

```text
error|<method>|<json-rpc-code>|<message>
```

Snapshot payloads are newline-delimited records. Fields are pipe-separated. Any field that can contain source text, snapshots, diagnostics, paths, or arbitrary payload bytes must be encoded by the snapshot helpers before it is placed on a line. Do not hand-roll escaping in transport code.

### Snapshot codec resource contract

Snapshot escaping, unescaping, line lookup, and field lookup must use the shared `word.snapshot_*` runtime primitives. Those primitives scan their input linearly and allocate each returned word at most once. A snapshot codec must never rebuild an escaped payload one character at a time with `char_at` plus concatenation: the bootstrap word runtime does not yet reclaim those intermediate heap words, so that pattern turns a small checkpoint into quadratic retained memory.

Record serializers must collect complete records in a temporary word array and finish with `word_join(parts)`. Repeatedly assigning `out = out + record` copies every prior record and retains every copied prefix. The native join computes the final byte count first, materializes the payload with one allocation, and consumes the temporary array. Its slot is returned to the runtime free list with a new generation on reuse, so repeated LSP snapshot requests cannot exhaust the LLVM array pool and a stale alias cannot address the replacement array.

Source validation records canonical IDs and paths while it performs the forward envelope scan. It must not reparse every earlier source line to detect duplicates. Manifest, diff-detail, and health serializers use the same join contract, while source diffs index source lines once before comparing paths. The `unit_snapshot_multisource_resource_smoke.fk` fixture exercises 192 source records through validate, manifest, diff, and health under a 64 MB process-tree ceiling.

HIR validation and restore index physical lines with `word.snapshot_lines()`:
the native C and LLVM implementations scan bytes and copy records linearly,
without per-byte `char_at` or per-record substring length rescans. The returned
scratch array owns the line words; `array_release` releases both. Empty input
produces an empty array, while blank/trailing lines and carriage returns are
preserved. Allocation failure returns a negative handle without partial data;
restore acquires the index before changing its live arena. The V3-to-LLVM native
pipeline regression runs the production HIR index helper. Owner and
child slots use bounded arrays sized from observed records, never untrusted
maximum IDs or declared counts. Duplicate, gapped, noncanonical, and orphan
slots fail validation before restore; wire order may place children before
owners. Local annotations use the same physical index with bounded owner/item
metadata and dense per-owner annotation slots; parent span bounds are decoded
once rather than reparsed for every annotation. File-slot reset owns and reuses
all forty-two child arrays, including the four derived semantic lookup indexes
and three shape-field storage arrays, one packed Const-fact array, three
packed route declaration arrays, two packed extern-return arrays, and one packed interpolation-plan array.
Cold initialization owns 45 outer handles;
each new file owns 42 child handles, and both failure cleanup and slot reuse
cover the complete set. The wire
format is v12: semantic lookup
indexes are rebuilt from validated stored facts,
not serialized as additional authority. Annotation ordinals preserve physical
record order within each item; a separate sorted offset index supports exact
declaration-start lookup in logarithmic work, while ordinal/count and task-return
lookups use direct item indexes. Construction helpers invalidate indexes;
completed lowering and whole-snapshot restoration finalize them before exposing
semantic queries. Lookup paths do not rebuild indexes or reconstruct syntax.
Parse publishes a derived closure-child index behind its existing count and
ordinal readers. It preserves physical child order for ClosureExpr,
ClosureParam and ClosureBody; other kinds and invalid parent keys retain the
original scanner. A closure-free tree owns a four-cell known-empty header.
A nonempty tree owns `4 + 6N + C` cells for N stored nodes and C indexed
children. One new outer registry retains at most one child per published tree.
Construction and supported node mutations advance the Parse revision; readers
stay cold until explicit publication after parsing or complete restore.
Replacement publication releases the previous derived child. Unavailable
storage retains authoritative scans and adds no snapshot fields.
MIR CFG validation counts predecessor edges once per body using one released
scratch child. Both If arms count, including equal targets; unavailable scratch
retains the original scanner and diagnostic order.
MIR body-control queries use an exact Never count in the existing statement-link
child: four summary cells precede its physical statement links. The block index
and Never summary have independent readiness. Append, type setters and slot
overwrites maintain the count; body replacement and successful compaction
invalidate it. Explicit lookup finalization rebuilds a cold summary, while
unavailable storage retains the allocation-free authoritative scan. Same-size
direct type-column edits must explicitly invalidate the summary; handle and
length changes are detected automatically. This adds no handles or snapshot
fields and preserves the existing control traversal limits.
Meiya mutable-exclusivity checking uses one request-owned candidate child for
large bodies. Loans proven to have no cross-block holder remain in their own
block's physical-order chain; expression, explicit, complex and malformed loans
remain conservative global candidates. Merging both chains preserves the first
physical conflict. It caches no holder or provenance result, retains every
conflict predicate, and releases scratch after checking. Small requests or
unavailable scratch use the original scan. Many genuinely spanning loans can
still require quadratic comparisons.
The [compiler scaling checkpoint](../../../../benchmarks/v4/compiler_superlinear_speed.md)
records pinned before/after measurements, complete output equivalence and
remaining workload costs. Regression guards count actual getter/work activity;
CI also retains checked task-count and long-body timing measurements.

Task-parameter owner and `(item, ordinal)` lookups use stable sorted physical
record IDs and lower-bound search, preserving the first physical duplicate.
Partial construction and direct slot mutation retain linear first-match lookup
until finalization; parameters remain visible before their owner record exists.
HIR also retains ascending physical Impl candidates. A file with no Impl items
answers a completed candidate walk without inspecting ordinary items. MIR's
method and operator searches consume that walk through TY and preserve the
existing doctrine, target, instance and first-method predicates; numeric types
can still match user impls. This index occupies one packed child per HIR file.
TY retains one derived hash table per file for signature names, kind families,
the combined type family, and definition identities. Exact stored keys and
ascending physical IDs preserve first-match behavior across duplicate kinds.
Owner creation and ordinary appends maintain ready tables; direct slot
overwrites invalidate them, and complete lowering/restoration rebuilds from
active rows. Lookups read ready tables or fall back to authoritative linear
facts. Explicit owner finalization can recover after handle pressure clears.
Retained capacity never
adds inactive signatures to the lookup result or snapshot vocabulary.
Resolve retains one packed array containing name and name/kind hash tables.
Appends preserve the first physical symbol and update the tables incrementally.
Direct row restores invalidate them; complete loose-v1 restoration rebuilds
from final stored slots, including reordered, repeated and sparse rows.
Exact-key comparisons handle collisions, and unavailable index storage retains
linear lookup. Both name indexes remain derived and absent from snapshots.
The token-facing Impl compatibility boundary additionally uses a TY-owned
packed cache per observed HIR file: item start/end tokens and ordered Impl
method start/end tokens and ascending physical IDs for qualified Impl owners.
Its logical size is `9 + 6I + 2M + Q` cells for I items, M methods and Q
qualified Impl owners, with one retained child and no scratch handles.
Doctrine-method lookup walks this qualified list while retaining the existing
doctrine, owner and method matching rules. Publication
captures HIR, Parse and Lex owner revisions plus tree/stream identities;
same-size edits and restored/reused owners make reads cold until explicit
publication. Supported raw token/node edits call `v4_lex_note_stream_mutation`
or `v4_parse_note_tree_mutation`; token edits discard Lex offsets, which can
be republished with `v4_lex_rebuild_boundaries`. An unavailable revision array
keeps TY cold while Lex's original span scanner remains correct. These epochs
and token caches add no snapshot fields and do not persist method semantics.
MIR retains independent body-definition and body-name hash tables in one
file-local packed child (`3 + 2C` cells for bucket capacity C), plus two packed
children per body for block summaries and physical statement links. Definition
and name matches each retain the first physical body; literal `say` variadic
promotion also uses the name index for its common miss. Construction
maintains counts/links during live lowering; direct restores invalidate them,
and complete restoration republishes them. First return/condition ordering
and cold scans remain unchanged. Added costs are three global registries,
three file children and two body children, with no per-block handles.
Meiya retains one packed statement-to-path table per result, after its four
authoritative path columns, and one registry child per file. Numeric keys
include negative and sparse statement IDs; allocation follows observed path
count. Appends maintain physical path order, direct restores stay cold, and
whole restoration rebuilds. The block consumers use MIR's first/next walk.
Mutable exclusivity first inspects actual path kinds once. Files without
`Loan`/`LoanMut` rows skip write-by-path comparisons; stored loan summaries
cannot justify that shortcut. Loan-bearing comparisons and diagnostic order
retain their existing behavior.
These lookup readers never allocate or publish derived indexes, and derived
replacement children are released. Existing authoritative MIR/Meiya restore
storage retains its separate lifetime policy; bounded derived storage does
not imply bounded repeated whole-component restoration.
The annotation and return records require their exact field widths, and
duplicate annotation declaration starts within one file/item are rejected
before restoration. Capacity preflight preserves live facts when the extra
file-slot and index-scratch handle budget is unavailable.
Recoverable HIR allocation failure is not a semantic result: driver and editor
queries propagate failure without caching it or publishing empty downstream
facts. Retrying the same source after releasing handles recomputes the missing
facts. An invalid HIR handle is never reported as `hir-ok`.
Task returns also use bounded owner/item indexes
and require exactly one fact per ordinary Task, including when the payload
declares zero returns. `hir_snapshot_scaling_smoke.fk` covers 64/512 aliases,
512 annotations, 512 task returns, 512 parameters/tasks, 64 owners, long parent
records, malformed records, and repeated scratch-capacity
checks under a 1,024-handle limit and 64 MB process-tree ceiling.

Temporary graph, worklist, seen-set, and serializer arrays are request-scoped resources. Every path that allocates one must either consume it with `word_join` or release it with `array_release`, including failure exits. `mir_snapshot_resource_smoke.fk` repeatedly validates accepted and cyclic MIR graphs, and `query_invalidation_resource_smoke.fk` combines 96 `didChange` requests with 600 direct dependency invalidations. These C-backed resource fixtures are compiled with a test-only 1,024-live-handle limit matching the LLVM runtime pool; the production C runtime remains dynamically sized. Each fixture measures all remaining handle capacity before and after its workload and ends with a fresh-array probe under a 64 MB ceiling, so even one leaked handle fails instead of hiding behind low RSS or spare C table capacity.

Executable smoke runs report peak process-tree memory and have a 512 MB default ceiling. Every snapshot-named fixture uses a tighter 128 MB ceiling, and generated-C compilation is capped at 1 GB. Windows children start suspended, are assigned to a kill-on-close Job Object with an aggregate commit limit, and resume only after assignment, making that ceiling OS-enforced for the complete tree. POSIX runs use a fresh process group with group-wide RSS and swap monitoring; this is a sampled ceiling rather than a hard kernel allocation limit on hosts without an available cgroup controller. Stdout and stderr are drained by bounded readers with an 8 MB ceiling per stream, so a noisy descendant cannot move the same failure into Python's memory or a giant log file. Crossing a monitored ceiling terminates the entire process tree and fails the gate before sustained growth can expand the host pagefile.

The Python check coordinator streams generated C one fixture at a time. It never keeps a workspace-sized artifact dictionary: each C program is compiled or validated, released, and collected before the next fixture. Post-collection checkpoints enforce a 256 MB retained-memory ceiling and print the observed peak at the end of the run. The sample is current private usage on Windows, current RSS plus swap on Linux, and current RSS from `proc_pidinfo` on macOS; it is not a process-lifetime high-water mark. The checker self-tests this sampler before doing expensive work and fails closed if sampling is unavailable on Windows, Linux, or macOS. This ceiling covers the coordinator; the child-process ceilings above independently cover Clang and executable smokes.

The bootstrap `word` runtime still uses process-lifetime storage for completed word values. The 80-snapshot soak therefore measures and gates bounded linear retention under the 128 MB ceiling; request-scoped word arenas or full word reclamation remain runtime work beyond this bootstrap guard. The codec contract above removes the catastrophic quadratic copies and handle exhaustion, but it does not claim general-purpose garbage collection.

### `workspace/unitSnapshot`

Produces the current 00-Unit workspace snapshot. The method does not require a text payload.

```text
00-unit-snapshot|format=freak-00-unit-snapshot-v3|sources=<count>|sections=15|identity=<escaped-checkpoint-identity>
unit-source|<file-id>|<escaped-path>|<revision>|<escaped-fingerprint>|<escaped-text>
unit-section|<section-name>|<escaped-checkpoint-identity>|<escaped-section-payload>
end|freak-00-unit-snapshot-v3
```

The source records describe the current `freak_session` source database. The checkpoint identity folds the source identity and content digests for all 15 sections in canonical order, including identity expansion between parse and HIR, so a section cannot be transplanted from a different checkpoint even when source text is unchanged. This is an integrity checksum, not an authentication primitive. Section records are owned by `freak_snapshot`; each section is allowed to change internally only when its format helper and validator change together. Standalone expansion- and HIR-component restore dirty their cached query families and transitive dependents before arena-slot reuse; full prevalidated 00-Unit restore instead keeps both component restores raw before installing the checkpoint's saved query section. HIR v12 validation requires canonical alias-target, local-annotation, ordinary-task declared-return/parameter, Const, shape-field, and route-case/field spans; exact child ownership/slot identity; closed return-form and parameter-mode vocabularies; exact declared counts; and validation-before-mutation restore. Adding the expansion section changes the complete checkpoint format from v2 to v3; v2 payloads are rejected rather than reinterpreted.

Standalone component restore accepts structurally validated, detached records;
it does not authenticate the payload or prove that its file/expansion IDs match
the caller's live source context. Treat these payloads as trusted compiler state.
Callers must serialize arena mutation and supply matching source/parse/expansion
provenance before combining independently restored components with syntax-backed
queries. The full 00-Unit envelope provides checkpoint integrity/linkage checks,
not authentication or concurrent-restore safety.

### `workspace/unitSnapshotManifest`

Validates and summarizes a 00-Unit snapshot. With no text payload, it summarizes the current workspace snapshot. With a text payload, the payload must be a `freak-00-unit-snapshot-v3` document.

```text
00-unit-manifest|format=freak-00-unit-manifest-v1|ok=<0-or-1>|payload-format=<format>|payload-bytes=<bytes>|payload-lines=<lines>|sources=<count>|declared-sources=<count>|sections=<count>|declared-sections=<count>|malformed=<count>|validation=<escaped-message>
source|<file-id>|path=<escaped-path>|revision=<revision>|fingerprint-bytes=<bytes>|text-bytes=<bytes>
section|<section-name>|bytes=<bytes>|lines=<lines>|records=<records>|ok=<0-or-1>|validation=<escaped-message>
end|freak-00-unit-manifest-v1
```

Use this endpoint for import validation when a caller does not want to mutate compiler state. Validation can run in a fresh process: TY records receive detached structural validation, then `freak_snapshot` installs only the serialized source/lex/parse/expand/HIR/resolve context, runs strict TY linkage checks, and rolls the parent arenas back before returning. There is no public `workspace/unitSnapshotImport` endpoint yet; validation-only imports are modeled as manifest or health requests.

Temporary parent-context probes use raw component restores, not publication
wrappers. They preserve live query bytes, generations, dirtiness, invalidation
counters, and telemetry, and restore the semantic/per-slot expansion generations
alongside the parent arenas. Existing public expansion IDs therefore remain
valid after accepted, rejected, or repeated validation. Actual component and
full-unit restores still refresh provenance identities. The
`unit_snapshot_validation_query_purity_smoke.fk` fixture guards both behaviors.

### `workspace/unitSnapshotDiff`

Compares two complete unit snapshots. The text payload must be a diff input envelope:

```text
00-unit-diff-input|format=freak-00-unit-snapshot-diff-input-v1
before|<escaped-before-snapshot>
after|<escaped-after-snapshot>
end|freak-00-unit-snapshot-diff-input-v1
```

For in-process tooling and smoke runners, the same envelope also accepts snapshot refs:

```text
00-unit-diff-input|format=freak-00-unit-snapshot-diff-input-v1
before-ref|<escaped-before-ref>
after-ref|<escaped-after-ref>
end|freak-00-unit-snapshot-diff-input-v1
```

The response starts with a summary record, then optional detail records, then the terminator:

```text
00-unit-diff|format=freak-00-unit-snapshot-diff-v1|ok=<0-or-1>|before-ok=<0-or-1>|after-ok=<0-or-1>|before-manifest-bytes=<bytes>|after-manifest-bytes=<bytes>|before-manifest-lines=<lines>|after-manifest-lines=<lines>|sources-added=<count>|sources-changed=<count>|sources-removed=<count>|sources-unchanged=<count>|sections-added=<count>|sections-changed=<count>|sections-removed=<count>|sections-unchanged=<count>|query-invalidations-added=<count>|core-invalidations-added=<count>|syntax-invalidations-added=<count>|lex-invalidations-added=<count>|parse-invalidations-added=<count>|expand-invalidations-added=<count>|hir-invalidations-added=<count>|resolve-invalidations-added=<count>|ty-invalidations-added=<count>|mir-invalidations-added=<count>|borrowck-invalidations-added=<count>|diagnostics-invalidations-added=<count>|editor-invalidations-added=<count>|semantic-at-invalidations-added=<count>|hover-invalidations-added=<count>|definition-at-invalidations-added=<count>|document-symbols-invalidations-added=<count>|completion-invalidations-added=<count>|query-entries-added=<count>|query-entries-changed=<count>|query-entries-removed=<count>|before-validation=<escaped-message>|after-validation=<escaped-message>
source-diff|...
section-diff|...
query-invalidation-diff|...
query-entry-diff|...
end|freak-00-unit-snapshot-diff-v1
```

The invalidation counters are the public contract for source-change reporting. `textDocument/didChange` summaries and 00-Unit diff health must agree on all 18 report-field names and their classification into 15 concrete query families plus the three aggregate totals (`all`/`query`, `core`, and `editor`).

### `workspace/unitSnapshotHealth`

Runs health checks against a snapshot or a snapshot diff input. With no text payload, it checks the current workspace snapshot. With a snapshot payload, it checks that snapshot. With a diff input payload, it checks both snapshots and appends a `health-diff` record.

The diff-input form accepted here is the same `00-unit-diff-input` envelope documented under `workspace/unitSnapshotDiff`, including the `before-ref` / `after-ref` variant for in-process tooling.

```text
00-unit-health|format=freak-00-unit-health-v1|ok=<0-or-1>|snapshot-ok=<0-or-1>|snapshot-bytes=<bytes>|manifest-bytes=<bytes>|manifest-lines=<lines>|sources=<count>|sections-ok=<count>|sections-bad=<count>|query-entries=<count>|query-dirty=<count>|query-invalidations=<count>|query-hits=<count>|query-misses=<count>|query-stores=<count>|validation=<escaped-message>
health-query|ok=<0-or-1>|generation=<id>|generations=<count>|entries=<count>|dirty=<count>|edges=<count>|invalidations=<count>|telemetry=<count>|hits=<count>|misses=<count>|stores=<count>|validation=<escaped-message>
health-section|name=<section-name>|ok=<0-or-1>|bytes=<bytes>|records=<records>|validation=<escaped-message>
health-diff|ok=<0-or-1>|sources-added=<count>|sources-changed=<count>|sources-removed=<count>|sections-added=<count>|sections-changed=<count>|sections-removed=<count>|query-invalidations-added=<count>|core-invalidations-added=<count>|syntax-invalidations-added=<count>|lex-invalidations-added=<count>|parse-invalidations-added=<count>|expand-invalidations-added=<count>|hir-invalidations-added=<count>|resolve-invalidations-added=<count>|ty-invalidations-added=<count>|mir-invalidations-added=<count>|borrowck-invalidations-added=<count>|diagnostics-invalidations-added=<count>|editor-invalidations-added=<count>|semantic-at-invalidations-added=<count>|hover-invalidations-added=<count>|definition-at-invalidations-added=<count>|document-symbols-invalidations-added=<count>|completion-invalidations-added=<count>|query-entries-added=<count>|query-entries-changed=<count>|query-entries-removed=<count>
end|freak-00-unit-health-v1
```

`health-diff` is optional and appears only for diff input payloads.

### Restore And Import Paths

`workspace/unitSnapshotRestore` mutates compiler state from a complete 00-Unit snapshot payload:

```text
ok|workspace/unitSnapshotRestore
00-unit-snapshot-restore ok=<0-or-1> ...
```

Per-section restore endpoints accept a section snapshot payload and return the section restore report:

```text
workspace/lexSnapshotRestore
workspace/parseSnapshotRestore
workspace/expandSnapshotRestore
workspace/hirSnapshotRestore
workspace/resolveSnapshotRestore
workspace/tySnapshotRestore
workspace/mirSnapshotRestore
workspace/borrowckSnapshotRestore
workspace/diagnosticsSnapshotRestore
workspace/semanticSnapshotRestore
workspace/hoverSnapshotRestore
workspace/definitionSnapshotRestore
workspace/documentSymbolsSnapshotRestore
workspace/completionSnapshotRestore
```

Requests without the required text payload return `error|<method>|-32602|method requires snapshot text`.

Query cache import and restore are separate because the query engine is allowed to validate cache payloads without installing them:

```text
workspace/querySnapshotImport
workspace/querySnapshotRestore
workspace/querySnapshotConfirm
```
