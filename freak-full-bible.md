# FREAK FULL LANGUAGE BIBLE
## The Complete Authoritative Reference — Full Language, No Exclusions
### Version: Alternative-4 Edition | Status: Authoritative | Supersedes: freak-lite-bible.md

---

## WHAT THIS DOCUMENT IS

This is the complete FREAK language specification. It covers every feature
of the full language including all features excluded from FREAK Lite.

FREAK Lite (the Python → C transpiler) implements a subset of this.
The full FREAK compiler (self-hosting, written in FREAK itself) implements all of it.

When building the self-hosting compiler, use this document, not freak-lite-bible.md.

Pipeline (full compiler):
  .fk source → Lexer → Parser → Type Checker → Borrow Checker →
  Anime Layer → IR → Optimizer → Native Binary

---

## SECTION 0: IMPLEMENTATION STATUS

> **Read this first.** The bible describes the *full* language. The *current*
> compiler ships a subset of it. This section is the single source of truth
> for what works in v0.13.x today vs. what is V4 work.

### 0.1 Status legend

| Tag | Meaning |
|---|---|
| **✅ Implemented** | Feature works end-to-end on the current compiler. Tests exist. |
| **⚠️ Partial** | Parsed and recognized, but enforcement / runtime is incomplete. The syntax compiles but the semantic guarantee in this bible may not hold. |
| **🔜 V4** | Specified here, **not in v0.13.x**. Ships with the V4 self-hosting compiler. v0.13.x parsers may reject the syntax outright. Do not depend on these features yet. |

> Whenever a section, sub-section, or row carries the **🔜 V4** tag, the rule
> below applies: write the code that way for the future, but expect the
> v0.13.x compiler to reject or ignore it. The conformance audit
> (`freak audit-conformance`) skips V4-tagged contracts so v0.13.x stays
> green even while V4 features land.

### 0.2 Section status (V3.5 0.16 and the V4 preview)

| Section | Status | Summary |
|---|---|---|
| §1 Syntax | ⚠️ Partial | Core syntax works (variables, tasks, control flow, shapes, doctrines, closures, pipe, maybe/result, foreshadow/payoff, deus_ex_machina, isekai, eventually). V4 now carries variants/routes, payload pattern destructuring, named call args, primitive type carriers, fixed `[T;N]`, tuples, raw-pointer forms, explicit named lifetimes plus ordinary-task outlives bounds, first-pass `dyn Doctrine` type/object-safety/coercion/editor facts, and first-pass default/`copy`/`move`/`mut` closure capture semantics through resilient parse, HIR, TY, MIR, Meiya, editor, snapshot, LSP, and invalidation queries. Still expanding: `prob_when`, nested and generic closure typing, borrowed-return closure contracts, escaping closure environments, owned dyn values in carriers, maps and loops, and production backend depth for V4-only forms. |
| §2 Advanced Type System | 🔜 V4 | `power<N>`, `prob[lo..hi]`, `causality<T>`, `mood`. None implemented. |
| §3 Concurrency | ⚠️ Partial | Squadron primitives (`xm3`, `sortie`, `formation`, `briefing room`, `wingman`) are V4. V3.5 ships the `oni` std hook (§3.0): stackful green tasks on one thread, `oni::summon("task", arg)`, and `tcp::socket_*` / `time::sleep` / `http_server::next_request` that park inside an oni (a `socket_connect` hostname lookup still blocks). Maverick (V4) has the same hook natively, with V3.5's output. The scheduler, joins and channels live in the hyakki Hangar package. `std::thread::spawn` (escape hatch) is still planned. |
| §4 Borrow Checker | ⚠️ Partial | Phase-1 BC ships behind `--strict-borrow`: mutability + single-owner moves + Copy/Move types. V4 now carries `lend` / `lend mut` parameter and expression contracts, explicit ordinary-task `'long: 'short` bounds with reflexive/transitive cycle-safe closure, controlled named/elided mode-compatible multi-source returned loans, bounded returned-source and provenance caches, body-derived provenance/source discovery through projection/scalar-holder/projected-reborrow/statically resolved call/reordered-argument/CFG-join paths with bounded deterministic loop-header/backedge fixed points, all-candidate final-use liveness (including elided multi-owner results), and task-local fixed-layout lend storage for tuples, fixed arrays, shapes, and route payloads with declaration-keyed child provenance, projection-assignment rebinding (including conservative dynamic-index overlap), field-sensitive liveness, mutable exclusivity, snapshot restore, and all-family invalidation. Generic-call, owner-generic, and `Shared<T>::new` checks recursively expose nominal shape/route lends before substitution; direct nominal impl and overloaded operator calls on lend-bearing owners fail closed, and classifier depth exhaustion has a distinct diagnostic. First-pass closure capture ownership (`CaptureBorrow`, `CaptureBorrowMut`, `CaptureCopy`, `CaptureMove`) with stored-closure loan liveness and OneShot consumption, queryable Meiya-owned loan/move facts, typed loan-holder projections, all-path partial-move repair proof, static/conditional drop markers, first-pass `Shared<T>`/`Weak<T>` surfaces (lowered natively as counted boxes with runtime borrow state, §4.4), and trust-me honor gating also exist. Declaration-order children use `freak-mir-snapshot-v7`; v4/v5/v6 are rejected, and restore re-resolves IDs in a fresh borrowck generation. Ordinary-task fixed-layout aggregate parameters and returns now preserve leaf provenance; non-ordinary aggregate task parameters and returns, dynamic and wrapper containers, lend-bearing aliases/doctrine/callback contracts, signature-derived lifetime solving beyond declared ordinary-task relations, general lexical region inference, `'static`, general arena reclamation, closure `Send`/`Sync`, `direct_order` inline assembly, `copy_nonoverlapping`, and lends of raw-pointer referents remain V4 (each is gated at its rank by the §16.4 honor matrix and refused by name). Unsupported method/dynamic/callback/extern/FFI returned-loan forwarding is rejected; closure syntax exists, but borrowed-return closure contracts and forwarding do not yet. No fixed-aggregate backend or runtime ABI is claimed. |
| §6 Modules + Hangar | ⚠️ Partial | `use`, `hangar.toml`, basic Hangar commands work in V3.5 (V3.5 has no `launch`; its packages export through the manifest). Maverick (V4) builds multi-file programs: a module graph loads `use m::{a, b as c}`, `use m::*`, nested `a::b` paths and `use std::m` from their files, import cycles are allowed (§17.4), `launch` / `launch(universe)` / `launch(package)` parse, only launched items can be imported, and unlaunched tasks of a multi-file build get internal linkage. Every item has a module scope (names repeat across modules; task symbols are `<module>::<name>`), `use m` names a module whose items are `m::item`, and any item can be imported under another name. Hangar path, Git and registry dependencies load through `[exports]` from the graph V3.5's Hangar verifies (`hangar.lock`, `.freak/store/`), and `launch(package)` items stay inside their package. Still V4: `launch use` re-exports, the §17.5 API exposure rules. `hangar search [q]` works on the native CLI. |
| §5 Anime Layer | ⚠️ Partial | `foreshadow`/`payoff`/`isekai`/`eventually`/`deus_ex_machina`/`training arc` parse and are recognized by the auditor; strict enforcement (caller-prefix on `@nakige`/`@experiment`, exhaustive routes, death-flag tiers, eventually on panic, isekai export validation) is V4. V3.5 runs `eventually` at scope exit, LIFO, since 0.16.1, and V4 lowers it the same way, plus `eventually if`. |
| §7 Standard Library | ⚠️ Partial | Implemented: math, string, convert, algorithm, json, http, http_server (bounded V3.5 event-loop transport), oni (V3.5 green-task hook, §3.0), fs, process, time (clocks, dates, time zones and durations, §7.9), bytes, math3d, version, zip; current V3.5 development also includes ordinary `std::test` assertion helpers, an OS-secure `std::random` scalar floor, a `std::crypto` hashing floor (SHA-256, HMAC-SHA-256, PBKDF2) and a `std::tls` TLS 1.2/1.3 client and server floor over TCP sockets (vendored mbedTLS 3.6 LTS, linked only into programs that use it). V3 ui is limited to the LLVM/Windows Win32-GDI floor and COCKPIT remains a Maverick source preview. Planned: thread, anime, narrative, richer test blocks, regex, crypto, ffi, panic. Maverick (V4) builds `std::math`, `std::math3d`, `std::convert`, `std::version` and `std::test` from std/ through `use std::m` with V3.5's exact output (also V3.5's `math::`, `time::`, `process::pid`/`exit`/`platform_name`/`env` and `fs::write`/`append`/`exists`/`delete` builtins), builds `std::json_document` and `std::http_server` natively too (every V3.5 `json_document::` and `http_server::` builtin is a closed intrinsic over the same runtime calls; HTTP request words replace bytes that are not UTF-8 with U+FFFD), builds every `oni::` builtin natively over the same scheduler, and lowers the §7.4 `List<T>`, `Map<K,V>` and `Set<T>` core natively (literals, indexing, `push`/`set`/`get`/`remove`/`add`/`contains`/`length`); the rest of §7.4 is 🔜 V4. |
| §8 Lexer | ⚠️ Partial | All v0.13.x keywords lex. V4 token streams now carry `'a` lifetimes and number suffixes (`42u`/`3.14f`/`42t`/`999b`); the `\|\|` xm3 separator and remaining production recovery depth are still V4. |
| §9 Parser | ⚠️ Partial | Tolerant parsing (`ErrorNode`/`IncompleteNode`, recovery boundaries, IDE-grade incremental parsing) is V4. v1 (Python) parser fails on V3-superset syntax — V3 self-hosting compiler is the bible-conformant parser. |
| §10 Type Checker | ⚠️ Partial | Most semantic checks listed (power arithmetic, prob ranges, foreshadow strict enforcement, classified redaction, full FFI safety) are V4. V4 now validates route exhaustiveness, first-pass `dyn Doctrine` object-safety/coercion contracts, and the basic `@layout(C)` / `packed` / `transparent` contracts; deeper layout and backend guarantees still expand. |
| §11 Code Generation | ⚠️ Partial | Basic codegen works on both LLVM and C backends. Since 0.16.0 the V3.5 LLVM backend builds its module in process through LLVM's IRBuilder (LLVM 22.1.8, linked into release `freak`; Windows binds `runtime/LLVM-C.dll`) and hands clang an object to link; `--llvm-text`, `FREAK_IRBUILDER=off` and LTO builds use the textual `.ll`. V4 lowers `Shared<T>`/`Weak<T>` counted boxes with runtime borrow state (§4.4). LLVM emits LineTablesOnly DWARF (DISubprogram per function + per-instruction `!dbg`). Special codegen for `mood`/variants (V4 lowers `lend dyn D` fat pointers, vtables, owned boxed `dyn D` values in locals, parameters, results, aggregates, lists, `maybe`/`result`, maps, task values and closures, and `Shared<dyn D>`)/optimization pragmas/classified symbol stripping is V4; extern ABI lowering is partial in V4. JIT (OrcJIT) is V4. |
| §12 Build Modes | 🔜 V4 | `slice_of_life`/`mecha`/`shonen_jump`/`final_form`/`alternative` modes are V4. v0.13.x has only LLVM `--opt=0..3` and `--c`/`--llvm` backend selection. |
| §13 Compiler CLI | ⚠️ Partial | Implemented: `run`, `build`, `check`, `transpile`, `version`, `help`, `init`, `flex`, `doctor`, `hangar`, `audit-science`, `audit-trust`, `audit-miracles`, `foreshadow-audit`, `audit-conformance`, `doc` (V4 front end, §13.1); current V3.5 development also provides installed native `freak test` for ordinary programs declared in `[tests]`, and `-o`/`--output` for build/run. V4: `freak vibe`, the `test "name" { ... }` framework, `--voice=…`, `--clearance=…`, `--build-mode=…`. |
| §14 Error Voices | 🔜 V4 | Voice routing (Meiya/Yuuko/Sagiri/Sumika/Kasumi/Takeru/Mana/Hayase/00-Unit per error class) is V4. v0.13.x uses generic phrasing; the borrow checker has signature anime lines (`"Shirogane. You gave this away."`) but they are not character-routed. |
| §15 Cheatsheet | ⚠️ Partial | Reflects §1-§14 status. |
| §16 FFI | ⚠️ Partial | V3.5 (0.16.0) calls C functions in prebuilt `.so`/`.dylib`/`.dll` libraries on both backends: `extern [C, link="..."]` blocks with std::ffi C widths, raw pointers, `@link_name`, `if target_os` blocks, run-time `load="..."` binding, `ffi::*` C-string/memory/loader helpers, and `--link=`/`--lib-dir=` (§16 V3.5 note, §16.7). V4 has landed substantial section-16 work (extern ABI metadata, layout attributes, callback surface validation + `@extern_callback` task export with trampolines, stack-unwinder import diagnostics, raw-pointer `.is_null()`, trust-me-gated `*ptr`/`.read()` read, `*ptr = value`/`.write(value)` write, `.offset(n)`, `.cast<U>()`, fieldless `@repr(...)` route/variant FFI safety, target-width C integer aliases with sign/zero extension and checked narrowing on extern declarations, `@extern_callback` trampolines and extern function pointer calls, native C variadic calls with the default argument promotions, `lend` word extern parameters as `(const char*, size_t)` (§16.1), calls into C refused outside `trust me` (§16.1), the 32-bit `wasm32-unknown-wasip1` target with checked pointer-sized aliases on direct extern calls and named errors for them in callbacks, variadics, C function pointer types, raw pointees and layout queries, and more). Per-landing breakdown lives in [freak-conformance-audit.md §16](freak-conformance-audit.md#§16-system-boundaries-ffi). V4 also lowers native raw allocation and free: `alloc(bytes)` into a `*mut T` binding (zeroed, `alloc(0)` unique, a negative size panics), `free(p)`, `null<T>()`, `zeroed<T>()`, `p.read_unaligned()`, and target-folded `size_of<T>()` / `align_of<T>()` (in constants too, folded when every target agrees, §7.18), all gated by the §16.4 honor matrix. Still V4: runtime panic-catch in trampoline bodies, `copy_nonoverlapping`, `direct_order` inline assembly, `std::os` platform modules, error-code translation. |
| §17 Compiler Internals + IDE | 🔜 V4 | Panic infrastructure, tolerant parsing, AST node IDs, incremental parsing, autocomplete, IDE-mode error reporting are V4. V4 TY now diagnoses alias-cycle loops; the broader 00-Unit IDE/compiler-internals surface remains in progress. |

### 0.3 V4 roadmap and conformance

The V4 self-hosting compiler is the destination for all 🔜 V4 contracts. The
plan is to land v0.13.x as a final patch release, then iterate the V4 work
across multiple milestones until the bible is fully implemented and we tag
1.0.0.

To verify the v0.13.x baseline at any time:

```
freak audit-conformance .
```

This walks the implementation surface (lexer keywords, audit dispatch,
stdlib presence, `--strict-borrow` flag, `deus_ex_machina` enforcement)
and exits zero only when the v0.13.x scope is intact. V4-tagged
contracts are intentionally skipped so this command stays green during
V4 development. A contract the audit document marks `✅ V4` is not skipped:
its row names the safety case, gate or file that proves it, and the command
fails when that proof is missing.

The companion document **freak-conformance-audit.md** at the repo root
holds per-contract verdicts and triage. When a 🔜 V4 row promotes to
⚠️ or ✅, update both that document and §0.2 here.

---

## SECTION 1: SYNTAX — COMPLETE REFERENCE

**Status: ⚠️ Partial.** Core syntax works; gaps tagged inline below.

| Sub-section | Status |
|---|---|
| §1.1 Variables | ✅ Implemented (note: `pilot mut` is a silent synonym of mutable-by-default `pilot`) |
| §1.2 Functions | ✅ Implemented — V4 also carries named call-site arguments through task, generic, instance-method, associated-method, editor, and diagnostic query slices, and lowers `{expr}` string interpolation (V3.5 0.16.1) natively, and closes blocks with `done` (`examples/done_blocks_native.fk`) |
| §1.3 Primitive types | ⚠️ Partial — `num`/`int`/`word`/`bool`/`void` ship in production; V4 also carries `uint`/`tiny`/`char`/`big`/`float`/`float32`/`never`, `[T;N]`, tuple, and raw-pointer type forms through TY/MIR smokes, with scalar LLVM type plans for primitive carriers; full runtime/backend semantics still expand |
| §1.4 Compound types (`maybe<T>`, `result<T,E>`) | ✅ Implemented |
| §1.5 Shapes | ✅ Implemented — V4 also lowers concrete and doctrine-bound UFCS calls through MIR with receiver, argument, and editor diagnostics |
| §1.6 Doctrines | ⚠️ Partial — `Add`/`Sub`/`Mul`/`Div`/`Neg`/`Eq` overloading ships, and V4 native code lowers `Ord` (`compare` to `Order`), `Index` and `IndexMut` (`a[i] = x`) on user shapes and routes with the receiver mode each impl declares; V4 also parses and enforces doctrine bounds plus multi-bound generics across TY/MIR/editor, carries bound static and UFCS calls with instantiated doctrine arguments, preserves body-generic identity over same-named global aliases, diagnoses overlapping bound methods, and provides first-pass `dyn Doctrine` type positions, object-safety diagnostics, coercion checks, MIR method dispatch facts, and editor facts; V4 native code lowers `lend` / `lend mut` `dyn D` parameters as fat pointers over sealed vtables in the layout below, and owned boxed `dyn D` values (locals, by-value parameters, results, aggregate slots, `List<dyn D>` with lent `for each` items, `maybe`/`result` payloads, map values, task values, closures, by-value `self` slots) and `Shared<dyn D>`; `move` captures, generic doctrines and dyn loan results still expand |
| §1.7 Control flow | ⚠️ Partial — V4 carries tuple, fixed-array, and route/variant payload pattern destructuring, canonical terminal conditional chains, condition-first training-session caps plus `with growth` mutation checks, and native `for each` over `List<T>` and fixed arrays `[T; N]` of copy or `word` elements (the loop lends the array, decision 3; other owned elements are refused by name; `examples/parity_blockers_native.fk`); `prob_when` and broader pattern ergonomics remain 🔜 V4 |
| §1.8 Closures | ⚠️ Partial — V4 carries default/`copy`/`move`/`mut` capture environments through HIR/TY/MIR/Meiya/editor/snapshot/invalidation, and native builds lower non-escaping closures in ordinary tasks (stack environment plus code pointer), including nested closures, closures capturing closures, word parameters/results, `move` environments that own words, lists, shapes, sums and boxes (released by the call or, when nobody calls, by the closure) and `mut` captures of owned values; closure results are inferred from the body (TY, analysis MIR, hover and native agree), closures in generic tasks run once per monomorphized instance, and a first effect summary allows `mut` writes to lend-free leaves of loan-bearing captures (natively too: aggregates hold loans stored where they are declared); escaping closures, closures in impl methods, borrowed-return contracts, and `Send`/`Sync` remain 🔜 V4 |
| §1.9 Pipe operator `\|>` | ✅ Implemented |
| §1.10 Error handling (`?`, `or else`, `check`) | ✅ Implemented |
| §1.11 Generics | ⚠️ Partial — basic `<T>` plus doctrine and multi-bound generic constraints work in V4 query slices, including doctrine-bound instance, static, and UFCS method typing with generic doctrine-argument substitution before alias canonicalization and ambiguity diagnostics for overlapping methods. V4 native builds monomorphize generic tasks, generic shapes and routes, and methods of generic impls (one body and one layout per instance, deterministic symbols such as `ident<int>` and `Box<int>::get`, named depth/count/size caps); inferring type arguments from the binding or result, generic task values, and closures inside generic bodies still expand |
| §1.12 Borrow checker | ⚠️ Partial — see §4 |
| §1.13 Modules | ⚠️ Partial — see §6 |
| §1.14 Variants & aliases | ⚠️ Partial — V4 parses aliases and `variant` declarations through the route-family sum-type representation. Alias targets and route/variant declaration form, ordered case inventory, and payload-field names/types/spans are stored and snapshotted in HIR; TY/editor declaration readers consume these facts without reconstructing tokens. Discriminant evaluation, remaining signature/type families, and MIR bodies retain separately bounded syntax-facing adapters. Payload constructors, exhaustive `when`, alias-backed and alias-nominality diagnostics, recursion checks, import expansion, phantom generic alias erasure, bounded recursive generic walks, and editor/query facts are covered; final backend layout still expands |
| §1.15 Literals | ⚠️ Partial — fixed-array `[T;N]` literals, repeat-fill `[0; 100]`, numeric suffixes, integer root-constant arithmetic for array lengths, and root-const tuple/list/repeat-fill plus generic shape/route-constructor and const-task-call type inference with constructor-payload and declared-initializer diagnostics work in V4; full const-expression evaluation remains 🔜 V4 |
| §1.16 Bitwise operators, `0x`/`0b` literals | ✅ Implemented — V3.5 since 0.16.1; V4 lowers the same operators, compound forms and literals natively (`examples/bitwise_native.fk`), with `\|>` as its loosest operator |

### 1.1 Variables

```
pilot x = 42
pilot name = "Takeru"
pilot active = true
pilot ratio = 3.14
pilot x: int = 42           -- explicit type annotation
pilot x: word = "hello"
```

- `pilot` is the variable keyword — you are assigning a pilot to a mission
- Type annotation optional — inferred from value
- Semicolons optional everywhere
- Mutable by default
- Immutable binding: `fixed pilot x = 42` or `grounded pilot x = 42` — cannot be reassigned
- `grounded` is contextual only before `pilot`, with spaces or tabs between the
  words. LF, CRLF, bare CR and comments do not join the pair. It remains a usable
  name elsewhere.
- Mutation diagnostics preserve the written spelling: `fixed pilot cannot be modified` or `grounded pilot cannot be modified`.
- `pilot mut` is a silent synonym of `pilot`, including under `--strict-borrow`.

**V3 program entries:** a script without `task main()` runs executable root
statements and binding initializers in source order. A program with `main` may
contain root declarations but rejects executable root statements. Empty,
comment-only and declaration-only programs without `main` fail at the user
entry path. The explicit V4 host bootstrap compatibility profile is unchanged.

**Word ordering:** `<`, `>`, `<=` and `>=` compare two Words by unsigned UTF-8
bytes and return `bool`. A shorter prefix sorts first; uppercase ASCII sorts
before lowercase. Embedded NUL bytes participate in ordering. Comparison is
not locale-aware; mixed Word/numeric ordering is a type error.

### 1.2 Functions

```
task add(a: num, b: num) -> num {
    give back a + b
}

task greet(name: word) -> void {
    say "Hello, {name}!"
}

-- Arrow shorthand (single expression)
task square(x: num) => x * x

-- done keyword closes blocks (identical to })
task cube(x: num) -> num
    give back x * x * x
done

-- Named parameters at call site
task connect(host: word, port: int, timeout: int) -> result<Connection, word>

connect(host: "localhost", port: 8080, timeout: 30)
```

- `task` — function keyword
- `give back` — return keyword
- `say` — print keyword (always available, no import)
- String interpolation: `{expr}` inside double-quoted strings. A body that
  is a path (an identifier followed by zero or more `.field` hops) or that
  reads like an expression is evaluated, and its value must be `word`, `int`,
  `num`, or `bool`: `"{name}"`, `"{n * 100 / total}%"`, `"{luck(n)}"`,
  `"{p.hp + 1}"`. A body reads like an expression when, after trimming
  whitespace, it starts with an identifier/keyword, digit, `(`, `+`, `-`,
  `!`, or `~` and every `:` in it is part of a `::` between two names
  (`{1 + process::args_count()}` is fine; `{a: 1}` stays literal
  object/JSON-like text). Inside a body, write string literals with escaped
  quotes: `"{fs::exists(\"a.txt\")}"`. In V3.5 such an inner string cannot
  hold its own `{...}` or an escaped quote; bind it to a name first
  (`pilot q = "a\"b"` then `"{echo(q)}"`). A missing `}` is an error when the
  body could only be code: a path, a single word or number (`"{name"`,
  `"{true"`), or an expression-like body holding `(`, `)` or an operator
  symbol (`+ - * / % = < > & | ^ ~`). Other unmatched braces, empty braces
  and other brace text remain literal (`"{see notes"`). Use `\{` and `\}` to spell literal braces, for example
  `"\{score + 1\}"`. (V3.5 since 0.16.1. V4 lowers the same bodies
  natively, `src/compiler/v4/examples/v35_additions_native.fk`; an inner
  string there takes the ordinary escapes but no braces.)
- `{}` and `done` are identical block delimiters. A `done` that starts its
  line closes the innermost block: a block header line without `{` (`task`,
  `if`, `else`, `repeat`, `for each`, `when`, `eventually`, ...) opens one
  that a `done` at the header's indentation closes, and otherwise `done`
  closes the innermost `{`. A `done` after code on its line is an error.
  (V4; V3.5 accepts neither form.)

### 1.3 Types — Primitive

| FREAK type  | Notes                                                          |
|-------------|----------------------------------------------------------------|
| num         | 64-bit float. Default numeric type. Context-narrows to int.   |
| int         | 64-bit signed integer                                          |
| uint        | 64-bit unsigned integer                                        |
| tiny        | 8-bit unsigned (single byte)                                   |
| float       | 64-bit IEEE 754 double (explicit)                              |
| float32     | 32-bit IEEE 754 single                                         |
| big         | Arbitrary precision integer. Heap-allocated. Never overflows.  |
| word        | UTF-8 string. Fat pointer (data + byte_len + char_count).      |
| bool        | Boolean. true/false/yes/no/hai/iie all valid literals.         |
| char        | Unicode scalar value (32-bit codepoint)                        |
| void        | Unit type. Absence of value.                                   |
| never       | Bottom type. Produced by `panic`, `process::exit`, infinite loops. Coerces to any type. |
| [T; N]      | Fixed-size array. Stack-allocated. Size known at compile time. |
| (A, B, ...) | Tuple. Heterogeneous fixed grouping.                           |
| *T          | Raw immutable pointer. Only dereferenced inside trust-me blocks.|
| *const T    | C-style spelling alias for `*T` in FFI signatures.             |
| *mut T      | Raw mutable pointer. Only inside trust-me blocks.              |

The V4 native integer contract is checked arithmetic for `int`, `uint`, and
`tiny`: addition, subtraction, multiplication, negation, division and remainder
must report a runtime error when the mathematical result is outside the type's
range. Division and remainder by zero also report a runtime error. Signed
minimum divided by, or reduced modulo, `-1` is an overflow error. These rules
apply at every optimization level, without an opt-in checking flag. Native
compiler integration and boundary proofs remain release gates; this contract
does not claim that the shipping V3 backend has adopted these rules.

### 1.4 Types — Compound

```
maybe<T>           -- optional value
some(42)           -- construct with value
nobody             -- empty

result<T, E>       -- success or failure
ok(42)             -- success
err("message")     -- failure

List<T>            -- dynamic array
[1, 2, 3]          -- literal

Map<K, V>          -- hash map
{ "key": value }   -- literal

Set<T>             -- unique value collection
Lineup<T>          -- FIFO queue

(A, B)             -- tuple
(42, "hello")      -- literal
```

### 1.5 Shapes (Structs)

```
shape Point {
    x: num
    y: num
}

-- Instantiate
pilot p = Point { x: 3.0, y: 4.0 }

-- Methods via impl
impl Point {
    task distance(self, other: Point) -> num {
        pilot dx = self.x - other.x
        pilot dy = self.y - other.y
        give back (dx*dx + dy*dy).sqrt()
    }
}

-- Shapes with generic fields
shape Pair<A, B> { first: A, second: B }
```

### 1.6 Doctrines (Traits)

```
doctrine Displayable {
    task display(self) -> word
}

impl Displayable for Point {
    task display(self) -> word {
        give back "({self.x}, {self.y})"
    }
}

-- Generic with doctrine bound
task print_it<T: Displayable>(val: T) {
    say val.display()
}

-- Multi-bound
task log_sorted<T: Comparable + Displayable>(items: List<T>) { ... }

-- Built-in operator doctrines
doctrine Add     { task add(self, other: Self) -> Self }
doctrine Sub     { task sub(self, other: Self) -> Self }
doctrine Mul     { task mul(self, other: Self) -> Self }
doctrine Div     { task div(self, other: Self) -> Self }
doctrine Neg     { task neg(self) -> Self }
doctrine Eq      { task equals(self, other: Self) -> bool }
doctrine Ord     { task compare(self, other: Self) -> Order }
doctrine Index   { task index(self, i: uint) -> T }
doctrine IndexMut { task index_mut(lend mut self, i: uint, value: T) -> void }

-- compare gives back route Order { Less, Equal, Greater }:
-- a < b is compare == Less, a >= b is compare != Less (likewise > and <=)
-- a[i] = x calls index_mut; a[i] reads through index

-- Operator overloading: implement Add and + works
impl Add for Vector2 {
    task add(self, other: Vector2) -> Vector2 {
        give back Vector2 { x: self.x + other.x, y: self.y + other.y }
    }
}
pilot v = v1 + v2   -- calls freak_add_Vector2
```

Doctrines dispatch statically by default. A generic bound such as
`T: Widget` monomorphizes like a disciplined TSF production line: fast,
predictable, and not interested in your feelings.

Use `dyn DoctrineName` for dynamic dispatch when values of different
concrete types must share one collection or API surface.

```
doctrine Widget {
    task draw(lend self, canvas: lend mut Canvas) -> void
    task event(lend mut self, ev: UiEvent) -> bool
}

shape Button { text: word }
shape Label { text: word }

impl Widget for Button { ... }
impl Widget for Label { ... }

pilot widgets: List<dyn Widget> = []
widgets.push(Button { text: "Deploy" })
widgets.push(Label { text: "Status: green" })

for each w in widgets {
    w.draw(lend mut canvas)    -- vtable call
}
```

V4 00-Unit status: the query stack now validates unknown doctrines, first-pass object-safety, concrete/generic coercion into `dyn Doctrine`, MIR method-call facts, and editor hover/definition/completion facts. V4 native code now lowers the first slice: `lend w: dyn D` and `lend mut w: dyn D` parameters are the fat pointer below, MIR Build seals one constant vtable per (concrete type, doctrine) pair, and a dyn call loads its method's slot and calls it with the data pointer as the `lend self` / `lend mut self` receiver. The vtable header is `type_id, size, align, drop, clone` in that order (`clone` is null, which is `nobody`), followed by one slot per doctrine method in declaration order. Owned dyn values are native too: an owned `dyn D` is the same fat pointer whose data points at a heap box it owns, made at each coercion point and released through the vtable's `drop` entry where the borrow checker's drop plan says; they live in locals, by-value parameters, results, shape, tuple, array and route payload slots, `List<dyn D>` elements, `maybe`/`result` payloads and `Map` values, and cross task values and closures. A `for each` item of a `List<dyn D>` is a loan of the element, because an erased value has no clone. The language has no `Box`: an owned `dyn D` is itself the box. A by-value `self` method's slot moves the value out of the box and frees it. Still V4 work, refused by name: sets of dyn values (they have no hash), `Map.get` of them (it answers a copy; lend `m[k]`), moving one out of a map entry or out of a list element that only holds it, lists of `maybe`/`result` values that carry one, and `move` captures.

Object-safety rules for `dyn`:

- A doctrine is object-safe only if each dispatched method has a receiver: `self`, `lend self`, or `lend mut self`.
- Dispatched methods may not be generic.
- Dispatched methods may not mention `Self` in argument or return position except for the receiver.
- Associated constants and compile-time-only requirements are not available through `dyn`.
- Operator doctrines such as `Add<Self>` are usually not object-safe because the right-hand side depends on the concrete `Self`.

Representation:

```
dyn Widget fat pointer:
    data:   *mut void
    vtable: *const WidgetVTable

WidgetVTable:
    type_id: TypeId
    size: uint
    align: uint
    drop: task(*mut void) -> void
    clone: maybe<task(*const void) -> *mut void>
    draw: task(*mut void, lend mut Canvas) -> void
    event: task(*mut void, UiEvent) -> bool
```

Rules:

- `dyn D` is a dynamically sized erased type. It can appear as `lend dyn D`, `lend mut dyn D`, `Shared<dyn D>`, `Weak<dyn D>`, function parameters, return values through owning containers, and collection elements.
- `List<dyn D>` is an owning heterogeneous list. Each element stores a fat pointer and drop glue. If shared graph ownership is needed, prefer `List<Shared<dyn D>>`.
- Converting `T` to `dyn D` requires `impl D for T`.
- Converting `Shared<T>` to `Shared<dyn D>` preserves the reference counts and changes only the pointer metadata.
- Dynamic dispatch is never inferred when static dispatch is possible. Write `dyn` when you want the vtable.
- Downcasting is explicit: `value as? Button` returns `maybe<Button>` for owned objects and `maybe<lend Button>` for borrowed objects.

### 1.7 Control Flow

Statements in a program or block may be separated by a newline or `;`.
A semicolon may also trail the last statement on a line or before `}`.
Newline-separated programs retain their meaning; separators do not create
expression statements. A semicolon ends a bare `give back` in a void task,
while semicolons inside strings or comments are ordinary data. The separator
is not an operator or a replacement for argument/collection commas.

```
-- if/else
if x > 10 { say "big" }
else if x > 5 { say "medium" }
else { say "small" }

-- when (pattern match)
when x {
    1    -> say "one"
    2    -> say "two"
    _    -> say "other"
}

-- when with destructuring
when contact {
    BETA::Soldier { position } -> engage_at(position)
    BETA::BRAIN   { .. }       -> request_orbital_strike()
    _                          -> say "unknown contact"
}

-- for each
for each item in my_list { say item }

-- for each with index
for each (i, item) in my_list.enumerate() { say "{i}: {item}" }

-- repeat N times
repeat 5 times { do_thing() }

-- repeat until
repeat until condition { do_thing() }

-- condition-first loops: both spellings run while the condition is true
repeat while condition { do_thing() }
while condition { do_thing() }

-- experimental V3.5 counted forms
for each i in 0..10 { say i }
for each i in 0..=10 step 2 { say i }
repeat 10 times with i { say i }
for (pilot i = 0; i < 10; i += 1) { say i }

-- training arc: loop guaranteed to eventually terminate
training arc until power >= 9000 max 100 sessions {
    practice()
    receive_trauma()
}
-- compiles to while loop with iteration counter cap
-- compiler warns if max sessions is never reached in testing

-- break and continue work inside all loops
for each item in list {
    if item.skip { continue }
    if item.fatal { break }
    process(item)
}
```

Destructuring patterns cover tuples `(a, b)`, sequences `[a, b]` (fixed
arrays, and lists, where the arm matches exactly that length and `[]` an
empty list) and route/variant payloads `Case { field }`. There is no map
destructuring pattern: a map is read with `m[k]` or `m.get(k)` (§7.4), never
taken apart by a pattern.

The condition of `repeat while` and `while` must be `bool`; it is tested
before every pass, including the first. They share the existing loop rules
for `break`, `continue`, lexical cleanup and early return.

In current development V4, only exact lowercase `while` is reserved.
`While` and `WHILE` remain identifiers in supported declaration positions.
This reservation includes route/variant case names and nested payload fields
and types; quoted tokens and comments remain literal contents.
Loop headers distinguish a known shape/route constructor's payload braces
from the body braces; supported Boolean comparisons can therefore use those
constructors. Frontend/MIR and snapshot acceptance does not extend existing
aggregate-constructor or global-value native lowering limits.

Development V4 closes a completed `when` or `check route` join when every
arm terminates. Following source retains name, type, call, pattern and coverage
diagnostics; ownership checks remain active on the published graph.
A live fallthrough keeps its continuation, and nested
`break`/`continue` edges keep their loop targets. This construction rule does
not relax live CFG validation or snapshot admission.

The three V3.5 counted forms are experimental. Range bounds, an explicit
positive `int` step and a repeat count are evaluated once in source order.
`a..b` excludes `b`; `a..=b` includes it. Empty and backwards ranges run
zero times. Range and repeat indices are fresh immutable `int` bindings,
scoped to the body; a same-named outer binding is restored after the loop.
Invalid constant steps fail compilation and nonpositive dynamic steps fail
controllably at runtime. An inclusive range ending at the largest `int`
finishes without overflowing its internal increment.

The initial C-style form accepts an `int` `pilot` initializer, a `bool`
condition, and an assignment or `int`/`void` expression step. Its initializer
is mutable and local to the header and body; `fixed pilot` is rejected.
`continue` executes the step, while `break` skips it. A `num` bound, count
or step is a type error. `with` and `step` remain contextual identifiers.

### 1.8 Closures and Lambdas

```
-- Arrow lambda
pilot double = |x: num| => x * 2

-- Block lambda
pilot clamp = |x: num, lo: num, hi: num| {
    if x < lo { give back lo }
    if x > hi { give back hi }
    give back x
}

-- No parameters
pilot greet = || { say "Shirogane!" }

-- Capture modes
pilot threshold = 100

-- Default: borrow (immutable borrow of outer vars)
pilot check = |x| => x > threshold

-- copy: copy value into closure (safe across threads)
pilot check2 = copy |x| => x > threshold

-- move: closure takes ownership
pilot handler = move |x| { process(x) }

-- mut: closure mutates captured variable
pilot count = 0
pilot counter = mut |_| { count += 1 }

-- Closure doctrine types (auto-inferred, never written manually)
-- Callable    — borrows captures, callable many times
-- MutCallable — mutates captures, one active call at a time
-- OneShot     — moves captures, callable exactly ONCE
```

> **⚠️ V4 partial — Yuuko found the environment, Meiya guards the door:**
> Maverick's resilient parser records arrow and block closures as `ClosureExpr`
> nodes and emits `IncompleteNode` diagnostics for a missing parameter pipe,
> body marker, expression, or parameter name without abandoning later items.
> HIR normalizes all four capture modes; TY assigns inferred
> `closure[Callable,borrow]`, `closure[Callable,copy]`,
> `closure[MutCallable,mut]`, or `closure[OneShot,move]` identities. MIR lowers
> explicit closure environments with `CaptureBorrow`, `CaptureBorrowMut`,
> `CaptureCopy`, and `CaptureMove` children. Capture discovery respects nested
> lexical scopes and member positions; `Callable` environments are Copy while
> `MutCallable` and `OneShot` remain linear. Meiya keeps stored borrow captures
> live through the closure holder's final reachable use, rejects owner access
> during an exclusive capture, consumes OneShot closures on their first call,
> and diagnoses non-Copy `copy` captures or assignment and resolved mutable
> receiver calls through a non-`mut` environment. Semantic, hover, definition,
> completion, LSP, snapshot restore,
> and all-family source invalidation expose the same capture mode. Closure
> results are inferred from the body: TY types what it can, MIR seals the
> result from the lowered returns (in analysis MIR too), and disagreeing
> returns are an error. Inferred generic parameter/return types,
> borrowed-return closure contracts, and `Send`/`Sync` proof remain later V4
> work. Native builds now
> lower closures in ordinary tasks: the environment is a stack struct in the
> creating frame paired with a code pointer, and calls pass it first (after
> the result slot when the closure returns a shape, tuple, fixed array or
> route: sret, then the environment, then the arguments). Nested closures
> (the environment lives in the outer closure's frame), closures capturing
> closures, word parameters and results, and closures in generic tasks
> (lowered once per monomorphized instance) run natively. A `move`
> closure owns the words, lists, shapes and boxes it takes: its one call hands
> them to the body, and a closure nobody calls releases them. A closure that
> would leave its frame is refused by name; this is not yet a full backend
> claim.

### 1.9 Pipe Operator

```
pilot result = data
    |> filter(|x| => x > 0)
    |> map(|x| => x * 2)
    |> take(10)
    |> collect()
```

### 1.10 Error Handling

```
-- ? propagates errors
task parse_and_double(s: word) -> result<int, word> {
    pilot n = parse_int(s)?
    give back ok(n * 2)
}

-- check (maybe)
check find_user(id) {
    got u    -> say u.name
    nobody   -> say "not found"
}

-- check result
check result parse_int(s) {
    ok(n)    -> say "Got: {n}"
    err(msg) -> say "Error: {msg}"
}

-- or else: fallback
pilot n = parse_int(input) or else 0
```

### 1.11 Generics

```
task first<T>(list: List<T>) -> maybe<T> {
    if list.empty() { give back nobody }
    give back some(list[0])
}

-- Multi-bound
task log_sorted<T: Comparable + Displayable>(items: List<T>) { ... }

-- Generic shape
shape Pair<A, B> { first: A, second: B }
```

### 1.12 Borrowing and Ownership

Full borrow rules — see Section 4.

```
-- Immutable borrow
task print_name(lend p: Person) { say p.name }

-- Mutable borrow
task rename(lend mut p: Person, name: word) { p.name = name }

-- Ownership transfer (move)
task consume(p: Person) { ... }   -- p is moved in, caller loses it

-- Copy types (primitives): automatically copied, no move
pilot a = 42
pilot b = a    -- b is a copy, a still valid

-- Clone: explicit deep copy
pilot c = p.clone()
```

### 1.13 Modules and Imports

```
-- Import from local module
use tactics::{engage, Formation}

-- Import everything
use tactics::*

-- Import from Hangar package
use muvluv::{TSF, Eishi, Alternative}

-- Aliased import
use cosmo::OrbitalStrike as Strike

-- Conditional import (feature flag)
use[feature="orbital"] cosmo::GBomb

-- Making things public
launch task my_function() { ... }
launch shape MyType { ... }
```

### 1.14 Variants, Aliases, and Compile-Time Constants

> **🔜 V4.** `variant` declarations, exhaustive variant matching with
> destructuring, and `alias` types are not implemented in v0.13.x. The
> v0.13.x parser will reject `variant Foo { ... }` and `alias X = Y`.
> Use `shape` plus a tag field as a workaround until V4 lands.

FREAK has nominal sum types. Use `variant` when the universe can take
one of several named forms and the compiler must prove every route is
handled before anyone gets eaten by a Laser-class.

```
variant Contact {
    Soldier {
        id: uint
        position: Vector3
    }

    Laser

    Fort {
        armor: int
        hive: word
    }
}

pilot c1 = Contact::Soldier { id: 7u, position: pos }
pilot c2 = Contact::Laser

when c1 {
    Contact::Soldier { id, position } -> engage(id, position)
    Contact::Laser                    -> smoke_now()
    Contact::Fort { hive, .. }         -> request_cosmo(hive)
}
```

Rules:

- A `variant` declaration creates one nominal type and one constructor per case.
- Case names live under the variant namespace: `Contact::Laser`, not bare `Laser`, unless imported explicitly.
- Payload cases use shape-style named fields. Field order is declaration order and is stable for debug info, but not FFI-stable unless the type is annotated for layout in Section 16.
- `when` over a variant must be exhaustive unless it has `_`.
- Variants may be generic: `variant UiEvent<T> { Changed { value: T }, Closed }`.
- Direct infinite-size recursion is forbidden. Recursive variants must go through indirection such as `Shared<T>`, `Weak<T>`, `List<T>`, or a raw pointer in a `trust me` boundary.
- Codegen represents variants as a tag plus payload storage. The tag is compiler-chosen unless `@repr(...)` or `@layout(C)` is used.
- An explicit discriminant uses an integer constant expression, for example
  `A = 4 / 2, B`. After a case's top-level `=`, `/` is division; terminate the
  case with a comma, semicolon, newline, or the closing body. The legacy `/`
  separator remains available between cases without an explicit discriminant,
  such as `Up / Down`. `A = 4 / B` means division by the constant `B`, not a
  following case named `B`.

> **V4 implementation status.** HIR stores route/variant declaration form,
> ordered cases, payload presence, and payload-field names, surface types, and
> exact spans. TY and editor declaration readers consume these stored facts;
> generic substitution, alias canonicalization, and recovery behavior are
> unchanged. HIR v12 snapshots validate complete owner/case/field records before
> atomic restore. Discriminant token ranges come from stored HIR case spans;
> evaluation and constructor/pattern syntax remain
> separately syntax-facing. This ownership change does not define a new layout
> or change the nominal variant rules above.

Type aliases name an existing type. They do not create a new nominal type.
Yuuko will not let you fake a new TSF by repainting the hull.

> **V4 implementation status.** Alias target type text and its exact span are
> normalized at the expanded-AST-to-HIR boundary. HIR is the sole semantic
> source for this family, including snapshot restore; TY no longer rebuilds
> alias targets from tokens. This is an ownership-boundary milestone only:
> other signature/type families and MIR body lowering still have syntax-backed
> adapters, and the normative alias rules below are unchanged.

```
alias Matrix4 = [[num; 4]; 4]
alias Handler<T> = task(T) -> result<void, word>
launch alias WindowId = uint

pilot m: Matrix4 = [[0.0; 4]; 4]
```

Rules:

- `alias A = B` is purely compile-time substitution for type checking and diagnostics.
- Generic aliases are allowed.
- You cannot implement a doctrine for an alias as though it were a new type. Use a one-field `shape` for nominal distinction.
- V4 Semantic Core enforces that rule as an alias nominality diagnostic for doctrine impl targets; this is a narrow diagnostic contract, not a promise that aliases become nominal wrappers.
- `launch alias` exports the alias using the visibility rules in Section 17.

Module-level constants are immutable compile-time bindings declared with
`fixed pilot` at root scope.

```
fixed pilot MAX_WIDGETS: uint = 4096u
fixed pilot SORTIE_NAME: word = "Sortie"
launch fixed pilot VERSION: word = "0.14.0"
```

Rules:

- Root-scope `fixed pilot` initializers must be constant expressions: literals, arithmetic on constants, arrays/tuples/shapes/variants made from constants, and calls to `const task`s.
- Root-scope mutable `pilot` is forbidden. Global mutable state must be explicit through `Shared<Mutex<T>>`, `Atomic<T>`, OS handles, or another runtime type that owns its synchronization story.
  - V4 standard-library exception (maintainer decision, 2026-12-12): the
    files of the shipped standard library (modules resolved under the std
    root, `use std::...`) keep the V3.5 root scope in every build, so a std
    module may hold root `pilot mut` state and root statements (`std::json`
    and `std::http` keep their pools there). The exception follows the
    module a root token belongs to, not the build: a user's own files,
    including a strict entry and its user modules and packages, are still
    refused a root mutable `pilot`. A std module's root initializers and
    statements run once, in the program's module initialization before
    `main` (entry first, then modules in load order; a `script` entry is
    the exception below), and the std tasks
    that use the state still initialize it lazily on first call. A strict
    file that reads a std word global receives its own copy.
  - V4 script entries (maintainer decision, 2026-12-13): a build in
    `script` root mode (`build_v4.py --script-root`, compiler root mode
    `script`) treats its entry file as a V3-style script: root `pilot`
    bindings and root statements in that one file are the program and run
    in source order, with or without a `task main` (Freak Academy lessons
    have the shape). Imported modules, std included, finish initializing
    before the entry's first root binding or statement runs. Nothing else changes: modules the entry imports keep
    the rules above, there is no std prelude (`use std::...` as in a strict
    file), and words keep V4 semantics. Bootstrap root mode is the separate,
    wider compatibility mode for the compiler's own crates.
- Constants have static lifetime, may be placed in read-only data, and have no destructor.
- Taking a raw pointer to a constant is FFI-safe only if the constant's type is FFI-safe.
- Cycles in constant evaluation are compile errors:
  `fixed pilot A = B + 1; fixed pilot B = A + 1` does not become character development.

### 1.15 Array Initialization and Return Semantics

Array and list literals are context-sensitive but deterministic.

```
pilot a = [1, 2, 3]              -- List<int>
pilot b: [int; 3] = [1, 2, 3]    -- fixed array
pilot zeros: [int; 100] = [0; 100]
pilot grid: [[num; 4]; 4] = [[0.0; 4]; 4]

pilot names = List::filled("cadet", 100)  -- dynamic list with 100 entries
```

Rules:

- `[a, b, c]` becomes `List<T>` when no fixed array type is expected.
- `[a, b, c]` becomes `[T; N]` when the target type is a fixed array with length `N`.
- All elements must type-check to one common `T`.
- `[expr; N]` creates a fixed array `[T; N]`. `N` must be a compile-time `uint` or `int` constant and must be non-negative.
- For `Copy` types, `[expr; N]` evaluates `expr` once and copies it into each slot.
- For non-`Copy` types, `[expr; N]` requires `T: Cloneable`; the first slot receives the original value and the rest receive clones.
- To allocate a dynamic list with repeated values, use `List::filled(value, count)` or `List::with_capacity(count)` plus pushes.
- Fixed arrays are value types. Moving an array moves every element. Borrowing an array borrows every element unless indexing narrows the borrow.

**Shipping V3 dynamic lists:** literals infer `List<T>` for `int`, `num`,
`bool`, `word`, and concrete owned shapes. Mixed numeric elements widen to
`num`; incompatible elements are diagnosed. V3 implements checked indexing,
indexed assignment through a mutable `pilot` root, `.length()`, `.capacity()`,
`.reserve(n)`, `.clear()`, `.push(value)`, `.pop()`,
`List::filled(value, count)`, `List::new()`, `List::with_capacity(n)`,
`for each item in values`, element-wise `==` / `!=` (same length and
pairwise-equal `int`/`num`/`bool`/`word` elements; lists of shapes are
rejected because V3.5 shapes have no `==`), `.contains(value)`,
`.join(sep)` (elements print as `.to_word()` does), and
`word.split(sep) -> List<word>` (`"a,,b".split(",")` is `["a", "", "b"]`;
an empty separator returns the whole word as one element) on LLVM and C.
`contains` and `join` are not available on lists of shapes. A context-typed empty literal
(`pilot mut xs: List<num> = []`) and the `List::new()` /
`List::with_capacity(n)` constructors take their element type from a
`List<T>` pilot annotation; an unannotated empty literal defaults to
`List<word>`, while an unannotated `List::new()` / `List::with_capacity(n)`
is rejected as uninferred. Mutating methods (`.push()`, `.pop()`,
`.clear()`, `.reserve()`) require the same mutable `pilot` root as indexed
assignment. Popped words and shapes transfer ownership to the caller and
cleared elements release owned storage, so native word/shape counters
return to zero on ordinary exits.
The fill value and count each evaluate once, in that order. Iteration evaluates
and retains its collection once, reads each element in order, and releases
owned iteration values on ordinary and early exits. Indexed owned reads remain
valid after their source slot is replaced. Phase-1 `--strict-borrow` still
enforces owned moves; runtime reference bookkeeping does not add source-level
shared ownership or lifetime syntax.

**V4 dynamic lists:** the same constructors and methods, with V4's ownership.
`List::filled(value, n)` moves `value` into the first slot and clones it into
the others, so its type must be `Copy` or cloneable; with `n` 0 it is dropped.
A negative count or capacity panics. `List<T>::new()` names the element type in
place; `List::new()` and `List::with_capacity(n)` take it from the destination
and are refused without one. `with_capacity(n)` holds exactly `n` slots (V3.5
starts at 8). `.clear()` drops the elements and keeps the storage. `.contains`
and `.join` lend their arguments (`examples/v35_methods_native.fk`).

V3 uses contiguous 64-bit numeric/bool slots and retains bounds checks in
optimized builds. Owned words and nested concrete shapes are cleaned on
replacement, pop, clear, and scope exit. Its current conservative boundaries are explicit:
unannotated empty literals remain `List<word>`; typed container covariance, nested lists,
List-valued shape fields, and indexed writes through temporary call results
are rejected. Fixed arrays/repeat literals and general collection generics
remain their separately tracked V4 contracts. See
`tests/v3_array_rescue.py`, `tests/v3_array_torture.py`, `tests/v3_list_methods.py`, and the million-element
`examples/array_math.fk` workload for executable V3 evidence.

Block-bodied tasks do not have implicit tail returns. `give back` is
required for every value-returning control path. FREAK chose drama on
purpose, but not ambiguity.

```
task area(r: num) -> num {
    num::PI * r * r        -- COMPILE ERROR: expression is discarded
}

task area(r: num) -> num {
    give back num::PI * r * r
}

task area_short(r: num) => num::PI * r * r
```

Rules:

- `give back expr` is mandatory inside `{ ... }` or `done` task bodies that return a non-`void` type.
- Arrow shorthand `task f(...) => expr` is the only implicit expression-return function form.
- Block lambdas follow the same rule as tasks. Arrow lambdas return their expression.
- A bare expression at the end of a block is evaluated for side effects and discarded unless the grammar explicitly defines that construct as an expression, such as `when` used in expression position.
- `panic(...)`, `process::exit(...)`, and provably infinite loops have type `never` and satisfy any required return type because they do not return.

### 1.16 Bitwise Operators and Integer Literals

```
pilot flags = 0b1010_0001          -- binary literal, _ separates digits
pilot mask  = 0xFF                 -- hex literal
pilot low   = flags & mask         -- AND
pilot any   = flags | 0x100        -- OR
pilot flip  = flags ^ mask         -- XOR
pilot inv   = ~flags               -- NOT (bitwise complement)
pilot up    = 1 << 12              -- shift left
pilot down  = flags >> 4           -- arithmetic shift right
crc ^= byte                        -- also &=, |=, <<=, >>=
pilot code  = "A".code()           -- 65; chr(65) gives back "A"
pilot first = text.byte_at(0)      -- 0-255, or -1 past the end
```

- Bitwise operators take `int` on both sides and give back `int` (two's
  complement over 64 bits).
- Precedence follows Rust, so `x & 1 == 0` means `(x & 1) == 0`. From
  tightest to loosest: unary (`-`, `~`, `not`), `* / %`, `+ -`, `<< >>`,
  `&`, `^`, `|`, comparisons, `and`, `or`.
- In V3.5 the pipe `|>` binds to the operand right before it, like a
  method call, so `1 | 2 |> f()` is `1 | f(2)`. Write `(a | b) |> f()` to
  pipe the whole result. (V4 makes `|>` the loosest operator.)
- Shift counts use their low six bits (`1 << 65` is `2`). `>>` keeps the
  sign. Nothing about a shift is undefined.
- Logic stays spelled with words. `&&`, `||` and prefix `!` are not FREAK
  and get a "spelled `and` / `or` / `not`" diagnostic. An infix `|` is
  bitwise OR; closures `|x| => ...` and the pipe `|>` are separate tokens.
- `0x` / `0b` literals hold up to 64 bits and are `int`'s two's-complement
  bit pattern, so constants copy straight from a spec:
  `0xFFFF_FFFF_FFFF_FFFF == -1` and `0x8000_0000_0000_0000` is the smallest
  `int`. More than 64 significant bits is an error. Decimal literals keep the
  signed range (largest `9223372036854775807`). (V3.5 and V4 since 0.16.1.)
- Bit-level `int` methods, for hashes and ciphers that need modular 64-bit
  words:

  ```
  pilot sum  = a.wrapping_add(b)     -- also wrapping_sub, wrapping_mul
  pilot low  = x.shr_logical(7)      -- right shift that fills with zeros
  pilot spun = x.rotate_left(13)     -- also rotate_right
  ```

  `wrapping_*` work modulo 2^64 in two's complement and never trap, unlike
  `+`, `-` and `*`. Shift and rotate counts use their low six bits, like
  `<<` and `>>`, so `x.rotate_left(64) == x`. The receiver is evaluated
  before the argument. Status: V3.5 since 0.16.1 (both backends,
  `tests/v3_v35_language.py`) and V4 (`examples/v35_methods_native.fk`).
- Status: V3.5 since 0.16.1. V4 lowers the same surface natively
  (`src/compiler/v4/examples/bitwise_native.fk`); the one difference is
  the pipe's precedence above.
- `word.code()`, `word.byte_at(i)` and `chr(code)` (a code point that is
  not a Unicode scalar gives back U+FFFD) are V3.5 since 0.16.1 and V4
  (`src/compiler/v4/examples/v35_additions_native.fk`).

---

## SECTION 2: ADVANCED TYPE SYSTEM

> **🔜 V4 — entire section.** `power<N>`, `prob[lo..hi]`, `causality<T>`,
> and `mood` are not implemented in v0.13.x. The lexer and parser will
> reject these forms outright. Section 2 documents the V4 destination;
> until then, model the same constraints with regular types and runtime
> checks if you need similar behavior.
>
> The v0.13.x conformance audit (`freak audit-conformance`) skips this
> section. Once V4 lands, individual sub-sections will move from
> 🔜 to ⚠️/✅ in §0.2 and grow checks here.

### 2.1 power<N> — Compile-Time Capability Type

power<N> is a compile-time numeric annotation that tracks whether a value
has sufficient capability to perform an operation. N is any numeric literal
or the special value `over9000`.

```
-- Declare a value with power level
pilot takeru: power<9001> = Eishi::new("Takeru")
pilot generic_pilot: power<3000> = Eishi::new("Generic")

-- Tasks can require minimum power
task engage_fort(pilot: power<7000>) -> result<void, word> {
    -- only callable with power >= 7000
    ...
}

-- Compiler enforces at call site:
engage_fort(takeru)          -- OK: 9001 >= 7000
engage_fort(generic_pilot)   -- COMPILE ERROR: power 3000 < required 7000
-- Error (Sagiri voice): "3000. The requirement is 7000. Do the math."

-- Power arithmetic: adding powers produces their sum type
task combine<A: num, B: num>(a: power<A>, b: power<B>) -> power<A + B>

-- power<over9000>: uncapped, satisfies any power requirement
pilot protagonist: power<over9000> = Eishi::new("Takeru")
engage_fort(protagonist)     -- always OK

-- @protagonist annotation auto-grants power<over9000>
@protagonist
pilot takeru = Eishi::new("Takeru")   -- inferred power<over9000>

-- Runtime check (for dynamically determined power)
if pilot.power >= required_power {
    engage(pilot)
}
```

Power levels are erased at runtime — zero overhead. All checks happen at
compile time via the type system. They are purely a correctness annotation.

### 2.2 prob[lo..hi] — Probability Distribution Type

prob[lo..hi] is a value that carries a probability range rather than a
concrete value. Useful for expressing uncertainty, dice rolls, skill checks,
and BETA encounter probability calculations.

```
-- Declare a probability value
pilot hit_chance: prob[0.0..1.0] = 0.75

-- Probability range can be narrower
pilot accuracy: prob[0.5..0.95] = 0.82

-- Operations on prob values return prob values with adjusted ranges
pilot adjusted = accuracy * 1.1        -- range scales: prob[0.55..1.0]
pilot combined = hit_chance * accuracy -- prob[0.0..0.95]

-- Resolve a probability: sample it
pilot did_hit: bool = hit_chance.resolve()

-- Resolve with seed (deterministic — useful for tests)
pilot did_hit = hit_chance.resolve_seeded(seed: 42)

-- expected(): get the midpoint of the range
pilot expected_hit = hit_chance.expected()   -- 0.75

-- Probability gates: only execute if probability check passes
prob[0.3] chance {
    trigger_ambush()
}
-- compiles to: if (freak_prob_roll(0.3)) { trigger_ambush(); }

-- Probability match: exhaustive probability branching
prob_when hit_chance {
    >= 0.9 -> critical_hit()
    >= 0.5 -> normal_hit()
    _      -> miss()
}

-- @fixed_fate annotation: removes probability, makes outcome certain
@fixed_fate
pilot hit: prob[1.0..1.0] = 1.0    -- always hits. fate has decided.
```

### 2.3 causality<T> — Cross-Timeline Broadcast Type

causality<T> is a value that exists across multiple registered timelines
simultaneously. Writing to it broadcasts the write to all timelines.
Reading from it returns the value in the current timeline.

```
-- Declare a causality value
pilot shared_memory: causality<word> = causality::new("initial")

-- Register timelines
pilot timeline_a = causality::register("timeline-A")
pilot timeline_b = causality::register("timeline-B")

-- Write: broadcasts to ALL registered timelines
shared_memory.write("updated value")
-- Compiler emits: "causality write on line N. All timelines notified."

-- Read: returns value in current timeline
pilot current = shared_memory.read()

-- Timeline-specific read
pilot from_a = shared_memory.read_from(timeline_a)

-- Causality conductor: manage multiple causality values together
pilot conductor = causality::Conductor::new()
conductor.add(shared_memory)
conductor.add(timeline_flag)

-- Broadcast to all at once
conductor.broadcast()

-- Observe changes across timelines
conductor.on_diverge(|timeline, value| {
    say "Timeline {timeline} diverged: {value}"
})

-- declare was: assert what a value was in a previous timeline
-- Compiler verifies consistency across timeline branches
declare shared_memory was "initial" in timeline "timeline-A"

-- The @fixed_fate annotation prevents causality divergence
-- A @fixed_fate causality<T> has the same value in all timelines
```

### 2.4 Mood Type — Emotional State System

mood is a built-in enum type. Values can be combined with + to produce
compound moods. The full compound table:

```
-- Mood literals (all .variant syntax)
pilot state: mood = .chill

-- Simple moods
.chill          -- relaxed, low urgency
.hype           -- high energy, motivated
.chaotic        -- unpredictable
.focused        -- locked in
.tired          -- low energy
.done           -- finished. no more.
.amae           -- comfortable dependency on others
.mono_no_aware  -- bittersweet awareness of impermanence
.ganbatte       -- trying one's hardest
.shoganai       -- acceptance of the unchangeable
.ikigai         -- reason for being
.muv_luv        -- terminal. you know what it means.

-- Compound mood arithmetic (all produce new mood values)
.chill + .hype           = .focused
.hype + .tired           = .wired
.chaotic + .focused      = .genius
.tired + .tired          = .done
.amae + .focused         = .trust
.mono_no_aware + .shoganai = .muv_luv
.ganbatte + .tired       = .hero
.ikigai + .ganbatte      = .protagonist
.done + anything         = .done      -- terminal, absorbs all

-- Mood affects compiler warnings and runtime behavior
-- @protagonist annotation auto-sets mood to .protagonist
-- Code with mood .muv_luv emits a quiet compiler note:
--   "note: this code carries the weight of all timelines."

-- Mood-based branching
when pilot.mood {
    .focused    -> assign_critical_mission(pilot)
    .done       -> send_to_rest(pilot)
    .muv_luv    -> knowing this will hurt, final_mission(pilot)
    _           -> standard_assignment(pilot)
}

-- mood inference: compiler tracks mood through control flow
-- If all paths through a task lead to .done, return type
-- can be annotated mood<.done> to make this explicit
task final_goodbye(pilot: Eishi) -> void mood<.muv_luv> { ... }
```

---

## SECTION 3: CONCURRENCY — FULL MODEL

> **🔜 V4 — entire section except the §3.0 `oni` floor.** None of the
> squadron primitives (`xm3`, `sortie`, `formation`, `BriefingRoom`,
> `wingman`) parse or run in V3.5. The `oni` hook in §3.0 is implemented
> in V3.5 and in Maverick (V4). The lexer rejects `\|\|` as a branch separator (it's lexed
> as logical OR), and none of the squadron keywords are recognized.
>
> **v0.13.x escape hatch:** the only currently-available concurrency
> primitive is the planned `std::thread::spawn` in §7.13. Treat the
> structured-concurrency model below as the V4 destination — once it
> ships, prefer it over raw `std::thread`.

### 3.0 V3.5 floor: the `oni` hook (after 0.15.2)

> ⚠️ **V3.5 floor, not the squadron model.** An *oni* is a FREAK task on its
> own small stack. Many oni share one OS thread. An oni parks so another can
> run when it waits in `tcp::socket_accept`, `tcp::socket_connect`,
> `tcp::socket_receive`, `tcp::socket_send`/`socket_send_all` or
> `time::sleep` (stackful green threads, Go/Loom style, no `async`/`await`
> colouring), or in `http_server::next_request`, where any number of
> requests may then be out at once, each answered from its own oni.
> Everything else still blocks the thread: the `http` client, `fs::*` and
> `process::*`.
>
> - `oni::summon("task", arg) -> int` is the only language addition. The
>   name must be a string literal naming a top-level task `(int) -> void` or
>   `(int) -> int`; anything else is a check error.
> - Inside an oni, `time::sleep` and `tcp::socket_connect/accept/receive/send/send_all`
>   park instead of blocking. Socket timeouts become park deadlines, and
>   closing a socket wakes oni parked on it. Outside an oni nothing changes.
>   One exception: `tcp::socket_connect` resolves a hostname before it
>   connects, and that lookup still blocks the thread. Only the connect
>   itself parks; pass an IP address to avoid the lookup.
> - `std` owns only stacks, switching and readiness (`oni::resume`,
>   `oni::next_ready`, `oni::poll`, `oni::suspend`/`suspend_for`/`wake`,
>   `oni::cancel`/`cancelled`, `oni::curfew`, `oni::stack_kib`, `oni::state`,
>   `oni::returned`, `oni::release`, `oni::live`/`waiting`/`ready_count`).
>   The scheduling loop, joins, channels, select and semaphores belong to
>   the **hyakki** Hangar package.
> - Stacks are fixed size with a guard page; an oni that runs off its stack
>   is reported as `stack overflow in an oni` before the crash (POSIX).
>   Finished oni stacks are cached and reused.
> - Platforms: x86-64 and AArch64 on Linux (epoll) and macOS (poll); Windows
>   x64 (Fibers + WSAPoll). Guide: [docs/oni.md](docs/oni.md).
>
> Maverick (V4) has every call above natively, over the same scheduler and
> with the same output (`tests/v4_oni.py`).
>
> V4 direction: `sortie`, `Comms<T>` and `xm3` lower onto the same runtime
> once escaping closures exist, at which point `summon` takes a closure and
> the string-literal form is retired.

### 3.1 XM3 {} — Parallel Racing Concurrency

xm3 {} runs multiple branches in parallel and commits the FIRST branch
that completes successfully. All other branches are aborted.
Named after the XM3 OS which processes pilot reflexes in parallel
and commits the first valid response.

```
-- Basic xm3: race two approaches
pilot result = xm3 {
    try_approach_alpha(target)
    ||
    try_approach_beta(target)
}

-- Three-way race
pilot best_route = xm3 {
    calculate_route_a(origin, dest)
    ||
    calculate_route_b(origin, dest)
    ||
    calculate_route_c(origin, dest)
}

-- With timeout: if no branch completes in time, err
pilot result = xm3[timeout: 500.milliseconds] {
    slow_scan()
    ||
    fast_scan()
}

-- xm3 with fallback: if ALL branches fail
pilot result = xm3 {
    primary_approach()
    ||
    secondary_approach()
} fallback {
    emergency_protocol()
}

-- Branches have access to their own scoped state
-- Shared state access requires BriefingRoom (mutex)
-- xm3 branches cannot mutate outer variables directly
-- Return type of xm3 = result<T, List<E>> where T is branch return type
```

### 3.2 Squadron Model — Structured Concurrency

```
-- sortie: spawn a concurrent thread
pilot mission = sortie[callsign: "Hawk-1"] {
    scan_sector("North")
}

-- debrief: wait for sortie result
pilot data = debrief mission

-- formation: run all, wait for ALL
formation {
    hawk_1: scan_sector("Alpha")
    hawk_2: scan_sector("Beta")
    hawk_3: scan_sector("Gamma")
} debrief as reports { ... }

-- formation first: run all, take FASTEST success
formation first {
    route_a: try_approach("vector-alpha")
    route_b: try_approach("vector-beta")
} debrief as winner { ... }

-- Comms: typed message channels
pilot (tx, rx) = Comms::open<BetaSighting>()
pilot (tx, rx) = Comms::buffered<Alert>(capacity: 32)
pilot (broadcast, r1, r2) = Comms::broadcast<Order>(receivers: 2)

-- BriefingRoom: mutex-guarded shared state
pilot map = BriefingRoom::new(ThreatMap::empty())
enter briefing map as m { m.mark(contact) }   -- exclusive write
observe briefing map as m { say m.count }     -- shared read

-- Wingman: actor model
wingman ThreatTracker {
    pilot threats: List<BetaSighting> = []
    on spotted(s: BetaSighting) { threats.push(s) }
    on report() -> List<BetaSighting> { give back threats.clone() }
}
pilot tracker = ThreatTracker::deploy()
tracker.spotted(contact)
pilot all = tracker.report()
```

---

## SECTION 4: BORROW CHECKER — FULL RULES

**Status: ⚠️ Partial.** Phase-1 ships behind `--strict-borrow`;
the rest is V4.

> **What ships in v0.13.x (Phase-1):**
> - `pilot x = ...` is mutable, with `pilot mut` accepted as a silent synonym.
>   `fixed pilot` and contextual `grounded pilot` are immutable in every mode.
>   Strict borrow checking retains its move/loan checks without requiring `mut`
>   for ordinary reassignment.
> - Single-owner moves for `word`, `List<...>`, `Map<...>`, and user
>   shapes. Use after move produces *"Shirogane. You gave this away."*
> - Primitives are Copy: `int`, `num`, `bool`, `tiny`, `char`, `float`,
>   `float32`, `big`. Assignment copies; both bindings remain valid.
> - Default mode (no flag) is leak-everything — Phase-1 BC only runs
>   under `--strict-borrow`. This will tighten over time.
>
> **⚠️ V4 partial — Meiya is waking up:** V4 carries `lend p: T` /
> `lend mut p: T` parameter contracts through TY/MIR, blocks immutable-lend
> writes, blocks moves out of borrowed parameters, keeps borrowed params out of
> callee drop tracking, and lowers explicit `lend value` / `lend mut value`
> expressions into Meiya loan paths visible to call checking and snapshots.
> Explicit lends bound to locals now remain live through later reachable uses
> when checking rewrites or owned-value moves, including moves passed as call
> arguments; explicit `lend mut` paths retain exclusive identity and reject
> overlapping live explicit loans, including aliased arguments in one call,
> and reject owner observations while an exclusive loan remains live,
> including Copy-valued call arguments and successor-block reads, while
> sequential call-only lends expire at their call boundary. Loan holders now
> project typed shape fields and indexed elements; Meiya allows writes through
> `lend mut` holders, rejects writes through immutable `lend` holders, rejects
> moving non-Copy projected values through either holder mode, and keeps later
> projected mutable writes live against earlier owner observations.
> Partial moves now use MIR CFG paths: a moved field is considered repaired
> before a whole-owner use only when every route to that use writes the moved
> field or a covering parent path first; one unrepaired branch stays blocked.
> Linear bodies also carry first static drop flags: a full-local move removes
> that local from final drop tracking until an exact local reassignment
> reinitializes it, with same-statement RHS move-before-LHS write ordering.
> Multi-block bodies suppress a final drop only when every real CFG exit has
> moved the local without reinitializing it; loop backedges and unreachable
> checker tails are no-exit edges. Mixed exits now emit `DropIf` paths, marking
> the runtime drop-flag site for locals moved on only some branches, and loop
> re-entry preserves incoming drop state instead of replaying header
> declarations.
> Borrowed return types now flow through TY/MIR. Ordinary tasks may bind
> `lend 'a p: T` / `lend mut 'a p: T` and return `lend 'a U` /
> `lend mut 'a U`; `'_` requests elision. On an ordinary-task signature,
> `'long: 'short` adds an explicit declared outlives edge. Every declared lifetime
> outlives itself, direct edges close transitively, and a declared cycle makes
> its members mutually reachable. TY computes that closure with an iterative,
> cycle-safe worklist and constant call-stack space. The queue/visited arrays
> are high-water scratch: each traversal resets its active prefix and reuses
> capacity without growing for repeated same-sized work. TY builds deterministic,
> controlled source sets from
> every mode-compatible borrowed parameter whose named lifetime equals or
> outlives the return lifetime. Shared `lend` returns accept both `lend` and
> `lend mut` sources; `lend mut` returns accept only `lend mut` sources.
> Elided returns likewise collect their mode-compatible signature sources.
> Top-level pointee types do not filter candidates because a valid origin may
> be a field projection. TY materializes each returned-loan source set lazily in
> a bounded flat ring keyed by immutable `(ty_id, sig_id)`; count and indexed
> lookups share an encoded ordered payload, a present empty row is distinct from
> a miss, and eviction rebuilds deterministically. TY snapshot restore
> invalidates matching file/signature rows before reuse. Meiya verifies returned origins against that contract
> and follows them through projections, scalar local holders, nested statically
> resolved ordinary calls, reordered named arguments, projected reborrows through
> scalar lend holders, and CFG joins including loop headers and backedges.
> MIR erases the callee binder spelling at the caller while retaining a
> deterministic signature-source-to-call-argument candidate mapping on the call
> rvalue. That mapping is not an ownership fact. Meiya resolves the candidates
> to concrete caller-local owner paths and alone emits the queryable
> `ReturnLoan` / `ReturnLoanMut` facts.
> Those facts survive borrowck/editor snapshot restore. Stored named or elided
> ordinary-call results and copied scalar holder aliases retain every candidate
> owner through the holder's final reachable use. Source edits update all 18
> invalidation report fields: 15 concrete query families plus three aggregate
> totals (`all`/`query`, `core`, and `editor`). Subsequent requests prove every
> concrete family recomputes through completion and refresh the totals,
> including after an edit shrinks an elided result from multiple owners to one
> and shrinks a loop-carried owner set from two paths to one.
> Document-symbol and completion invalidation are proven independently rather
> than inferred from hover coverage.
> Rebinding kills only that holder's provenance, restoring
> from a descendant alias creates a new tracked state, and exact self-assignment
> preserves the existing edge. Provenance expansion is memoized by MIR/body/use
> location/rvalue within a borrowck generation. Recursive lookups form an
> implicit dependency graph. Meiya discovers that graph through an iterative
> memo worklist, records reverse dependency edges in per-memo adjacency lists,
> and schedules only dependants of changed memos in deterministic waves, so long
> acyclic holder chains do not recurse on the native call stack or trigger an
> all-memo replay. A source phase
> propagates owner paths, every unresolved empty memo (including a source-less
> strongly connected component) becomes opaque, and an opacity phase propagates
> that conservative state. Each phase is bounded by `memo_count + 1` waves;
> revision-based convergence, solve-count, round, and limit telemetry are
> queryable. Identity cycles are stable, projected path-growing cycles remain
> opaque, and a failed bound fails closed for the generation. Active scratch counts reset for
> each generation and are bounded by that generation's visited provenance graph;
> state, source-row, and memo arrays reuse high-water capacity across
> recomputation instead of accumulating history. Integer-word interning backs
> that scratch, and the canonical-path cache reuses exact input mappings plus
> whitespace-free owner paths across repeated generations. Integer, canonical
> value, and exact-input caches are bounded rings: evicted values rebuild to the
> same result and hot values reuse their row. The bootstrap C runtime grows its
> array-handle table dynamically rather than imposing a hidden fixed ceiling;
> displaced words remain in append-only arenas until general reclamation lands;
> source-less and path-growing provenance cycles stay conservatively opaque.
> A generation also fails closed at 4,096 memo entries, 16,384 dependency edges,
> 65,536 work items, 1,024 concrete source facts, or a 1,024-byte canonical owner
> path. Per-borrow round/limit/solve/convergence/resource/work telemetry survives
> snapshot v2 restore; legacy v1 snapshots import with default telemetry, while
> truncated v2 records are rejected. Executable smokes force both the
> convergence and resource branches. A solved-memo frontier keeps later
> independent returned-loan roots from replaying prior fixed-point work; a
> 256-root smoke pins that path to 512 processed items. CFG and holder-alias reachability use
> explicit cycle-safe worklists, with a 64-diamond fixture guarding against
> recursive stack growth. Meiya rejects
> callee-owned escapes,
> immutable-to-mutable upgrades, origins without the required outlives
> relation, malformed lend targets, and `'static` borrowed contracts. Outer
> ordinary-task lend parameters and borrowed returns remain legal contract
> positions. Ordinary-task fixed-layout aggregate parameters and returns now
> preserve leaf provenance across that boundary. Non-ordinary aggregate task
> parameters and returns do not: TY rejects named or elided lends nested across
> that boundary, as well as lend-bearing alias targets, doctrine contracts, and
> callbacks, before normalization can erase provenance.
>
> Task-local tuples, fixed arrays, shapes, and route payloads may store lends.
> Tuple slots and array indices are structural keys. Shape and route children
> are normalized into declaration order and keyed by declared field, so source
> constructor order cannot exchange their origins. Meiya carries that key
> through local holder aliases and asks provenance for the selected `.N`, `.field`, or
> constant `[index]`. This gives field-sensitive final-use liveness; whole-value
> and non-constant index uses conservatively include every possible child.
> Dynamic-index assignments overlap every fixed slot and cannot launder one
> child's loan. `LoanMut` remains exclusive for the projected child, and a
> repeat-filled fixed array cannot duplicate one mutable lend across several
> slots.
> Projection assignments are first-class holder definitions: rebinding one
> field releases only its previous loan, protects the newly stored owner, and
> preserves sibling loans. Moving an aggregate into a projected destination
> retains each child's relative projection provenance under the new root.
>
> List and map storage plus the `some(...)`, `ok(...)`, and `err(...)` wrapper
> constructors remain rejected. Generic-call, owner-generic, and
> `Shared<T>::new` substitution checks recursively expand nominal shapes and
> routes such as `Direct<'a>`, rejecting a hidden lend before `T` can erase it.
> Direct nominal impl calls and overloaded operator dispatch on lend-bearing
> owners fail closed. Classifier depth exhaustion emits a distinct diagnostic,
> and conservative ownership queries continue to treat the type as possibly
> lend-bearing. Method, dynamic, callback, extern, and FFI returned-loan
> forwarding paths are explicitly rejected rather than silently accepted.
> V4 closure expressions now carry capture ownership, but closure types cannot
> yet declare borrowed-return
> contracts, so returned-loan forwarding through closures remains unsupported.
> Body-derived provenance/source discovery is implemented in this slice: Meiya
> walks reaching definitions so returned loans resolve through local holder
> aliases, aggregate builds and moves into projected destinations, statically
> resolved call results stored in locals or used directly in constructors,
> acyclic CFG joins, and
> bounded loop-header/backedge fixed points, with projection-assignment
> rebinding and conservative dynamic-index overlap preserved. Unbound paths
> fail closed with the origin diagnostic instead of guessing. Lifetime
> eligibility still comes from declared ordinary-task signature contracts;
> signature-derived solving beyond those relations and general lexical region
> inference are not part of this slice. Lifetime
> tokens, signature relations, and editor semantic/hover/definition facts on
> outlives-bound references exist. Definitions target the declared binder even
> when it appears later in the generic list or is referenced repeatedly, and
> restored snapshots preserve those distinct definition spans. Declaration-order
> aggregate children require `freak-mir-snapshot-v7`; v4/v5/v6 are rejected. Component
> restore, 00-Unit restore, and standalone `workspace/mirSnapshotRestore` each
> start a fresh provenance scratch generation, and the query smoke
> proves `A -> B -> restore A` with MIR, borrowck, and editor IDs re-resolved.
> Fixed-layout local facts otherwise use the existing MIR/borrowck snapshots and
> 00-Unit restore/diff/health envelopes and all 18 invalidation report fields;
> no aggregate-only LSP or snapshot protocol is introduced. Contract-boundary
> diagnostics retain source-backed spans, with normalized source paths and exact
> `start:end` byte ranges pinned for signature and unsupported-forwarding
> failures. The first
> `Shared<T>` / `Weak<T>` method surface now lowers through TY/MIR/Meiya with
> direct weak-borrow and escaping-guard diagnostics. `trust me ... on my honor
> as .level` now validates `.cadet` / `.pilot` / `.ace` / `.commander` /
> `.humanity`; raw-pointer reads, including `.read()`, require `.cadet` or
> higher and raw-pointer writes, including `.write(value)`, require `.pilot`
> or higher; pointer arithmetic via `.offset(n)` and raw pointer retyping via
> `.cast<U>()` require `.ace` or higher. Full region inference, non-ordinary aggregate task boundaries,
> `Send`/`Sync`,
> `direct_order [arch] { asm }`, the full higher-rank operation matrix, and
> fixed-aggregate backend lowering remain V4 work. This is a partial
> signature-contract source-set and local fixed-layout non-lexical liveness
> slice, not full region inference, full reference lifetime proof, a runtime
> aggregate-loan ABI, or production-backend completion.

The borrow checker enforces memory safety without a garbage collector.
It runs as a separate pass after type checking, before code generation.

> **Formal model.** [`formal/rocq`](formal/rocq/README.md) proves rules 4.1
> and 4.2 sound in the Rocq prover for Kernel FREAK (Copy and Move types,
> `pilot` / `fixed pilot`, `if`, `while`, and tasks with `lend` /
> `lend mut` arguments). Theorem `kernel_sound`: a program that passes the
> rules never reads a moved value, writes a fixed binding or a `lend`,
> moves out of a lend, or aliases a `lend mut`. Lend locals, returned
> loans and lifetimes (§4.3) are not modelled yet.

### 4.1 Ownership Rules

1. Every value has exactly ONE owner at any time.
2. When the owner goes out of scope, the value is dropped (freed).
3. Ownership can be transferred (moved) to a new owner.
4. After a move, the original binding is invalid.

```
pilot a = Eishi::new("Takeru")   -- a owns the Eishi
pilot b = a                       -- ownership MOVES to b
say a.name                        -- COMPILE ERROR: a is moved
-- Error (Meiya voice): "Shirogane. You gave this away. It no longer belongs to you."

-- Primitives are copied, not moved (they implement Copy)
pilot x = 42
pilot y = x    -- y is a copy, x still valid
```

### 4.2 Borrow Rules

```
-- Immutable borrow: lend
task print_name(lend p: Eishi) { say p.name }
print_name(takeru)   -- takeru is borrowed immutably
say takeru.name      -- still valid after borrow ends

-- RULE: Can have ANY NUMBER of simultaneous immutable borrows
pilot ref1 = lend takeru
pilot ref2 = lend takeru   -- fine, two immutable borrows
say ref1.name
say ref2.name

-- Mutable borrow: lend mut
task rename(lend mut p: Eishi, name: word) { p.callsign = name }

-- RULE: Can have ONLY ONE mutable borrow at a time
pilot ref_mut = lend mut takeru
-- pilot ref2 = lend takeru  -- COMPILE ERROR: cannot borrow while mutably borrowed
-- Error (Meiya voice): "You cannot observe something that is being changed.
--                       Even in combat, you must choose: act or witness."

-- RULE: Cannot move while borrowed
task consume(p: Eishi) { ... }
pilot r = lend takeru
consume(takeru)   -- COMPILE ERROR: takeru is borrowed by r
```

### 4.3 Lifetimes

Lifetimes are inferred in most cases. Explicit lifetime annotation uses
the `'name` syntax and is only needed when the compiler cannot infer them.

```
-- Most lifetimes are inferred automatically
task first_word(lend s: word) -> lend word {
    give back s.split(" ")[0]
}
-- Compiler infers: returned reference lives as long as input

-- Explicit lifetime when ambiguous
task longer<'a>(lend 'a x: word, lend 'a y: word) -> lend 'a word {
    if x.length >= y.length { give back lend x }
    give back lend y
}

-- A veteran region can cover the shorter sortie.
task shorten<'short, 'long: 'short>(lend 'long veteran: word) -> lend 'short word {
    give back lend veteran
}

-- Lifetime in shapes
shape Important<'a> {
    content: lend 'a word
}
```

> **⚠️ V4 partial:** the current 00-Unit slice supports `longer<'a>` source
> sets and direct/transitive ordinary-task outlives contracts such as
> `shorten<'short, 'long: 'short>`. Named and elided returned-loan candidates
> are deterministic and mode-compatible: shared returns may draw from `lend`
> or `lend mut`, while mutable returns may draw only from `lend mut`.
> Lifetime eligibility remains signature-derived from declared ordinary-task contracts.
> Meiya then performs body-derived provenance/source discovery through reaching
> definitions; signature-derived solving beyond declared relations and general
> lexical region inference remain outside this slice.
>
> Scalar holders plus task-local tuples, fixed arrays, shapes such as
> `Important<'a>`, and route payloads preserve declaration-keyed child
> provenance. Projection assignment redefines only the selected holder, and an
> aggregate move into a projected destination preserves relative child paths.
> Field-sensitive final-use liveness and mutable exclusivity apply through local
> projections, holder aliases, acyclic joins, and bounded loop-header/backedge
> fixed points. Generic and owner-generic calls plus `Shared<T>::new` recursively
> inspect nominal shape/route storage before substitution. Ordinary-task
> fixed-layout aggregate parameters and returns now preserve leaf provenance;
> non-ordinary aggregate task parameters and returns, alias types, doctrines,
> callbacks, dynamic/wrapper containers, and non-ordinary forwarding remain
> outside this slice. `'_` remains elided and cannot be declared or used
> as a bound. `'static` borrowed contracts remain V4 work. This local ownership
> support does not promise runtime layout, a runtime aggregate-loan ABI, or
> backend lowering.

### 4.4 Shared Ownership and Aliasing

`std::mem::Shared<T>` gives multiple owners one heap allocation.
It does not delete the borrow checker; it gives it a shared bunker and
posts guards at the door.

```
use std::mem::{Shared, Weak}

pilot root: Shared<dyn Widget> = Shared::new(WindowRoot::new())
pilot button: Shared<dyn Widget> = Shared::new(Button::new("Launch"))

root.borrow_mut()?.add_child(button.clone())

pilot weak_parent: Weak<dyn Widget> = root.downgrade()
button.borrow_mut()?.set_parent(weak_parent)
```

Rules:

- Cloning `Shared<T>` clones ownership of the allocation, not `T`.
- Dropping the final `Shared<T>` drops `T` and then frees the allocation.
- `Weak<T>` observes an allocation without keeping it alive. `weak.upgrade()` returns `maybe<Shared<T>>`.
- A `lend T` obtained from `Shared<T>` may not outlive the `Shared<T>` value or guard that produced it.
- `Shared<T>` permits any number of immutable borrows through `.borrow()`.
- Mutable access requires proof of exclusivity or a runtime guard:
  `.get_mut()` takes `lend mut` of the handle and succeeds only when the strong count is one
  and no `Weak<T>` observes the allocation (an upgrade during the loan would make a second owner);
  `.borrow_mut()` takes a shared loan of the handle, returns `result<SharedMut<T>, BorrowError>`
  and fails if active borrows conflict.
- The allocation carries its borrow state at runtime: any number of `.borrow()` views or one
  `SharedMut<T>` guard. A view or guard holds a strong reference until it drops, and its drop ends
  the read or the write. `.borrow()` while a guard is live is a runtime panic
  (`Shared value is already mutably borrowed`), because `.borrow()` has no error arm.
- A live `SharedMut<T>` guard may not escape its scope. Returning an error arm from
  `result<SharedMut<T>, BorrowError>` is legal because no guard value escapes.
- Shared mutable state across sorties must use `Shared<Mutex<T>>`, `Shared<RwLock<T>>`, atomics, channels, or another synchronization type. `Shared<T>` alone is shared ownership, not shared permission to mutate.
- `Shared<T>` may cross sorties only when `T: Send + Sync`. Otherwise it is confined to the sortie that created it.
- Cycles made entirely of `Shared<T>` leak by design. Parent links in UI trees should be `Weak<T>`.
  The compiler does not detect or collect them.
- `Shared<dyn D>` is legal when `T: D`; the allocation is shared and the pointer metadata carries the vtable.

Compiler note (Meiya voice): "Shared command is still command. Name your owners, weaken your parent links, and return alive."

> **V4 native status (tier 3).** V4 lowers `Shared<T>`, `Weak<T>` and
> `SharedMut<T>` natively. A handle is a pointer to one counted box
> `{ strong, weak, borrow, T }` from the runtime (`freak_v4_shared_*` in
> `freak_llvm_runtime.c`, atomic counts). Strong counts handles, views and
> guards; weak counts `Weak` handles plus one reference held by all strong
> ones; borrow is readers, or -1 for a writer. Clone, downgrade, upgrade,
> views, guards and drops follow Meiya's drop plan, the payload drops once
> when strong reaches zero, and the box is freed when weak reaches zero.
> Handles are also shape fields, tuple, array and route slots, list elements,
> map values and payloads of other handles, in generic instances too, and
> `Shared<dyn D>` shares the box of the concrete handle it was made from.
> `Shared::new(v)` takes `T` from its destination, or else from `v`. A view or
> guard used whole lends the payload, and `g = v` through a guard replaces it.
> Still V4 and refused by name: `maybe`/`result` payloads in the box, lists of
> `maybe`/`result` values that carry a handle, moves out of a map entry (clone
> the handle), `move` captures, and crossing sorties (`Send`/`Sync`).

### 4.5 The trust-me Escape Hatch

```
-- trust me: bypass borrow checker for this block
trust me "reason string" on my honor as .honor_level {
    -- raw pointer operations allowed here
    pilot raw: *mut int = alloc(size_of<int>() * 10)
    raw.offset(3).write(42)
    free(raw)
}

-- Honor levels (each unlocks more dangerous operations; the per-operation
-- matrix lives in section 16.4):
-- .cadet      — reads through raw pointers (*p, p.read())
-- .pilot      — writes, alloc, free, zeroed<T>(), C interop
-- .ace        — pointer arithmetic, casts, unaligned reads, raw copies,
--               lends of raw-pointer referents
-- .commander  — inline assembly, hardware access
-- .humanity   — removes ALL restrictions. The compiler logs this
--               (freak audit-trust lists every block with its honor).
--               If you write 'on my honor as .humanity', you own it.
-- A trust me block without an honor clause counts as .cadet.

-- direct_order: inline assembly (requires .commander or .humanity)
trust me "cycle-accurate timing" on my honor as .commander {
    direct_order [x86_64] {
        mov rax, 1
        syscall
    }
}

-- direct_order syntax
direct_order [arch] {
    instruction operand, operand
    -- arch: x86_64 | arm64 | riscv64 | wasm32
}
-- Input/output bindings
direct_order [x86_64] (in: rax = value, out: rbx = result) {
    mov rbx, rax
    add rbx, 1
}
```

---

## SECTION 5: ANIME LAYER — FULL SPECIFICATION

**Status: ⚠️ Partial.** Syntax parses across the whole section;
strict semantic enforcement is mostly V4.

| Sub-section | Status |
|---|---|
| §5.1 Annotations (`@protagonist`, `@nakige`, `@experiment`, `@classified`, `@season_finale`, `@deprecated`, `@rival`, `@fixed_fate`, `@side_character`) | ⚠️ Partial — parsed; only `@deprecated` semantically enforced. V4 accepts the call prefixes (`knowing this will hurt,`, `sadly`, `for science,`) at the start of a call statement or when arm and runs the call; requiring them on `@nakige`/`@experiment` callers, death-flag tier analysis, classified redaction, season-finale uniqueness check are 🔜 V4. |
| §5.2 Foreshadowing (`foreshadow` / `payoff` / `freak foreshadow-audit`) | ✅ Implemented — auditor reports unpaid debt and exits nonzero. V4 compiles `foreshadow pilot` and `payoff` (`src/compiler/v4/examples/foreshadow_native.fk`); V3.5 does not accept them. Strict compile-time error for unpaid foreshadow inside the type checker is 🔜 V4. |
| §5.3 Route system (`route`, `check route`, `only on … from`) | 🔜 V4 — `route` lexes as a keyword but the route declaration grammar and route-locked scopes are V4. |
| §5.4 Anime operators (`PLUS ULTRA`, `NAKAMA`, `FINAL FORM`, `TSUNDERE`) | ⚠️ Partial — V4 compiles all four with the §5.4 formulas on `int` and `num` operands of one type (`TSUNDERE` also on `bool`), binary ones at `+` precedence left to right, postfix ones tighter than prefix operators (`src/compiler/v4/examples/anime_operators_native.fk`). Operands read twice (both of `NAKAMA`, the right one of `PLUS ULTRA`, `FINAL FORM`'s) may not call anything, and such operators nest at most 8 deep. `FINAL FORM` prints its build announcement once per module; the 5-second pause is not taken. V3.5's prefix spellings (`PLUS ULTRA x`) do not carry over. |
| §5.5 `deus_ex_machina` block | ⚠️ Partial — 20-word minimum is enforced (compile error if shorter). The "all safety checks suspended within the block" semantic, the `>3 = warning` / `>10 = error` codebase-wide limit, and pragma-level optimization codegen are 🔜 V4. `freak audit-miracles` reports every block. |
| §5.6 Training arc loop | ⚠️ Partial — V4 enforces condition-first, re-evaluated session caps with a shared increment for `continue`, plus the `with growth` mutation check for local and projected subjects. The closed scalar/owned-Word native matrix passes O0/O2/O3 and ownership/sanitizer controls; production parity and static unreachable-condition warnings still expand. |
| §5.7 Isekai and Eventually | ⚠️ Partial — both parse; V3.5 does not accept `isekai`. V4 lowers `isekai { } bringing back { vars }` as a fresh scope that sees no enclosing local, moving each brought-back name into the enclosing scope (`src/compiler/v4/examples/isekai_native.fk`). Since 0.16.1 V3.5 runs `eventually { }` at scope exit, newest first, on block fall-through, `give back` (after the return value is computed), `break` and `continue`, on both backends (`tests/v3_eventually.py`); `give back`/`break`/`continue` that would leave the body are rejected. V4 lowers the same order natively, plus `eventually if cond { } else { }` (the whole `if` runs at scope exit); `?` while a body is pending is refused by name there. Running on panic is 🔜 V4: today a V4 panic prints its message and ends the process (exit 101, or SIGABRT under `--panic abort`), so no `eventually` body or destructor runs. |

### 5.1 Annotations

```
-- @protagonist: plot armor. auto-grants power<over9000> and mood .protagonist
@protagonist
pilot takeru = Eishi::new("Takeru")

-- @nakige: tragedy annotation. callers must acknowledge.
@nakige
task sacrifice(ally: Pilot) -> void { ... }

-- Call requires one of:
knowing this will hurt, sacrifice(sumika)
sadly sacrifice(sumika)
-- A prefix starts a call statement (or a when arm) and the call runs as
-- usual; inside an expression, or before something that is not a call, it
-- is an error.

-- @side_character: death flag monitoring
-- Compiler (via Opus API) monitors for the four death flag tiers:
-- Tier 1 (warning): mentions family, shares photo, talks about plans
-- Tier 2 (warning): "after this mission..." statements
-- Tier 3 (error): name established, given backstory, forms bond
-- Tier 4 (error + @i_know_what_im_doing required): the death flags are all set
@side_character
pilot hayase = Eishi::new("Hayase Mitsuki")

-- Override death flag error:
@i_know_what_im_doing("hayase is supposed to die here")
@side_character
pilot hayase = Eishi::new("Hayase")

-- @experiment: Yuuko's lab annotation. requires 'for science,' to call.
-- All calls logged to research.fklog automatically.
@experiment("XM3 reflex override — may cause dissociation")
task activate_xm3(lend mut p: Eishi) { ... }
for science, activate_xm3(takeru)

-- @classified: value is redacted from ALL output
-- Compiler errors, logs, stack traces, debug symbols — all show [REDACTED]
-- Requires --clearance=TOP_SECRET flag to unredact
@classified("Operation Ouka — council eyes only")
pilot operation_target: word = "Sadogashima"

-- @rival: mutual power coefficient boost based on shared missions
@rival(meiya)
pilot takeru = Eishi::new("Takeru")
-- rivalry_coefficient = 1.0 + shared_missions * 0.05
-- Both pilots get the boost. It is mutual. That is the point.

-- @fixed_fate: outcome is certain. removes probability. removes maybe.
-- A task annotated @fixed_fate cannot return nobody or err.
@fixed_fate
task the_confrontation(takeru: Eishi, meiya: Eishi) -> route {
    route TrueRoute
}

-- @season_finale: ONE PER CODEBASE. MAXIMUM.
-- Uncaps all power levels. Pre-acknowledges all @nakige calls.
-- Silences all death flag warnings. Applies all optimizations.
-- Two @season_finale in one codebase = compile error:
--   "There can only be one final episode. Choose."
@season_finale
task alternative() { ... }
```

#### 5.1.1 Annotation and Macro Boundary

Anime annotations are compiler intrinsics, not user-defined macros.
`@protagonist`, `@nakige`, `@experiment`, `@classified`, and the rest of
the core cast are recognized by the compiler before type checking and may
change typing, diagnostics, optimization, or audit output.

User code cannot define syntax-rewriting macros in Alternative-4 Edition.
Unknown annotations are allowed only as inert metadata when namespaced:

```
@tool::sortie_panel("expanded")
task render_panel() { ... }
```

Rules:

- Built-in annotations are reserved words in annotation position.
- Namespaced custom annotations are preserved in the AST, emitted to IDE metadata, and ignored by the core compiler unless a registered tool consumes them.
- Custom annotations cannot introduce bindings, rewrite tokens, change borrow rules, or bypass visibility.
- An unnamespaced unknown annotation is a compile warning in dev builds and a compile error in release builds. Yuuko's note: "If you want magic, file the paperwork."

### 5.2 Foreshadowing System

```
-- foreshadow: mark a variable as a narrative promise
foreshadow pilot the_sword = get_from_storage("type-94")
-- Compiler tracks this. It MUST be paid off.

-- payoff: resolve the foreshadowing
-- Must occur in the same task or a task reachable from it
payoff the_sword
-- Error if foreshadow has no payoff before scope ends:
-- Error (Takeru voice, Timeline 3): "You set this up. You didn't finish it.
--   I've watched this happen four times now. Please. Pay it off."

-- foreshadow works with any expression
foreshadow pilot clue = "the culprit wore red"
foreshadow pilot weakness = calculate_beta_weakness(tier)

-- Multiple foreshadows can be paid off in batch
payoff { the_sword, clue, weakness }

-- A foreshadowed binding is otherwise an ordinary pilot binding (mut
-- allowed). payoff must name bindings a foreshadow set up.
```

### 5.3 Route System

```
-- route: visual novel outcome type
-- Declare routes a task can return
task confess(courage: num) -> route {
    if courage >= 100 { route TrueRoute }
    else if courage >= 50 { route GoodEnd }
    else { route BadEnd }
}

-- Built-in route names: TrueRoute, GoodEnd, NormalEnd, BadEnd
-- Custom routes: any identifier

-- Callers must handle all possible routes
check route confess(my_courage) {
    TrueRoute -> say "She said yes."
    GoodEnd   -> say "It went well."
    BadEnd    -> say "..."
    _         -> say "unknown outcome"
}

-- Route-locked variables: only valid on specific routes
pilot confession_result = confess(courage)
only on TrueRoute from confession_result {
    pilot ring = get_ring()   -- ring only exists on TrueRoute
    propose(ring)
}

-- @fixed_fate forces a specific route
@fixed_fate
task the_final_battle() -> route {
    route TrueRoute   -- this always returns TrueRoute. fate decided.
}
```

### 5.4 Operator System

```
-- PLUS ULTRA: exponential power scaling (emotion drives it)
pilot damage = base_power PLUS ULTRA emotion_intensity
-- Compiles to: base_power * (1.0 + emotion_intensity * emotion_intensity)

-- NAKAMA: friendship synergy (working together beats working alone)
pilot combined = takeru_power NAKAMA meiya_power
-- Compiles to: takeru_power + meiya_power + (takeru_power * meiya_power * 0.1)

-- FINAL FORM: ultimate squaring
pilot final = base FINAL FORM
-- Compiles to: base * base
-- Also: compiler prints a 5-second pause message at build time:
--   "...FINAL FORM activating. Please stand by."

-- TSUNDERE: inverse operator
pilot actual_feeling = tsun_response TSUNDERE
-- For bool: compiles to !(tsun_response)
-- For num:  compiles to -(tsun_response)
-- "It's not like I wanted this value to be true or anything."

-- Operators can chain
pilot result = base PLUS ULTRA emotion NAKAMA ally_power
-- Left-associative: ((base PLUS ULTRA emotion) NAKAMA ally_power)
```

### 5.5 deus_ex_machina Block

```
-- deus_ex_machina: bypass ALL safety checks
-- Requires a dramatic monologue of at least 20 words.
-- Logged separately to freak-audit-miracles.
-- More than 3 in a codebase triggers warning.
-- More than 10 triggers error.

deus_ex_machina "I know this is impossible and I know the odds are zero but
                 I have come too far and lost too much to accept that this
                 ends here, so it will not" {
    -- ALL borrow checker rules suspended
    -- ALL power level requirements waived
    -- ALL probability constraints removed
    -- ALL type safety suspended (with great power...)
    perform_the_impossible()
}

-- The monologue is NOT a comment. It is required. The compiler counts words.
-- Less than 20 words: compile error.
-- Error (Yuuko voice): "That wasn't a speech. That was a sentence.
--   If you're going to do something impossible, at least commit to it."
```

### 5.6 Training Arc Loop (Full Spec)

```
training arc until condition max N sessions {
    body
}

-- Compiles to:
-- int64_t __arc_sessions = 0;
-- for (; !(condition) && __arc_sessions < N; __arc_sessions++) {
--     body;
-- }

-- If condition is never met after N sessions, execution continues normally
-- continue ends one session and runs the conceptual session increment.
-- The condition is evaluated before the cap on every test; N is evaluated
-- again only when the condition is false. break and return keep their exits.
-- The compiler warns if static analysis shows the condition can never be met:
-- Warning (Takeru voice): "I've done this training arc. It doesn't work if
--   the condition is structurally unreachable. Trust me."

-- with growth: training arc variant that verifies progress each session
training arc until power >= 9000 max 100 sessions with growth {
    power += practice()
}
-- Compiler verifies body mutates the variable in the condition.
-- If it doesn't: compile error. You must actually train.
```

### 5.7 Isekai and Eventually Blocks

```
-- isekai: the protagonist dies and is reborn in another world (scope reset)
-- Creates a fresh scope with no access to outer variables
-- Outer state after isekai block is the state it was before + explicit exports
isekai {
    -- this scope has no access to outer variables
    -- start fresh. new world. new rules.
    pilot new_power = 9999
    pilot cheat_skill = "system administrator"
    ...
} bringing back { new_power, cheat_skill }
-- After the isekai block: new_power and cheat_skill exist in outer scope

-- Each name brought back moves out of the body into a new binding of the
-- enclosing scope (it must be declared in the body and must not already
-- exist outside); `bringing back { }` may be left out. A give back, break
-- or continue cannot leave an isekai body; a loop wholly inside it may.

-- Use case: complete isolation for a segment of logic
-- The compiler cannot see into an isekai block from outside
-- Useful for: sandboxed computation, testing extreme logic paths,
--             literally starting over without side effects

-- eventually: deferred execution block
-- Body runs when current scope ends, regardless of how it ends
eventually {
    cleanup_resources()
    log_mission_complete()
}
-- Similar to defer in other languages but named better
-- Multiple eventually blocks run in reverse order (LIFO)
-- eventually runs even if a panic occurs (before unwind)
-- eventually runs even if give back is hit

-- eventually with condition
eventually if mission_failed {
    sound_retreat()
}
```

---

## SECTION 6: MODULE SYSTEM AND HANGAR

**Status: ⚠️ Partial.** `launch`, `use module::{names}`, and
the core Hangar commands (`init`, `add`, `remove`, `install`, `version`,
`install freak`, `search`) ship. **🔜 V4:** `launch(package)` package-private
visibility and `use module::*` glob imports.

**Maverick (V4) module graph.** A V4 build starts at the entry file and loads
every module its top-level `use` items reach: `use a::b::{x}` is the file
`a/b.fk` beside the entry file (`self::a::b` is the same path, V3.5's
spelling), and `use std::m` is the file `std.toml` names for `m` (`std::mem`
and `std::ffi` are compiler facades with no file). Each file is loaded once,
so modules may import each other. A selected item must be declared by that
module and published with `launch`, `launch(universe)` or `launch(package)`;
standard modules stay V3.5's ambient payload, whose items are all public.
Naming another module's item needs a `use` that selects it or a glob of its
module. Unlaunched and `launch(package)` tasks of a multi-file build get
internal linkage. Tasks have module scopes: a private task, or a task
several modules declare, is bound per module (its symbol is
`<module>::<name>`), so private helpers may repeat across modules and two
modules may launch one name; two explicit imports of one name, or a used
name two globs bring in, are errors (§17.4). Types, constants and globals
are scoped per module the same way, so two modules may each have a `Ship`.
`use tactics` (or `use tactics as t`) names the module, and its launched
items are `tactics::item`; any item can come in under another name with
`as`. A local or parameter may not reuse a name its module binds to an item
that needed a module scope. Hangar packages load from the entry's enclosing
`hangar.toml`: its `[modules]` name project modules, its path, Git and
registry dependencies are Hangar units, resolved and verified as V3.5 does
(`hangar.lock` and Hangar's store), and a dependent selects items through the package's `[exports]`
(`use geo_kit::{area}`), as in V3.5, or names the package (`use geo_kit`) and
writes `geo_kit::area`; a `launch(package)` item is visible to every module of
its own package and refused to dependents. Glob imports of packages and
`launch use` re-exports are refused by name until later rows.

### 6.1 Module System

```
-- File = module. Directory = module with same name as directory.
-- Without launch: private to the declaring module.
-- launch(package): visible inside the current Hangar unit.
-- launch or launch(universe): public to dependent packages.

launch task my_function() { ... }
launch(package) task helper_for_this_unit() { ... }
launch shape MyType { ... }
launch use muvluv::BETA::{Tier, Hive}   -- re-export

-- Imports
use tactics::{engage, Formation}
use tactics::*
use muvluv::{TSF, Eishi}
use cosmo::OrbitalStrike as Strike
use[feature="orbital"] cosmo::GBomb
```

### 6.2 hangar.toml

```toml
[unit]
name        = "my-project"
version     = "1.0.0"
author      = "Shirogane Takeru"
entry       = "src/main.fk"
edition     = "alternative-4"

[build]
mode        = "shonen_jump"
target      = "x86_64-linux"
voice       = "yuuko"

[dependencies]
muvluv      = "2.0.0"
std-tactics = "^1.4"

[profile.final_form]
optimize    = "maximum"
drama_pause = true
```

### 6.3 Hangar CLI

```
hangar init                -- create project
hangar install             -- install all deps
hangar add [unit]          -- add dependency
hangar remove [unit]       -- remove dependency
hangar update              -- update all deps
hangar launch              -- publish to registry
hangar search [q]          -- search registry
hangar status              -- show installed units + power levels
hangar clean               -- clear cache
```

---

## SECTION 7: STD LIBRARY — COMPLETE REFERENCE

**Status: ⚠️ Partial.**

| Module | Status |
|---|---|
| `std::math`, `std::math3d` | ✅ Implemented (pure FREAK) |
| `std::string`, `std::convert`, `std::algorithm`, `std::version`, `std::zip` | ✅ Implemented (pure FREAK) |
| `std::json`, `std::http` | ✅ Implemented (pure FREAK + TCP runtime) |
| `std::http_server` | ✅ V3.5 bounded HTTP/1 transport (C/LLVM runtime): one event loop per worker process (epoll/kqueue/WSAPoll) serving many connections, keep-alive and pipelining, optional worker processes, streamed file responses (`http_send_file`); application-owned routing and JSON policy, one active request per worker, no TLS. See [deployment profile](docs/v35-http-floor.md). Maverick (V4) builds it natively with V3.5's output; there, header and path words replace bytes that are not UTF-8 with U+FFFD (the raw bytes stay available through `request_header_value_bytes` and `request_body`). `next_request` parks inside an oni and blocks the process outside one. |
| `std::fs`, `std::bytes` | ✅ Implemented (C runtime) |
| `std::time` | ✅ Clocks and `time::sleep` (C runtime); `DateTime`, `Duration`, `TimeZone`, `Instant`, `Stopwatch`, `PeriodicTimer`, formatting and parsing (pure FREAK, `use std::time`, V3.5 and V4). Duration literals and `time::now()` spelling are 🔜 V4 (§7.9) |
| `std::process` | ⚠️ Partial in shipping V3; the normative `args() -> List<word>` surface requires the V4 list ABI |
| `std::ui` | ⚠️ Partial in V3 — LLVM/Windows Win32-GDI window, indexed event, and raw drawing floor only; no owned event-list API, POSIX native backend, or executable C UI path. COCKPIT is a Maverick source preview, not a frozen-V3 package. Maverick (V4) builds the same floor and the COCKPIT package with V3.5's output; its window backend is Windows only too. |
| `std::random` | ⚠️ Partial in V3.5 — OS-secure scalar floor (`random_secure_int`, `random_secure_bits63`, `random_secure_below`, `random_secure_range`, `random_secure_hex`); `rand`, `pick`, seeded `Rng` and the `SecureRng` shape are 🔜 V4 |
| `std::crypto` | ⚠️ Partial in V3.5 — native `crypto_sha256`, `crypto_hmac_sha256` and `crypto_pbkdf2_sha256` over ByteBuffers; ciphers, signatures and constant-time comparison are 🔜 V4 |
| `std::tls` | ⚠️ Partial in V3.5 — TLS 1.2/1.3 client and server sessions on connected TCP sockets (vendored mbedTLS 3.6.8 LTS): verify modes full/chain/none, system or PEM trust roots, ALPN, SNI, X25519 through upstream's verified Everest (HACL*) Curve25519, in-process session-ticket resumption (TLS 1.2, and TLS 1.3 in PSK-with-ECDHE mode only), blocking and non-blocking I/O, peer certificate for channel binding, and a C API for the `http_server` event loop; session resumption across processes, client certificates and OCSP are 🔜 V4 |
| `std::thread` (`spawn`, atomics, channels) | 🔜 V4 |
| `std::anime` (mood arithmetic, power checks) | 🔜 V4 (depends on §2 types) |
| `std::narrative` (death-flag analysis, foreshadow logs) | 🔜 V4 (depends on §5 enforcement) |
| `std::test` | ✅ Ordinary assertion helpers in current V3.5 native project tests; `test "..." { expect ... }` blocks remain 🔜 V4 |
| `std::ffi`, `std::os`, `std::panic`, `std::regex`, `std::crypto`, `Shared<T>` / `Weak<T>` / `size_of<T>()` | ⚠️ Partial — V4 normalizes core `std::ffi` boundary aliases and uses them in extern/layout safety checks; `Shared<T>` / `Weak<T>` type and method surfaces lower through TY/MIR/Meiya and natively as counted boxes with runtime borrow state (§4.4), and V4 lowers `size_of<T>()` / `align_of<T>()` / `null<T>()` / `zeroed<T>()` / `alloc` / `free` natively for fixed-layout types (§7.18, §16.4), while `copy_nonoverlapping`, platform modules, panic, regex, crypto still expand |

The prelude (always-available types and `say`/`ask`/`panic`) ships in v0.13.x
but several primitive types listed below (`tiny`, `uint`, `char`, `big`,
`float`, `float32`, `never`) are 🔜 V4 — see §1.3.

### 7.1 Prelude (always available, no import needed)

Types: num, int, uint, tiny, float, float32, big, word, bool, char, void
Compound: maybe<T>, result<T,E>, List<T>, Map<K,V>
Doctrines: Displayable, Comparable, Equatable, Cloneable, Hashable,
           Callable, MutCallable, OneShot, Add, Sub, Mul, Div, Neg, Eq, Ord
Functions: say, ask, panic
Constants: num::PI, num::E, num::INF, num::NAN, num::OVER9000,
           int::MAX, int::MIN

**Implemented:** the types, `say`, `ask` and `panic` on both compilers. `ask`
gives back the line without its newline, and `""` at the end of input.
**Planned:** every constant listed here (`num::PI` to `int::MIN`).

### 7.2 std::word

```
"hello".length          -- character count (not bytes)
"hello".bytes           -- byte length
"hello".slice(0, 3)     -- character-indexed slice
"hello".contains("ell")
"hello".starts_with("he") / .ends_with("lo")
"a,b,c".split(",")      -- List<word>
"  hi  ".trim() / .trim_start() / .trim_end()
"hello".to_upper() / .to_lower()
"hello".replace("l", "r")
"42".to_int()           -- maybe<int>
"3.14".to_num()         -- maybe<num>
"hello".chars()         -- List<char>
"hello".bytes_raw()     -- List<tiny>

-- V4's native .to_lower() checkpoint borrows a sized UTF-8 receiver and
-- returns a fresh owned word with Unicode 17 default lowercase/FinalSigma.
-- Closed MIR v7 identity119, restored-call/loan/editor contracts and the
-- O0/O2/O3 sanitized native gate cover this subset. Other listed methods and
-- checked maybe parsing retain their separate conformance status.
-- V4 also lowers V3.5's .trim() (ASCII whitespace), .replace(old, new) (every
-- non-overlapping match, left to right) and .repeated(n), and orders words
-- with < <= > >= byte by byte, the shorter word first on a shared prefix,
-- exactly as V3.5 does (examples/std_text_native.fk).

-- WordBuilder for mutable construction
pilot b = WordBuilder::new()
b.push("Mission: ")
b.push(name)
pilot result: word = b.build()
```

**Implemented on V4:** `length`, `bytes`, `slice`, `contains`, `starts_with`,
`ends_with`, `split`, `trim`, `to_upper`, `to_lower`, `replace`, `to_int` and
`to_num`, plus `byte_length`, `substring`, `char_at`, `byte_at`, `code`,
`checksum` and `repeated`. `to_num()` reads one whole decimal number: an
optional sign, digits with an optional point and an optional exponent. Any
other text, or a value too large for a `num`, is `nobody`. Std modules and
bootstrap files keep V3.5's `to_num`, which gives back the `num`.
**V3.5 only:** `parse_int` and `parse_num` below. **Planned:** `trim_start`, `trim_end`, `chars`, `bytes_raw` and
the `WordBuilder` shape; use the `word_builder::` calls below.

**V3 platform campaign implementation:** `pattern.repeated(count: int)` returns
an owned word containing complete copies of the pattern's UTF-8 byte sequence.
An empty pattern or nonpositive count returns empty; nonempty output uses one
checked exact allocation, and unrepresentable sizes fail before copying. This
does not change V3's existing byte-indexed word operations. General construction
uses the procedural `word_builder::new/with_capacity/reserve/capacity/length/
clear/append/append_char/append_int/finish/discard` surface. Builder handles are
generation-checked and explicitly consumed by `finish` or `discard`; `finish`
returns owned storage. The nominal builder example above remains the broader
API direction, not an executable V3 shape contract. Python bootstrap emission
rejects these owned-return operations. `word += word` appends through the
checked ownership contract (see the `+=` note under `std::num` conversions);
other compound operators on words remain rejected.

Runtime-owned LLVM words retain their explicit byte length in the existing
ownership registry without changing the integer-pointer ABI. Embedded NUL bytes
produced at runtime survive cloning, construction, byte-indexed transforms and
the tested I/O bridges; the static NUL byte returned by `char_at` remains a
borrowed length-one value. Unknown foreign pointers retain the legacy C-string
interpretation. This does not relax ByteBuffer's NUL-free text conversion or
the builder's `append_char(0)` restriction. `tests/v3_word_length_parity.py`
records the supported producer/consumer and ownership coverage.

**V3 checked parsing implementation:** `"42".parse_int()` and
`"3.14".parse_num()` are strict full-input conversions that report through
the sticky `parse_status()` / `parse_clear_status()` channel instead of the
broader `maybe`/`result` API direction above, which remains a V4 contract.
`parse_status()` returns `0` on success, `1` for invalid input (empty text,
sign-only text, invalid digits, junk suffixes including whitespace,
malformed exponents), and `2` for out-of-range magnitudes (int
overflow/underflow, num overflow/underflow to infinity or zero). Failures
keep the first code until `parse_clear_status()` runs, mirroring the
ByteBuffer `status()` / `clear_status()` convention; successful parses leave
the channel unchanged. The legacy `"...".to_int()`, `"...".to_num()`, and
`parse_num()` entry points stay lenient and never touch the channel.
`tests/v3_checked_parsing.py` guards malformed, boundary min-max,
junk-suffix, and overflow cases with C/LLVM parity and no-leak runs.
Subnormal `parse_num()` inputs follow the host libc: whether a subnormal
result reports status `2` via `ERANGE` varies by platform, so only
whitespace handling and normal-range boundaries are pinned cross-platform.

### 7.3 std::num

```
42.abs() / 42.sign()
x.clamp(lo, hi)
x.pow(exp) / x.sqrt() / x.cbrt()
x.floor() / x.ceil() / x.round()
x.to_word() / x.to_word_fmt(decimals: 2)
x.is_nan() / x.is_inf() / x.is_finite()
int::checked_add(a, b)   -- maybe<int>, overflow-safe
```

**V3 conversion implementation:** `int.to_word()`, `num.to_word()`, and
`bool.to_word()` are implemented with C/LLVM parity, as are the `int <->
num` cross conversions. The legacy `word_from_int()`, `word_from_bool()`,
and `format_num()` aliases remain and agree with the methods. V4 lowers
`.to_num()`, `.to_int()`, `.to_uint()` and `.to_tiny()` between `int`,
`uint`, `tiny` and `num` natively through its checked numeric runtime (a
value that does not fit traps), beside the `.to_word()` methods. The rest of this section (`abs`, `sign`, `clamp`, `pow`, `sqrt`,
`floor`, `ceil`, `round`, `to_word_fmt`, the `is_` predicates, and the
overflow-safe variants) remains planned. `tests/v3_conversions.py` pins
the implemented surface.

**V3 word `+=` implementation:** `text += other` appends through the
checked ownership contract with C/LLVM parity: mutable locals grow in
place, globals go through concat plus replace, and shape fields and list
elements reuse the existing compound-projection paths. Self-append
(`s += s`) and owned temporaries (`s += n.to_word()`) are sound; other
compound operators on words remain rejected. `tests/v3_conversions.py`
pins the value, ownership-audit, and rejection coverage.

### 7.4 std::collections

```
-- List<T>
List::new() / List::with_capacity(n)
list.push(val) / list.pop() / list.insert(i, val)
list.get(i) / list[i] / list.first() / list.last()
list.length / list.empty() / list.clear()
list.contains(val) / list.index_of(val)
list.sort() / list.sort_by(key, dir)
list.reverse() / list.shuffle() / list.dedup()
list.slice(from, to) / list.take(n) / list.skip(n) / list.chunk(n)
list.join(sep)   -- word, T: Displayable

-- Map<K, V>
Map::new() / Map::from(pairs)
map.get(key) / map.get_or(key, default)
map.set(key, val) / map.remove(key)
map.keys() / map.values() / map.pairs()
map.merge(other) / map.merge_with(other, resolve)

-- Set<T>
Set::new()
set.add(val) / set.remove(val) / set.contains(val)
set.union(other) / set.intersect(other) / set.difference(other)
set.subset_of(other)

-- Lineup<T> (FIFO Queue)
Lineup::new()
lineup.enqueue(val) / lineup.dequeue() / lineup.peek()

-- Heterogeneous doctrine-object collections
pilot widgets: List<dyn Widget> = []
widgets.push(Button::new("OK"))
widgets.push(TextInput::new())

-- Shared graph collections
pilot children: List<Shared<dyn Widget>> = []
children.push(Shared::new(Button::new("Deploy")) as Shared<dyn Widget>)
```

**Implemented on V4:** `List`: literals, `List::new`, `List::with_capacity`,
`List::filled`, `push`, `pop`, `get`, `list[i]`, `length`, `capacity`,
`reserve`, `clear`, `contains`, `join`; `Map`: `Map::new`, literals, `get`, `set`, `remove`,
`map[key]`, `length`; `Set`: `Set::new`, `add`, `remove`, `contains`, `length`;
lists of `dyn` and `Shared` values. **V3.5 only:** the
shape-list extrema below; V3.5 has no `Map` or `Set`. **Planned:** every
other method listed here, iteration over `Map` and `Set`, and `Lineup`.

Collection rules:

- Generic collections are invariant in `T`. `List<Button>` is not a `List<dyn Widget>`; push elements into a `List<dyn Widget>` or map explicitly.
- `List<dyn D>` stores owned doctrine objects as fat pointers plus drop glue.
- `List<Shared<dyn D>>` stores shared pointers to erased objects and is the preferred representation for UI trees, scene graphs, IDE buffers, and other cyclic-ish systems.
- `Map<K,V>` keys must implement `Eq + Hashable`. `dyn` keys are forbidden unless the doctrine object also exposes stable equality and hashing through an object-safe doctrine.
- A list holds `maybe`/`result` values by value, like any other element. They are not `Copy`, even over scalar payloads: reading `xs[i]` or `xs.get(i)` moves the element out, `push` moves one in, `xs[i] = v` drops the old one, and each `for each` item is the walker's own copy.
- Removing an element drops the collection's ownership of that element. If the element is `Shared<T>`, the allocation remains alive while other strong references exist.
- `map[key]` reads or updates the entry for `key` in place and panics with `map key not found` when there is none; `map.get(key)` is the checked read and gives back `maybe<V>` holding a copy. `map[key] = val` is `map.set(key, val)`: it inserts or replaces, moving key and value into the map. `map.remove(key)` and `set.remove(val)` give back whether an entry was removed, `set.add(val)` keeps the first of two equal values, and `map.length` / `set.length` count entries. A lookup lends its key.
- Lending `map[key]` borrows the map: it cannot be changed or moved while that loan is live.
- Iteration order of `Map` and `Set` is not specified, so `for each` over them is V4 work (🔜). Maverick's native maps store entries densely and reorder them on removal.

**V3.5 shape-list extrema.** `list.min_by("field")` and `list.max_by("field")`
select a whole element from a `List<Shape>`. The argument must be a plain
string literal naming a direct `int` or `num` field of the element shape. The
compiler resolves the field at compile time. This literal selector form is
specific to V3.5. V4 may use a callable key selector, such as
`routes.min_by_key(|r| => r.cost)`. Its spelling and result ownership are open.

Each method scans once in list order, takes O(n) time and O(1) auxiliary
space, and keeps the first element among equal keys. For `num` keys, the scan
skips NaNs when an ordered key
exists and selects the first element if every key is NaN. Positive and
negative zero compare equal.

The methods read the list and return an owned reference to the selected shape,
with the same ownership as `list[i]` in V3.5. The reference stays valid if the
list is cleared or dropped. An empty list panics with `min_by on an empty list`
or `max_by on an empty list`. Use `length()` to handle the empty case yourself.

```freak
shape RouteOption { name: word, cost: int, distance: num }

pilot routes = [
    RouteOption { name: "North", cost: 9, distance: 18.5 },
    RouteOption { name: "South", cost: 4, distance: 12.0 },
    RouteOption { name: "West", cost: 4, distance: 17.0 }
]
if routes.length() > 0 {
    pilot cheapest = routes.min_by("cost")
    pilot farthest = routes.max_by("distance")
    say cheapest.name  -- South, the first route with cost 4
    say farthest.name  -- North
}
```

### 7.5 std::iter (lazy, all collections)

```
.filter(|x| => bool)
.map(|x| => U)
.flat_map(|x| => List<U>)
.fold(init, |acc, x| => acc)
.each(|x| => void)
.each_index(|i, x| => void)
.find(|x| => bool) / .position(|x| => bool)
.any(|x| => bool) / .all(|x| => bool)
.take(n) / .skip(n) / .take_while(pred) / .skip_while(pred)
.zip(other) / .enumerate()
.collect() / .collect_map() / .collect_set()
.count() / .sum() / .min() / .max()
```

**Planned:** all of it. Neither compiler has iterator adapters; use `for each`.

### 7.6 std::io

```
use std::io::{ask, say_err, say_fmt, stdout, stdin}

say_err(msg)             -- stderr, with a newline
io::write(msg)           -- stdout, no newline (flushed, so prompts show)
io::write_err(msg)       -- stderr, no newline
ask(prompt)              -- read stdin line (also in prelude)
ask_secret(prompt)       -- no-echo input
stdout() / stderr()      -- raw Writer handles
stdin()                  -- raw Reader
```

**Implemented:** `say_err`, `io::write` and `io::write_err` on both compilers;
`ask` on both compilers. **Planned:** `say_fmt`, `ask_secret` and the raw handles.

### 7.7 std::fs

```
use std::fs::{read, write, exists, dir}

fs::read(path)           -- result<word, word>
fs::read_bytes(path)     -- result<List<tiny>, word>
fs::write(path, content) -- result<void, word>
fs::append(path, content)
fs::copy(from, to) / fs::move(from, to) / fs::delete(path)
fs::exists(path) / fs::is_file(path) / fs::is_dir(path)
dir::list(path) / dir::create(path) / dir::create_all(path) / dir::delete(path)
```

**Implemented:** `fs::read`, `write`, `append`, `delete` and `exists` on both
compilers. V4's `fs::read` gives back the `result` above; V3.5's gives back the
word. The checked calls of `examples/std_fs_checked_native.fk` cover file kinds,
directories and renames on both. **Planned:** `read_bytes`, `copy`, `move`,
`is_file`, `is_dir` and `dir::*` under these names.

### 7.8 std::net

```
use std::net::{TcpSocket, UdpSocket, Address}

TcpSocket::connect(addr)  -- promise<result<TcpSocket, NetError>>
TcpSocket::listen(addr)   -- result<TcpListener, NetError>
socket.send(bytes)        -- promise<result<void, NetError>>
socket.receive(max)       -- promise<result<List<tiny>, NetError>>
```

**V3 platform campaign implementation:** synchronous managed handles under
`tcp::socket_*` provide connect/listen/accept/send/receive/close, status,
local-port lookup and timeouts. ByteBuffer carries binary I/O;
callers handle partial transfers and release both socket and buffer handles.
This additive runtime floor does not implement the async types above. The
bounded `std::http_server` transport (event loop, keep-alive, worker
processes; handlers run one at a time per worker) also ships with V3.5;
applications own routing, validation and response policy. The userland
Ordnance example (`packages/http-server`) remains available. See the
[HTTP deployment profile](docs/v35-http-floor.md) for limits and verification.
The frozen LLVM word ABI remains an integer pointer, but runtime-owned words retain
their explicit byte lengths. Socket host validation therefore rejects runtime
embedded NULs on both C and LLVM instead of connecting to a truncated prefix.
Unknown foreign pointers still use their historical NUL-terminated length.

### 7.9 std::time

```
-- Always there, no import:
time::now_ms()           -- int, milliseconds since 1970, UTC
time::monotonic_ns()     -- int, only for measuring
time::sleep(ms)          -- blocks (an oni parks instead)

use std::time::{DateTime, Duration, TimeZone, Instant, Stopwatch, PeriodicTimer}

datetime_now()                         -- the clock on the wall, in the machine's zone
datetime_utc_now() / datetime_now_in("Asia/Tokyo")
datetime_from_ms(ms).in_zone("Europe/Bucharest").format("yyyy-MM-dd HH:mm")
datetime_parse("2026-12-26T18:10:36Z")
later.since(earlier)                   -- Duration
duration_hours(2).plus(duration_minutes(30)).human()
instant_now().elapsed()                -- Duration
time_unix()                            -- epoch seconds

-- Planned (V4)
time::now()  time::unix()  time::sleep(duration)
500.milliseconds / 2.seconds / 1.minute / 1.hour
```

**Implemented:** everything above "Planned", on V3.5 (LLVM and C) and V4.
`std/time.fk` is pure FREAK over the three clock builtins; the full list and a
C# phrasebook are in [docs/std-time.md](docs/std-time.md). Its contract:

- A `DateTime` is a moment (100 ns ticks) plus the zone it is read in, from year
  1 to 9999. `add_days`, `add_months` and `add_years` move the calendar and keep
  the time of day; `add_hours` and shorter, `plus` and `minus` move real time.
- A date that can't exist (30 February, an unknown zone, unreadable text) is
  *cursed*: `cursed()` is true, `curse()` says why, and every date made from it
  stays cursed (numbers and `Duration`s taken from it can't say so). Nothing panics and nothing turns into 1970 silently.
- A time the clocks show twice is the first one; `twin()` gives the other. A
  time the clocks skip lands as far past the jump as it was into the gap.
- `Duration` arithmetic that leaves the `int` range fails like any other `int`
  overflow.
- Time zones are compiled in from the IANA database, with their history since
  1970, and are found by IANA name, Windows name or offset. The machine's own
  zone is `FREAK_TIME_ZONE`, then `TZ`, then the system setting, then UTC.

**V3 scalar clock contract:** `time::now_ms() -> int` is Unix-epoch wall time;
`time::monotonic_ns() -> int` is a separate monotonic nanosecond reading for
elapsed measurements. Wall-clock values are not duration measurements. Invalid
platform samples, pre-epoch wall time and values outside V3's signed `int`
range fail explicitly. Both C and LLVM lower to the same runtime conversions.

### 7.10 std::math

```
use std::math::{sin, cos, sqrt, log, exp, gcd, simd}

math::sin(x) / math::cos(x) / math::tan(x)
math::asin(x) / math::acos(x) / math::atan(x) / math::atan2(y, x)
math::log(x, base) / math::ln(x) / math::exp(x)
math::gcd(a, b) / math::lcm(a, b)
math::to_rad(degrees) / math::to_deg(radians)
math::simd::dot(a, b) / math::simd::map(arr, f)
```

**Implemented:** `sqrt`, `pow`, `sin`, `cos`, `tan`, `floor` and `ceil` under
`math::` on both compilers; `use std::math` adds the pure FREAK helpers of
`std/math.fk` (`std_gcd`, `std_lcm` and others, as plain tasks).
**Planned:** the inverse functions, logarithms, `exp`, degree conversion and
`math::simd` under these names.

### 7.11 std::random

```
use std::random::{rand, rand_range, pick, secure, seed}

random::rand()                  -- num in [0, 1)
random::rand_range(lo, hi)      -- num in [lo, hi)
random::rand_int_range(lo, hi)  -- int in [lo, hi)
random::pick(list)              -- maybe<T>
random::secure()                -- SecureRng (OS entropy)
random::seed(n)                 -- seeded Rng (reproducible)
```

**Planned:** every name listed here. The scalar floor below is what ships.

> **Shipping V3.5 boundary:** `use std::random::{...}` provides the
> OS-secure scalar floor: `random_secure_int() -> int` (64 bits),
> `random_secure_bits63() -> int` (non-negative), `random_secure_below(n)`
> (uniform in `[0, n)`, no modulo bias), `random_secure_range(lo, hi)` and
> `random_secure_hex(bytes) -> word`. They read the operating system's
> generator (BCryptGenRandom, arc4random_buf, getrandom or /dev/urandom)
> and stop the program rather than fall back to a weak source. The
> `SecureRng` shape, seeded `Rng`, `rand()` and `pick()` above are V4.

### 7.12 std::process

```
use std::process::{run, spawn, pid, exit, env_var, args}

process::run(cmd, args)         -- result<Output, word>
process::spawn(cmd, args)       -- result<Process, word>
process::pid()                  -- uint
process::exit(code)             -- void, no return
process::env_var(name)          -- maybe<word>
process::set_env(name, val)
process::args()                 -- List<word>

-- Output shape: .stdout .stderr .exit_code .success
-- Process shape: .pid .wait() .kill()
```

**Implemented:** `pid`, `exit`, `set_env`, `env`, `arg`, `args_count` and the
shell `exec` on both compilers. **Planned:** `run`, `spawn`, `env_var` and
`args` with the shapes above.

> **Shipping V3 boundary:** `process::args()` is rejected rather than exposing
> the runtime's raw `argv` pointer as a fake list handle. Use
> `process::args_count()` with `process::arg(index)` in V3. The `List<word>`
> signature above remains the normative V4 API.

**V3 platform campaign scalar additions:** `process::pid() -> int`,
`process::env(name: word) -> word` and
`process::set_env(name: word, value: word)` use native system operations.
Environment lookup returns an independent owned UTF-8 copy; missing and empty
values both return empty on this scalar API. Mutating the environment does not
change a previously returned copy. Names/values are validated before platform
calls, and runtime lookups/mutations share a lock during snapshot creation.
This lock cannot synchronize foreign code that directly mutates the process
environment. The Python bootstrap rejects `process::env` and
`process::env_var` owned results because it lacks their cleanup path. Structured
spawn/capture/cwd/environment handles remain campaign work; legacy shell
helpers are not evidence that the structured APIs above are complete.

### 7.13 std::thread

```
use std::thread::{spawn, current_id, yield_now, available_parallelism}

thread::spawn(f: OneShot)       -- ThreadHandle
thread::current_id()            -- uint
thread::yield_now()             -- hint to scheduler
thread::available_parallelism() -- uint (logical cores)

-- ThreadHandle: .join() .id() .is_finished()

-- Atomic types (lock-free)
Atomic<int>:  .load() .store(val) .fetch_add(n) .compare_swap(old, new)
Atomic<bool>: .load() .store(val) .flip()
```

### 7.14 std::bytes

```
use std::bytes::ByteBuffer

ByteBuffer::new() / ByteBuffer::from(data: List<tiny>)
buf.write_byte(b) / buf.write_int(n) / buf.write_int_be(n)
buf.write_word(s) / buf.write_bytes(data)
buf.read_byte()   -- maybe<tiny>
buf.read_int()    -- maybe<int>
buf.read_word(len) -- maybe<word>
buf.seek(pos) / buf.position() / buf.length()
buf.to_list()     -- List<tiny>
buf.to_word()     -- result<word, word>
```

**V3 platform campaign implementation:** the native `ByteBuffer` surface uses
generation-checked handles with explicit `release()`, sticky `status()` and
`clear_status()`. Constructors are `new()` and `with_capacity(int)`. Supported
operations include reserve/capacity/length/position/remaining, clear/truncate/
seek, write/read byte, signed 64-bit write/read (`*_int` little-endian and
`*_int_be` big-endian), write/read word, independent copying `slice(start,len)`
and `to_word()`. Failed bounds/text operations report status and do not expose
out-of-bounds storage. Text conversion validates UTF-8 and rejects embedded
NUL. Returned words own their storage; copied handle values alias the same
resource, so release occurs once and stale handles fail explicitly. The old
by-value C struct layout remains preserved for ABI compatibility but is not
the native managed representation. Native list conversion, all unsigned-width
endian APIs and borrowed views are not claimed by this implementation. The
`maybe`/`result` and list-returning signatures above remain broader API targets.

**Indexed access (V3.5 since 0.16.1, and V4):** `buf.byte_at(i)` gives back
byte `i` (0-255) and `buf.set_byte(i, v)` overwrites it in place, for codecs
and crypto that patch bytes without copying the buffer into a list. Neither
moves the cursor or changes `length()`. A negative `i` or a `v` outside
0-255 sets the sticky INVALID_ARGUMENT status (2), an `i` at or past
`length()` sets OOB (1); the bytes stay untouched and `byte_at` gives back 0
while the buffer is in a failed state, like `read_byte`.

### 7.15 std::anime (always available)

```
-- mood type and arithmetic (see Section 2.4)
-- power<N> type (see Section 2.1)
-- prob[lo..hi] type (see Section 2.2)
-- route type (see Section 5.3)

anime::power_check(current, required)  -- bool
anime::route_reachable(r)              -- bool
```

### 7.16 std::narrative

```
use std::narrative::{DeathFlag, ForeshadowLog}

narrative::death_flags()       -- List<DeathFlag> (empty in release builds)
narrative::foreshadow_log()    -- ForeshadowLog
log.unpaid.length              -- should be 0 at program end
```

### 7.17 std::test

Current V3.5 development distributes ordinary `test_assert`, `test_assert_int`,
and `test_assert_word` helpers in `std/test.fk`. They terminate a failing
standalone test program with status 1. Declare these programs in the project's
`[tests]` table and run them with the native `freak test` command.

The richer test-block framework below remains V4 work; its proposed dev-only
stripping policy does not apply to the existing assertion helpers.

```
test "description" { ... }
test "name" @skip
test "name" @only
test "name" @nakige

expect X to be Y
expect X to not be Y
expect X to be greater than Y / less than Y / at least Y / at most Y
expect X to panic
expect X to match route Y

-- Output includes vibes rating:
-- vibes: MONO_NO_AWARE  (almost there. so close.)
```

### 7.18 std::mem

```
use std::mem::{Shared, Weak, size_of, align_of, alloc, free, null}

-- Shared ownership
pilot a = Shared::new(Button::new("Launch"))
pilot b = a.clone()
pilot weak = a.downgrade()

pilot view = a.borrow()             -- lend Button
pilot edit = a.borrow_mut()?        -- SharedMut<Button> guard
pilot unique = a.get_mut()?         -- lend mut Button, only if strong_count == 1 and no Weak

pilot maybe_alive = weak.upgrade()  -- maybe<Shared<Button>>

-- Raw allocation and layout queries (trust-me only for alloc/free/deref)
pilot bytes = size_of<WindowMessage>()
pilot align = align_of<WindowMessage>()

trust me "bridge to OS allocator" on my honor as .pilot {
    pilot p: *mut tiny = alloc(size_of<tiny>() * 256)
    p.write(42t)
    free(p)
}
```

Types and functions:

| Name | Meaning |
|------|---------|
| `Shared<T>` | Atomic reference-counted owning pointer. |
| `Weak<T>` | Non-owning observer pointer that can be upgraded while allocation is alive. |
| `SharedMut<T>` | Runtime mutable-borrow guard returned by `borrow_mut`. |
| `BorrowError` | Error when a shared borrow conflicts. |
| `size_of<T>()` | Compile-time size in bytes for sized `T`. Needs no `trust me`. |
| `align_of<T>()` | Compile-time alignment in bytes for sized `T`. Needs no `trust me`. |
| `alloc(bytes)` | Allocate `bytes` of zeroed raw memory for the `*mut T` binding it initializes. Requires `trust me` at `.pilot`. `alloc(0)` gives back a unique pointer that still needs `free`; a negative size panics. |
| `free(ptr)` | Free memory from `alloc`; `ptr` must be `*mut T`. Requires `trust me` at `.pilot`. |
| `null<T>()` | Produce a null raw pointer of type `*T` or `*mut T`. Needs no `trust me`. |
| `copy_nonoverlapping<T>(src, dst, count)` | Raw memory copy. Requires `trust me` at `.ace`. |
| `zeroed<T>()` | All-zero value. Requires `trust me` at `.pilot` unless `T: ZeroValid`. |

The names are builtins wherever the program does not declare its own
binding, task, or extern member of the same name; `use std::mem::{...}`
names them explicitly. `T` must be concrete: a generic parameter is
refused until monomorphized layout queries exist.

> **V4 status:** V4 lowers `size_of`, `align_of`, `null`, `zeroed`,
> `alloc`, and `free` natively for fixed-layout types that own nothing
> (scalars, raw pointers, tuples and fixed arrays of them, and nongeneric
> shapes of them); other types are refused by name. `alloc` is zeroed
> memory from the C allocator, so the conservative reading of "raw
> untyped memory" never hands out uninitialized bytes. `ZeroValid` does not
> exist yet, so `zeroed<T>()` always needs `trust me`.
> `copy_nonoverlapping` is gated at `.ace` and refused as not yet supported.
> The queries are compile-time per target: LLVM folds them for the
> target being built. A constant (root `fixed pilot`, array length, repeat
> count) has one value on every target, so there V4 evaluates the query on
> every target it supports and folds it only when they all agree
> (`size_of<int>()` is 8, `size_of<(tiny, int)>()` 16 everywhere); a value
> that differs between targets, such as anything holding a raw pointer
> (4 bytes on wasm32), is refused by name in a constant and belongs in a
> task body, where it folds for the target being built.
> A C width alias (`c_int`, `c_short`, ...) in a type argument stays
> fenced by name like every other non-boundary C width position, and an
> array length in a type argument must be a non-negative constant.
> A shape with `@layout(..., packed=N)`, directly or nested, is refused
> by name in layout queries, `zeroed`, `alloc` and `read_unaligned` until
> native records honor packing.

`Shared<T>` is the official tool for IDE widget graphs, syntax tree
sharing, cached diagnostics, and UI state that outlives one function call.
Weak parent links are not optional ceremony; they are how Sortie avoids
leaking the whole tree after closing one tab.

### 7.19 std::ffi

```
use std::ffi::{
    c_int, c_uint, c_long, c_ulong, c_short, c_ushort, c_size, c_isize,
    c_float, c_double, c_char, c_uchar, c_bool, c_void,
    usize, isize, wchar
}
```

`std::ffi` contains target-correct aliases for C and OS boundary types.
Their exact widths are chosen from the compilation target triple, not the
host machine running the compiler.

Rules:

- Use `c_int`, not FREAK `int`, for C `int`.
- Use `c_bool`, not FREAK `bool`, for C `_Bool` or Win32 `BOOL` wrappers that declare it.
- Use `c_size` for C `size_t`.
- Use `usize` and `isize` for pointer-sized OS callback parameters.
- Use `wchar` only for platform APIs that actually require wide characters.
- `c_void` may appear only behind a pointer or as an extern return type equivalent to `void`.

---

## SECTION 8: FULL LEXER SPECIFICATION

**Status: ⚠️ Partial.** All v0.13.x keywords lex correctly
(verified by `freak audit-conformance`). V4 token streams now carry lifetime
tokens (`'a`) and numeric suffixes (`42u`, `3.14f`, `42t`, `999b`).
**🔜 V4:** the `\|\|` xm3 branch separator (currently lexed as logical OR)
and remaining tolerant-lexer recovery depth for IDE mode (§17).

> **Compiler divergence note:** the v1 (Python) lexer in `freakc/lexer.py`
> and the v3 (self-hosting) lexer in `src/compiler/v3/lexer.fk` accept
> overlapping but not identical token sets. The V3 lexer is the
> bible-conformant target; v1 is a strict subset (FREAK Lite).

### 8.1 All Token Types

```python
class TokenType(Enum):
    # Literals
    INT_LIT / FLOAT_LIT / STRING_LIT / BOOL_LIT

    # Core keywords
    PILOT / FIXED / TASK / GIVE_BACK / SAY / SHAPE / IMPL / DOCTRINE
    LAUNCH / USE / AS / IN / LEND / MUT / MOVE / COPY / TRUST_ME
    VARIANT / ALIAS / EXTERN / DYN / NEVER / CONST_KW
    GIVE_BACK / BREAK / CONTINUE

    # Control flow
    IF / ELSE / WHEN / REPEAT / TIMES / UNTIL / WHILE / DONE / FOR_KW / EACH

    # Error handling
    CHECK / RESULT_KW / GOT / NOBODY / SOME / OK / ERR / OR_ELSE

    # Concurrency
    XM3 / SORTIE / DEBRIEF / FORMATION / FIRST_KW / ENTER / BRIEFING
    OBSERVE / WINGMAN / ON_KW / COMMS

    # Anime keywords
    TRAINING_ARC / SESSIONS / MAX / FORESHADOW / PAYOFF / ROUTE_KW
    KNOWING / SADLY / FOR_SCIENCE / ON_MY_HONOR / ONLY_ON / BRINGING_BACK
    ISEKAI / EVENTUALLY / DEUS_EX_MACHINA / DECLARE_WAS / PROB_WHEN

    # Operators
    PLUS / MINUS / STAR / SLASH / PERCENT / STAR_STAR
    EQ_EQ / BANG_EQ / LT / GT / LT_EQ / GT_EQ
    AND / OR / NOT / PIPE / QUESTION / BANG
    ARROW / FAT_ARROW / PLUS_ULTRA / NAKAMA / FINAL_FORM / TSUNDERE
    DOUBLE_PIPE   # || in xm3 blocks

    # Delimiters
    LBRACE / RBRACE / LPAREN / RPAREN / LBRACKET / RBRACKET
    COMMA / COLON / SEMICOLON / DOT / DOT_DOT / DOT_DOT_EQ / ELLIPSIS
    COLON_COLON / PIPE_SINGLE / AT

    # Assignment
    EQ / PLUS_EQ / MINUS_EQ / STAR_EQ / SLASH_EQ

    # Special
    IDENT / UNDERSCORE / NEWLINE / EOF
```

### 8.2 Multi-Word Tokens (lex greedily)

V3.5 reserves `while`, increasing its reserved-word inventory from 54 to 55.
This is a breaking change for older programs using `while` as an identifier.
`repeat while` uses the same reserved `while` token. Counted-loop `with` and
`step` are contextual words and do not enlarge that inventory.

```
give back / or else / trust me / for each / training arc
on my honor as / knowing this will hurt / for science
PLUS ULTRA / FINAL FORM / only on / bringing back
deus_ex_machina / declare was / prob when
fixed pilot / launch(package) / launch(universe)
```

### 8.3 V4 Keyword Casing

> **⚠️ V4 implementation contract.** This subsection applies to the currently
> implemented vocabulary in Maverick's `freak_lex`. It does not change the
> shipping V3 lexer/parser behavior, and it does not pre-reserve destination
> tokens from §8.1 before their parser and semantic vertical slices land.

Within that current V4 vocabulary, ordinary keyword words use exact lowercase
spellings. V4 token streams expose those lowercase values as keywords;
noncanonical forms such as `Task`, `TASK`, and `ShApE` remain identifiers and
therefore receive parser recovery diagnostics when used in keyword-required
positions. This boundary preserves intentional identifiers such as `Pilot`,
`Some`, and `SOME` instead of rewriting their spelling.

The multi-word anime operators `PLUS ULTRA` and `FINAL FORM` retain their
bible-level case-insensitive phrase-matching contract and canonical uppercase
token values. The V4 lexer still emits each word as its own identifier, and
MIR Build joins `PLUS` `ULTRA` and `FINAL` `FORM` when both words sit on one
line in their uppercase spelling; mixed-case phrase matching is not done yet.
The single-word anime operators `NAKAMA` and `TSUNDERE` are intentional
uppercase-only vocabulary; mixed- or lowercase variants are identifiers.
V4 implementations must enumerate those case-sensitive words before ordinary
keyword classification instead of accidentally lowercasing them.

### 8.4 Special Lexer Notes

- `--` starts a line comment, skip to end of line
- `---` (exactly three dashes) and `--!` start doc comments (13.1). To the
  compiler they are comments like any other; `freak doc` reads them from
  the token stream. Four or more dashes (`----`, banner lines) stay plain
  comments
- `done` closes blocks (synonym for `}`) when it starts its line; a header
  line without `{` opens a block a `done` at its indentation closes (1.2)
- `||` in xm3 blocks is branch separator (not OR)
- `@` followed by IDENT is an annotation
- `'` followed by IDENT is a lifetime annotation
- `...` is an ellipsis token used only in extern variadic signatures
- `prob[lo..hi]` lexes as: IDENT("prob") LBRACKET FLOAT DOT_DOT FLOAT RBRACKET
- Number suffixes: `42u` → uint, `3.14f` → float, `42t` → tiny, `999b` → big

---

### 8.5 Shipping V3 Native Symbol Boundary

The shipping V3 compiler reserves the `__freak_` prefix for generated native
symbols. An `extern task` whose native name begins with that prefix is a hard
type error; this prevents a raw ABI symbol from being shadowed by generated
locals, parameters, globals, or task symbols. Ordinary source task symbols are
mangled into the reserved namespace and therefore cannot collide with runtime
exports. A source task also cannot redeclare a compiler builtin call name;
such a declaration is rejected before either backend emits code.

---

## SECTION 9: FULL PARSER — AST NODES

**Status: ⚠️ Partial.** Core AST nodes (variables, tasks,
shapes, doctrines, control flow, error handling, anime constructs that
ship) are implemented. **🔜 V4:** tolerant parsing with `ErrorNode` /
`IncompleteNode`, recovery boundaries, AST node-id stability across
edits, incremental parsing, the IDE-grade autocomplete pipeline. Until
V4 lands, parse errors abort the build instead of producing diagnostic
trees.

> **Phase A finding:** the v1 (Python) parser fails on ~30 files in this
> repo — including V3 self-hosting source, `std/algorithm.fk`,
> `std/runtime.fk`, `tests/borrow_mut_reassign.fk`, and several
> `extern_*` tests — because V3 accepts a superset of v1's grammar.
> The V3 parser is the bible-conformant target; v1 is FREAK Lite.

All nodes from freak-lite-bible.md Section 7.1, plus:

```python
@dataclass
class VariantDecl:            # variant Name<T> { Case { fields } Other }
    name: str
    generics: List[GenericParam]
    cases: List["VariantCase"]
    annotations: List[Annotation]
    visibility: Visibility

@dataclass
class VariantCase:
    name: str
    fields: List[FieldDecl]   # empty for fieldless cases
    discriminant: Optional[Expr]
    span: Span

@dataclass
class TypeAliasDecl:          # alias Matrix = [[num; 4]; 4]
    name: str
    generics: List[GenericParam]
    target: TypeExpr
    visibility: Visibility

@dataclass
class GlobalConstDecl:        # root-scope fixed pilot NAME: T = expr
    decl: PilotDecl
    const_eval_required: bool = True

@dataclass
class FixedArrayType:         # [T; N]
    element: TypeExpr
    length: Expr

@dataclass
class ArrayLiteral:           # [a, b, c]
    elements: List[Expr]

@dataclass
class ArrayRepeat:            # [expr; N]
    value: Expr
    count: Expr

@dataclass
class DynType:                # dyn Widget
    doctrine: TypeExpr

@dataclass
class RawPointerType:         # *T / *const T / *mut T
    inner: TypeExpr
    mutable: bool

@dataclass
class DerefExpr:              # *ptr
    pointer: Expr

@dataclass
class PointerWrite:           # *ptr = value
    pointer: Expr
    value: Expr

@dataclass
class ExternBlock:            # extern [C, link="user32"] { ... }
    abi: AbiSpec
    items: List["ExternItem"]
    span: Span

@dataclass
class ExternTaskDecl:
    name: str
    params: List[Param]
    ret: TypeExpr
    abi: AbiSpec
    link_name: Optional[str]
    variadic: bool

@dataclass
class LayoutAnnotation:       # @layout(C), @layout(C, packed=1)
    kind: str
    options: Dict[str, Expr]

@dataclass
class ErrorNode:
    span: Span
    message: str
    expected: List[str]
    found: Optional[Token]
    recovered_children: List[Node]

@dataclass
class IncompleteNode:
    span: Span
    construct: str            # "task", "shape", "when-arm", etc.
    expected: List[str]
    partial: Optional[Node]

@dataclass
class PowerType:             # power<N>
    level: Expr              # can be numeric literal or 'over9000'

@dataclass
class ProbType:              # prob[lo..hi]
    lo: Expr
    hi: Expr

@dataclass
class CausalityType:         # causality<T>
    inner: TypeExpr

@dataclass
class MoodExpr:              # .chill, .hype, etc.
    variant: str

@dataclass
class MoodAdd:               # mood1 + mood2
    left: MoodExpr
    right: MoodExpr

@dataclass
class RouteDecl:             # route RouteName inside task body
    name: str

@dataclass
class RouteCheck:            # check route expr { Name -> ... }
    expr: Expr
    arms: List[Tuple[str, Block]]

@dataclass
class OnlyOnRoute:           # only on RouteName from expr { }
    route: str
    source: Expr
    body: Block

@dataclass
class XM3Block:              # xm3 { branch || branch }
    branches: List[Block]
    timeout: Optional[Expr]
    fallback: Optional[Block]

@dataclass
class Foreshadow:            # foreshadow pilot x = expr
    decl: PilotDecl

@dataclass
class Payoff:                # payoff x
    names: List[str]         # payoff { a, b, c } or payoff a

@dataclass
class DeusExMachina:         # deus_ex_machina "monologue" { }
    monologue: str           # must be >= 20 words
    body: Block

@dataclass
class TrainingArcWith:       # training arc ... with growth
    condition: Expr
    max_sessions: Expr
    body: Block
    growth_var: str          # variable that must change each session

@dataclass
class Isekai:                # isekai { } bringing back { vars }
    body: Block
    exports: List[str]

@dataclass
class Eventually:            # eventually { } / eventually if cond { }
    body: Block
    condition: Optional[Expr]

@dataclass
class ProbGate:              # prob[0.3] chance { }
    probability: Expr
    body: Block

@dataclass
class ProbWhen:              # prob_when expr { >= 0.9 -> ... }
    subject: Expr
    arms: List[Tuple[str, Expr, Block]]

@dataclass
class CausalityWrite:        # causality_val.write(expr)
    target: Expr
    value: Expr

@dataclass
class DeclareWas:            # declare x was val in timeline "name"
    variable: str
    value: Expr
    timeline: str

@dataclass
class DirectOrder:           # direct_order [arch] (bindings) { asm }
    arch: str
    inputs: List[Tuple[str, str, Expr]]    # (reg, name, expr)
    outputs: List[Tuple[str, str]]          # (reg, name)
    body: str                               # raw assembly text
```

---

## SECTION 10: TYPE CHECKER — FULL RULES

**Status: ⚠️ Partial.** Basic type inference and shape/
function/maybe/result checking ship. **🔜 V4 — most of the rules
listed below:** `power<N>` arithmetic, `prob[lo..hi]` range tracking,
`causality<T>` write broadcasts, mood compound verification, route
exhaustiveness, foreshadow strict pairing (compile error if unpaid),
classified redaction, `dyn` object-safety, FFI safety checks, layout
validation, isekai export validation, variant exhaustiveness (depends
on §1.14), and root-`fixed pilot` cycle detection. The
`deus_ex_machina` 20-word minimum is enforced today.

### 10.1 All Lite checks (from freak-lite-bible.md Section 8) plus:

- power<N> arithmetic: verify N at call sites, propagate through generics
- prob[lo..hi] range tracking: verify range doesn't exceed [0.0..1.0]
- causality<T> writes: verify all registered timelines are notified
- mood compound: verify both operands are mood type, compute result mood
- route coverage: all possible routes handled in check route blocks
- only on route: variable only accessible inside matching route block
- foreshadow/payoff: every foreshadow must have a reachable payoff
- deus_ex_machina monologue word count: must be >= 20
- @season_finale: exactly one per codebase
- @nakige: caller must use knowing/sadly prefix
- @experiment: caller must use for science prefix
- @classified: variable name/type redacted in all error output
- isekai export list: only listed variables escape the isekai block
- eventually: guaranteed execution tracked in control flow graph
- training arc with growth: verify condition variable mutated in body
- declare was: verify timeline name is registered causality timeline
- variant exhaustiveness: every `when` over a variant covers all cases or has `_`
- variant payloads: destructuring names and field types must match the selected case
- type aliases: expand aliases during type comparison but preserve alias names in diagnostics
- alias nominality: reject doctrine impls whose target is an alias instead of a nominal `shape` / `variant`
- root constants: evaluate root `fixed pilot` initializers at compile time and reject cycles
- arrays: verify fixed array lengths are compile-time constants and repeat initializers are `Copy` or `Cloneable`
- dynamic dispatch: verify object-safety for every `dyn D` and vtable availability for every erased type
- FFI safety: extern signatures may use only FFI-safe types unless wrapped in `trust me`
- layout annotations: reject `@layout(C)` shapes containing non-layout-stable fields
- visibility: public APIs cannot expose private types; package APIs cannot expose module-private types
- parser recovery nodes: `ErrorNode` and `IncompleteNode` have type `error` and suppress cascading diagnostics

### 10.2 Borrow Checker Pass (after type checker)

1. Build ownership graph: every value has exactly one owner
2. Track borrows: immutable borrows counted, only one mutable allowed
3. Verify lifetimes: no reference outlives its referent
4. trust-me blocks: suspended within block, re-engaged after
5. Track `Shared<T>` inner borrows through runtime guards and ensure guards do not escape
6. Reject sending `Shared<T>` across sorties unless `T: Send + Sync`
7. Treat `Weak<T>` as non-owning: it cannot produce a `lend T` without successful `upgrade()`
8. Report errors with Meiya voice

---

## SECTION 11: CODE GENERATION NOTES (Full Compiler)

**Status: ⚠️ Partial.** LLVM IR and C backends both ship. LLVM
handles core control flow, shapes/impl, arrays, strings, and the
fs/process/math/UI/TCP/JSON/HTTP surface. The C portability backend covers
the scalar, control-flow, word, array, and native-call paths, but packaged
shape/impl runtime storage is not yet a claimed executable path. Since 0.16.0
the LLVM backend lowers through LLVM's in-process IRBuilder by default (LLVM
22.1.8 inside release `freak`), verifies and optimizes the module in process
and gives clang an object to link. The same lowering still writes textual IR
for `--llvm-text`, `FREAK_IRBUILDER=off`, LTO builds and as the automatic
fallback. The LLVM backend emits
LineTablesOnly DWARF — `DISubprogram` per function plus per-instruction
`!dbg` annotations — so gdb/lldb get source-line backtraces today.
**🔜 V4 — the special codegen rules listed below:** mood as uint8_t,
variant tag+payload layout, `dyn` fat-pointer + vtable, `Shared<T>`
ref-count headers, extern target ABI selection, `deus_ex_machina`
pragma optimization, `isekai` fresh-frame isolation, `@classified`
debug-symbol stripping. JIT (LB7) and FullDebug DWARF (variable / type
metadata beyond LineTablesOnly) are V4.

The full compiler targets native code via LLVM IR or direct assembly,
not C. Key differences from FREAK Lite:

- power<N> types: completely erased at codegen, zero runtime overhead
- prob[lo..hi]: compiles to double + bounds metadata (stripped in release)
- causality<T>: compiles to value + broadcast function table
- mood type: compiles to uint8_t enum, compound arithmetic is integer ops
- variants: compile to tag + payload storage unless `@layout(C)` or `@repr(...)` fixes representation
- type aliases: erased after type checking
- fixed arrays: inline aggregate values; `[expr; N]` lowers to copy/clone initialization
- `dyn` doctrine objects: fat pointer + vtable; static generics remain monomorphized
- `Shared<T>`: runtime allocation header with strong/weak counters and borrow state
- extern calls: emit target ABI call sites exactly as declared; panics may not unwind across them
- xm3 {}: LLVM coroutines or OS threads, first-result-wins via atomics
- deus_ex_machina: pragma optimize("O3") + disable sanitizers for block
- isekai {}: fresh stack frame, only exports pass through
- eventually {}: RAII destructor pattern or longjmp cleanup chain
- training arc with growth: loop + static analysis at compile time
- @classified: debug symbols omitted, variable renamed to __classified_N

---

## SECTION 12: BUILD MODES

> **🔜 V4 — entire section.** None of the named build modes
> (`slice_of_life`, `mecha`, `shonen_jump`, `final_form`, `alternative`)
> are recognized in v0.13.x. Today the only build knobs are `--opt=0..3`
> (LLVM optimization level) and `--c` / `--llvm` backend selection.
> `final_form`'s 5-second build pause and the codegen variations per mode
> ship with V4.

```
slice_of_life   -- debug mode. full symbols. no optimization. death flags warn only.
mecha           -- release mode. O2. strip debug.
shonen_jump     -- progressive JIT. narrative PGO. frequency-based optimization.
final_form      -- maximum optimization. drama pause at compile start.
                   "...preparing final form. this may take a moment."
alternative     -- special mode. enables ALL anime features. full causality.
                   reserved for programs that are actually the final version.
```

---

## SECTION 13: COMPILER CLI — FULL COMMANDS

**Status: ⚠️ Partial.**

| Subcommand / flag | Status |
|---|---|
| `freak run`, `freak build`, `freak check`, `freak transpile` | ✅ Implemented — `run` caches only with fingerprints over source, loaded stdlib, resolved compiler/toolchain identity, backend flags, runtime inputs, and the output artifact, then revalidates immediately before launch. Concurrent writers to the same output are not serialized. |
| `freak` (main screen), `freak help` (every command), `freak version`, `freak init`, `freak flex` | ✅ Implemented |
| `freak doctor`, `freak doctor --fix`, `freak doctor --json` | ✅ Implemented — validates standard C headers plus native link/execution (not only `clang --version`), optional LLD, the complete runtime/UI + 11-module stdlib payload, and a full FREAK compile-link-execute probe; required failures return nonzero. `--fix` repairs the distribution as one staged unit. |
| `freak upgrade` | ✅ Implemented — current clients delegate to the tagged staged installer, with recoverable POSIX transaction state and a durable, hash-verified deferred Windows binary transaction. Immutable v0.14.0 POSIX clients require a standalone-binary hop followed by a second upgrade; immutable Windows clients must bootstrap once through `install.ps1`. |
| `freak uninstall`, `freak uninstall --dry-run`, `freak uninstall --yes` | ✅ Implemented — removes only what FREAK created: the installed payload, build cache, Hangar sign-in and installer PATH entries. Homebrew, Scoop and WinGet copies go through their manager. Projects are never deleted. |
| `hangar <cmd>` (its own command; the old `freak hangar <cmd>` runs it too, with a note on stderr) | ✅ Implemented |
| `freak audit-science`, `freak audit-trust`, `freak audit-miracles`, `freak foreshadow-audit` | ✅ Implemented (native CLI shells out to Python; native FREAK port is V4) |
| `freak audit-conformance` | ✅ Implemented (verifies §0.2 status table against the code) |
| `--llvm`, `--c`, `--opt=0..3`, `--target=TRIPLE`, `--strict-borrow` | ✅ Implemented |
| `freak test` | 🧰 Source-checkout shim — wraps `python tests/suite/run_tests.py`; it is not included in standalone release archives. The in-language framework with `test "name" { expect ... to be ... }` and vibes ratings is still 🔜 V4. |
| `freak vibe` | 🔜 V4 |
| `--voice=[character]` flag | 🔜 V4 (depends on §14) |
| `--clearance=TOP_SECRET` flag | 🔜 V4 (depends on `@classified`) |
| `--build-mode=[mode]` flag | 🔜 V4 (depends on §12) |
| `-o output_path` flag | 🔜 V4 (output path currently fixed to source basename + `.exe`) |
| `freak doc file.fk [-o DIR] [--private\|--public] [--json] [--test]` | ✅ Implemented on the V4 front end (13.1): runs the bundled `v4/freak-doc`. `--test` builds and runs the doc examples |

The table records v0.14.0 behavior. Current V3.5 development provides native
`freak test`: each source declared in `[tests]` supplies an ordinary `task main()`
and may use the existing `std::test` assertion helpers. It builds and runs with
the selected backend and immutable package graph; failures return nonzero.
The Python source-checkout regression harness remains a separate developer tool.
Build/run also accept checked `-o`/`--output` destinations. Richer test blocks and
annotations remain V4 work.

```
freak                         -- main screen: today's logo and where to start
freak help                    -- every command and flag
freak run file.fk             -- compile and run
freak build file.fk           -- compile to binary
freak check file.fk           -- type check + borrow check only
freak test                    -- native project programs declared in [tests]
freak vibe file.fk            -- Opus vibe analysis

hangar [command]              -- package manager (see Section 6.3)

freak audit-science           -- list all 'for science' calls
freak audit-trust             -- list all trust-me blocks, honor levels, C calls
freak audit-miracles          -- list all deus_ex_machina blocks
freak foreshadow-audit        -- list all foreshadow/payoff pairs
freak timeline-diff           -- show causality divergence between timelines

--voice=[character]           -- set error voice (yuuko/meiya/sumika/mana/sagiri/kasumi)
--clearance=TOP_SECRET        -- unredact @classified variables
--keep-ir                     -- keep intermediate representation files
--build-mode=[mode]           -- override hangar.toml build mode
--emit-c                      -- emit C instead of native (Lite compatibility)
```

### 13.1 Documentation (`freak doc`)

**Status: ✅ Implemented** (V4 front end; `freak doc` runs the bundled
`v4/freak-doc`).

Doc comments are line comments with a third character:

````freak
--! # Squadron
--! Module docs: `--!` lines before the module's first item.

--- How ready a pilot is. Compare with [Formation].
---
--- ```freak
--- pilot ok = launch_check(Pilot { name: "A", power: 9001 })
--- ```
@deprecated
launch shape Pilot {
    --- The callsign.
    name: word
}
````

- `--- text` documents the item right below it: a task, shape, route,
  doctrine, impl, alias, constant, global or extern block, and inside a
  body a field, route case or task. Attributes and `launch` may sit between
  the doc block and the item; a blank line or an ordinary comment ends the
  block, and a doc block that a blank line cuts off documents nothing.
- `--! text` documents the module, written before its first item.
- The marker and one following space are removed; a bare `---` is a blank
  line. `----` and longer are ordinary comments.
- Bodies are Markdown: paragraphs, `#` headings, lists, `>` quotes, code
  spans, `**strong**`, `*emphasis*`, links and fenced code. A fence with no
  language, `freak` or `fk` is a FREAK example, highlighted by the V4 lexer;
  its `# ` lines are setup hidden from the page.
- Intra-doc links: `[name]` or ``[`name`]`` link to the documented item of
  that name (the same module first), `[Type::member]` to a field, case or
  method (impl methods included), `[module::name]` to an item of another
  module. An unresolved link warns and renders as text.

`freak doc` reads the entry through the V4 module graph, HIR, resolve and
TY, so it documents what the compiler sees: every user module the entry
imports (std modules are left out), launched items of a library, and for a
program (an entry with `main`) private items too, marked private
(`--private` / `--public` override). Declarations are shown as written,
with type names linked to their items, a constant's inferred type from TY,
impl blocks under their type and implementors under their doctrine. Syntax
errors stop it; name and type errors only warn. Output is a static site
(`index.html` per entry, one page per module, `all.html`, search) and,
with `--json`, `doc.json` in format `freak-doc-json-v1`.

**Doc tests.** `freak doc file.fk --test` writes no pages; it builds and
runs every FREAK example in module docs and in the docs of launched items
and their members, with the bundled V4 compiler (`v4/freak-v4`;
`--compiler PATH` picks another). Each example is its own program, built
next to the module it documents with `use <module>::*` in front, so it sees
what the module launches, as a user would:

- An example without `task main` is wrapped in `task main() -> int { ...
  give back 0 }`; `use` lines at its left margin stay outside the wrapper.
  `give back 1` inside it fails the test.
- Its hidden `# ` lines are part of the program.
- It passes when it builds and exits 0. Fence attributes, after the
  language and comma or space separated (```` ```freak,no_run ````):
  `ignore` (not built), `no_run` (built only), `compile_fail` (must not
  build), `should_panic` (must build and exit non-zero).
- Examples on items that are not launched are skipped: no program outside
  the module can reach those items.

It prints one line per example, the program and the compiler or program
output for each failure, and a summary, and exits 1 if any example failed.

---

## SECTION 14: ERROR VOICE CAST

> **🔜 V4 — entire section.** Voice routing per error class is V4 work.
> v0.13.x emits generic compiler diagnostics. The borrow checker has
> signature anime phrasing (`"Shirogane. You gave this away."`,
> `"This binding was sworn to silence."`) but errors are not character-
> routed by category — that lands with the V4 diagnostic engine.
> The cast below is the V4 destination.


| Error Type              | Character | Personality                              |
|-------------------------|-----------|------------------------------------------|
| Borrow/lifetime         | Meiya     | Formal, disappointed, believes in you    |
| Type mismatch           | Yuuko     | Sarcastic, technically precise           |
| Power level             | Sagiri    | Blunt, no encouragement whatsoever       |
| Route handling          | Sumika    | Gentle, devastating subtext              |
| @nakige missing prefix  | Kasumi    | Quiet, clinical, saddest                 |
| Unused foreshadowing    | Takeru T3 | Tired, seen this 4 times                 |
| deus_ex overuse         | Yuuko     | Scolding ("Even I have limits")          |
| Syntax error            | Mana      | Direct, zero patience                    |
| death flag (tier 3-4)   | Hayase    | Doesn't know. That's the worst part.     |
| isekai scope violation  | Sumika    | "You can't bring that with you."         |
| causality divergence    | 00-Unit   | No emotion. Just facts. Somehow worse.   |

### V3 diagnostic codes and optional presentation

> Current V3 native CLI accepts `--diagnostic-cast=off|minimal|normal` for
> `build`, `run`, `check` and `transpile`, with default `off`. Known compiler
> codes with captured source snapshots receive deterministic appended lines;
> canonical messages, source/caret blocks and exit status stay unchanged.
> Category routing and the `--voice` override remain V4 work.

Stable codes live in `src/diagnostics/codes.json` (schema
`freak.v3.diagnostic-codes.v1`). Codes are never renamed, renumbered, or
repurposed; new conditions get new codes:

| Code | Condition | Default speaker hint |
|---|---|---|
| E0001 | Unknown binding | MEIYA |
| E0002 | Type mismatch | YUUKO |
| E0003 | Use after move | MEIYA |
| E0004 | Immutable reassignment | MEIYA |
| E0005 | Invalid call | YUUKO |
| E0006 | Index out of bounds | FREAK |
| E0007 | Numeric parse failure | YUUKO |
| E0008 | Numeric overflow | LLVM |
| E0009 | Allocation failure | MINISTRY |
| E0010 | Unsupported target | LINKER |

Optional cast packs are data only (JSON, no code execution) under
`src/diagnostics/packs/`: FREAK, YUUKO, MEIYA, HANGAR, COCKPIT, MINISTRY,
LLVM, LINKER, plus PLATFORM voices (`windows`/`linux`/`macos` in
`platform.json`). Exact-invalid-source easter eggs live in
`src/diagnostics/easter_eggs.json` and fire only on byte-exact match of a
registered invalid source after a failed check — never for valid sources or
near-misses. Resource companion lines live in
`src/diagnostics/resources.json` (E0009, normal mode only).

`src/diagnostics/selector.py` picks one line deterministically: SHA-256
over compiler version + code + file + line + column + source + speaker
(NUL-joined), index = digest mod pack line count, so the same input always
yields the same line. Presentation modes: `off` returns the canonical
diagnostic byte-identical; `minimal` appends `[CODE] line`; `normal`
appends `[CODE SPEAKER] line` (plus one deterministic resource line for
E0009). Executable proof: `python -u tests/v3_diagnostic_codes.py`.

The native CLI embeds the selector and packs, then appends presentation at
its command failure boundary from independently owned compiler source facts.
Current coded sites cover E0001–E0005, E0007 and E0008. E0006/E0009/E0010
remain reserved data entries without automatic shipping compiler sites.
Generic errors and unavailable source snapshots receive no appended line.
Invalid modes or conflicting duplicate flags fail before build state or
artifacts change. `doctor --json` and `test --json` retain their interfaces.
The final archive gate exercises the installed CLI and separately verifies
the compiler facts and selector components.

---

## SECTION 15: COMPLETE SYNTAX CHEATSHEET

**Status: ⚠️ Partial.** This cheatsheet reflects the *full*
language. Cross-reference §0.2 for what currently ships vs. 🔜 V4.

```
-- Variables
pilot x = value
fixed pilot x = value      -- immutable
pilot x: Type = value

-- Functions
task name(p: T) -> R { body }
task name(p: T) -> R
    body
done
task name(p: T) => expr

-- Types
num int uint tiny float float32 big word bool char void never
[T; N]  (A, B)  *T  *const T  *mut T
maybe<T>  result<T,E>  List<T>  Map<K,V>  Set<T>  Lineup<T>
Shared<T>  Weak<T>  dyn Doctrine
power<N>  prob[lo..hi]  causality<T>  mood

-- Declarations
variant Name { Case { field: T } Other }
alias Name = OtherType
fixed pilot NAME: T = const_expr

-- Values
42  3.14  "string {interp}"  true/yes/hai  false/no/iie
some(x)  nobody  ok(x)  err(x)  [1,2,3]  {"k":v}  (a,b)
[expr; N]  Variant::Case { field: value }  Variant::Fieldless

-- Control
if cond { } else { }
when x { val -> expr   _ -> expr }
for each item in list { }
repeat N times { }
repeat until cond { }
training arc until cond max N sessions { }
training arc until cond max N sessions with growth { }

-- Probability
prob[0.3] chance { }
prob_when x { >= 0.9 -> ...  _ -> ... }

-- Error handling
expr?
check val { got x -> ...  nobody -> ... }
check result val { ok(x) -> ...  err(e) -> ... }
check route val { TrueRoute -> ...  BadEnd -> ... }
val or else default

-- Closures
|x: T| => expr
|x: T| { body }
copy |x| => expr
move |x| { body }
mut |x| { body }

-- Concurrency (XM3)
xm3 { branch || branch }
xm3[timeout: 500.milliseconds] { branch || branch } fallback { }

-- Concurrency (Squadron)
sortie[callsign: "name"] { }
debrief handle
formation { name: task()  name: task() } debrief as r { }
formation first { ... } debrief as winner { }
Comms::open<T>() / Comms::buffered<T>(capacity: n)
BriefingRoom::new(val)
enter briefing x as v { }
observe briefing x as v { }
wingman Name { on msg(...) { } }

-- Operators
+  -  *  /  %  **
==  !=  <  >  <=  >=
and  or  not
&  |  ^  ~  <<  >>        -- bitwise, int only (§1.16)
|>  ?  !  ->  =>  ||
*ptr  *ptr = value  ptr.read()  ptr.write(value)
PLUS ULTRA / NAKAMA / FINAL FORM / TSUNDERE

-- Anime annotations
@protagonist  @nakige  @side_character  @experiment  @fixed_fate
@classified  @rival(other)  @season_finale  @i_know_what_im_doing("reason")

-- Anime call prefixes
knowing this will hurt, call()
sadly call()
for science, call()

-- Anime blocks
foreshadow pilot x = val
payoff x  /  payoff { x, y, z }
trust me "msg" on my honor as .level { }
direct_order [arch] (in: reg=val, out: reg=name) { asm }
deus_ex_machina "20+ word monologue" { }
isekai { } bringing back { vars }
eventually { }
eventually if cond { }

-- Causality
causality::new(val)
causality::register("timeline-name")
val.write(x)  /  val.read()  /  val.read_from(timeline)
declare val was x in timeline "name"

-- Modules
use module::{Thing}
use module::*
launch(package) task ...
launch(universe) task ...
launch task ...
launch shape ...

-- System boundaries
extern [C] { task puts(s: *const tiny) -> std::ffi::c_int }
extern [system, link="user32"] { task CreateWindowExW(...) -> *mut void }
@layout(C) shape CShape { field: std::ffi::c_int }
@repr(u32) variant CEnum { A = 1, B = 2 }

-- Route system
task f() -> route { route TrueRoute }
only on TrueRoute from result { }
```

---

## SECTION 16: SYSTEM BOUNDARIES -- FFI, ABI, AND OS INTEROP

> **🔜 V4 — entire section.** Calling-convention selection (`cdecl`,
> `stdcall`, `fastcall`, `thiscall`, `vectorcall`, `win64`, `sysv64`,
> `system`), `link="…"` library binding, `@link_name`, `@layout(C)` /
> `@layout(C, packed=N)` / `@layout(transparent)`, `@repr(uN)`,
> raw-pointer ops (`*ptr`, `.read()`, `.write(value)`, `.offset()`,
> `.cast<U>()`, `.is_null()`), `std::os` platform modules,
> error-code translation, and panic-across-extern guarantees are V4 work.
> The V4 compiler already lowers `.is_null()`, `*ptr`, `*ptr = value`,
> `.read()`, `.write(value)`, `.offset(n)`, and `.cast<U>()` through
> MIR/LLVM; allocation, freeing, and the deeper panic/OS boundary remain open.
>
> **V3.5 today (0.16.0):** the shipping compiler calls C functions in
> prebuilt shared libraries (`.so`, `.dylib`, `.dll`) on both the LLVM and
> C backends. It accepts `extern [C, link="name"] { ... }` blocks (also
> `cdecl`, `system`, the target's own `win64`/`sysv64`, `@link_name`,
> `@allow_unwinder` and `if target_os = "..."` / `if target_arch = "..."`),
> the std::ffi C aliases and raw pointers `*T` / `*const T` / `*mut T` at
> their true C width, and `load="name"` blocks that bind at run time
> (§16.7). `freak build` / `freak run` link `link=` libraries and take
> `--link=NAME` and `--lib-dir=DIR`. Inside FREAK, C integers and pointers
> are `int`, C floats are `num` and `c_bool` is `bool`; V3.5 does not gate
> calls or pointer helpers behind `trust me`, check narrowing, or support
> variadics, callbacks, `@layout(C)` shapes or other calling conventions —
> those remain V4. The legacy bare `extern task f(x: int) -> int` form
> (all-i64, runtime bridge) still works. Hangar dependencies may declare
> typed extern blocks too when their hangar.toml `[native]` table names each
> `link=`/`load=` library (`sqlite3 = "link"`); see `docs/native-ffi.md`.
> Tests: `tests/v3_ffi.py`.
> V4 accepts the bare form with the same meaning: a FREAK runtime bridge
> whose parameters are `int` or `ByteBuffer` by value and whose result is
> `int`, `ByteBuffer` or `void`, all passed as 64-bit integers with the C
> convention, callable without `trust me`. Other types are refused by name
> (declare them in an `extern [C]` block); V3.5's `freak_word_compare`
> bridge over two words lowers to V4's own word compare.

FREAK is memory-safe until you deliberately walk to the perimeter fence.
The fence is marked `extern`, `@layout(C)`, raw pointers, and `trust me`.
The compiler will open the gate. It will also write down your name.

### 16.1 FFI Safety Contract

Foreign code is outside the FREAK borrow checker. Importing a symbol is safe;
calling it is unsafe unless the imported task is wrapped by a standard-library
API that proves the contract. A call to an extern task, or through a C function
pointer, therefore stands inside a `trust me` block, at any honor level.

```
use std::ffi::{c_int, c_void}

extern [C, cdecl, link="msvcrt"] {
    task puts(s: *const tiny) -> c_int
}

task say_c_string(s: *const tiny) -> result<void, word> {
    trust me "puts expects a valid null-terminated string" on my honor as .pilot {
        pilot rc = puts(s)
        if rc < 0 { give back err("puts failed") }
    }
    give back ok(void)
}
```

FFI-safe types:

- Fixed-width C aliases from `std::ffi`: `c_int`, `c_uint`, `c_long`, `c_ulong`, `c_short`, `c_ushort`, `c_size`, `c_isize`, `c_float`, `c_double`, `c_char`, `c_uchar`, `c_bool`, `c_void`, `usize`, `isize`, `wchar`.
- Raw pointers: `*T`, `*const T`, `*mut T`.
- `void` as a return type.
- `@layout(C)` shapes whose fields are all FFI-safe.
- Fieldless `@repr(...)` variants.
- Fixed arrays `[T; N]` where `T` is FFI-safe.
- Extern function pointers: `extern [C] task(...) -> T`.
- `lend name: word` as a parameter of an extern block member (word bytes at
  a C boundary, below).

Not FFI-safe by default: `word` (in any other position), `List<T>`, `Map<K,V>`, `Set<T>`,
`Shared<T>`, `Weak<T>`, `dyn D`, closures, `maybe<T>`, `result<T,E>`,
payload variants, and any shape without an explicit layout annotation.

Yuuko note: "A FREAK `word` is not a `char*`. If you hand it to C raw,
the BETA are no longer the main threat."

Word bytes at a C boundary: a `lend` word parameter of an extern task lends C
the word's bytes for the duration of the call. It is two C parameters, the
bytes as `const char*` and then their byte length as `size_t` (the target's
C `size_t` width):

```
extern [C] {
    task count_byte(lend text: word, byte: std::ffi::c_int) -> std::ffi::c_size
}
-- C: size_t count_byte(const char *text, size_t text_len, int byte);

task main() -> int {
    pilot greeting = "hello world"
    trust me "count_byte reads text_len bytes and keeps nothing" {
        pilot ls = count_byte(lend greeting, 108)   -- 3; greeting is still ours
    }
    give back 0
}
```

Rules:

- The caller keeps the word. The call holds a shared loan, as for a FREAK
  `lend` parameter, so the word cannot be moved or rewritten while C runs;
  the loan ends when the call returns. Nothing is copied or dropped.
- The bytes are UTF-8 and are not NUL-terminated for C, and an embedded NUL
  is an ordinary byte. C must use the length and must not keep the pointer
  after the call. Use `ffi::cstring` when C needs a terminated copy.
- C must not write the bytes: `lend mut word` is not FFI-safe, and neither
  is a word passed by value, a word return, a word behind an alias, or a
  word parameter of an `@extern_callback` task or extern function pointer
  type (C would hand FREAK bytes that no word owns).

V4 implementation status: a call into C outside `trust me` is refused by name.
`std` and packages of edition `alternative-3` are exempt: `std` wraps C behind
safe tasks, and V3.5, which has no such rule, reads both. `freak audit-trust`
lists the calls. Validated target descriptors now expose signedness,
size, alignment and LLVM carriers for C int32, LP64 long64 and Windows LLP64
long32. Four header-free Clang IR/object pairs verify those layout facts and
ordinary C direct/indirect signatures. Direct extern declarations now lower
`c_int`, `c_uint`, `c_long`, `c_ulong`, `c_short`, `c_ushort`, `c_char`,
`c_uchar` and `c_bool` at the target's C width with the C ABI's sign/zero
extension; a FREAK value that does not fit the C width fails the call instead
of being truncated. Inside FREAK these aliases behave as `int`, `uint`, `tiny`
and `bool`. `@extern_callback` tasks and extern function pointer types may
spell these widths too (both call directions are checked), and a variadic
call promotes each `...` argument as C does (`bool`/`tiny` to `int`, `char` to
`unsigned int`, `float32` to `double`). C widths elsewhere (FREAK task
signatures, locals, pointees), `wchar` and variadic function pointers keep
their named fences. A `lend` word parameter of an extern declaration lowers
to its `(const char*, size_t)` pair through the declaration's shim, with
`size_t` at the target's pointer width; variadic declarations with such a
parameter, and such declarations used as task values, are still refused by
name.

### 16.2 extern Blocks and Calling Conventions

```
extern [C] {
    task strlen(s: *const tiny) -> std::ffi::c_size
}

extern [C, link="m"] {
    @link_name("sqrt")
    task c_sqrt(x: std::ffi::c_double) -> std::ffi::c_double
}

extern [system, link="user32", if target_os = "windows"] {
    task MessageBoxW(
        hwnd: *mut void,
        text: *const std::ffi::wchar,
        caption: *const std::ffi::wchar,
        flags: std::ffi::c_uint
    ) -> std::ffi::c_int
}

extern [C] {
    task printf(fmt: *const tiny, args: ...) -> std::ffi::c_int
}
```

Rules:

- `extern [C]` means C language ABI with the platform C default calling convention.
- Calling conventions may be specified as `cdecl`, `stdcall`, `fastcall`, `thiscall`, `vectorcall`, `win64`, `sysv64`, or `system`.
- `system` means "the OS API convention for this target": WinAPI on Windows, C ABI elsewhere.
- At most one calling convention may appear in an extern ABI list.
- `link="name"` names the native library. `@link_name("symbol")` overrides the symbol for one task.
- `load="name"` binds the block at run time instead of link time: each task is resolved on its first call (`dlopen`/`LoadLibrary`), searching next to the executable first and then the platform loader's normal path. A bare name becomes `libname.so`, `libname.dylib` or `name.dll`; a value with a path separator or library suffix is used as written. A missing library or symbol ends the program with a message naming it. An extern block takes at most one `link=` or `load=` option.
- `args: ...` is allowed only as the final parameter of an extern task and only for C-compatible variadic functions.
- Extern declarations do not own symbols. They describe symbols the linker must find.
- FREAK panics must not unwind across an extern call boundary or callback boundary. Catch them before returning to foreign code.

> V4 ownership status: declared extern-member return surface types and exact
> spans are stored in HIR and consumed by direct and synthetic TY signatures,
> diagnostics and editor displays. HIR v12 snapshots validate complete ordered
> extern-return owner/member facts before atomic restoration. Missing returns
> remain unknown; the existing arrow-expression recovery is explicitly gated
> by its stored HIR flag. Optional semicolon separators terminate extern-member
> facts without entering their return types or spans, including same-line members;
> nested type semicolons and quoted semicolon/bracket tokens are preserved.
> Quoted braces, arrows and keywords remain literal data during member and body
> scans; real declaration punctuation retains its recovery behavior. Callback-parameter arrow recovery outside open generic
> type syntax preserves following member boundaries after comparisons. Arrows
> inside open generic types retain conservative declaration recovery. Legacy
> nested-callback return discovery/inference can still leave the enclosing
> member's return unknown. Extern parameter
> discovery, ABI/layout validation,
> callback semantics and backend representation are not changed by this slice.

### 16.3 Memory Layout Constraints

Use `@layout(C)` for shapes that cross FFI. Without it, the compiler may
reorder, pad, niche-optimize, or otherwise improve layout like Yuuko
rearranging a lab while refusing to explain herself.

```
@layout(C)
shape Rect {
    left: std::ffi::c_long
    top: std::ffi::c_long
    right: std::ffi::c_long
    bottom: std::ffi::c_long
}

@layout(C, packed=1)
shape BitmapHeader {
    magic: [tiny; 2]
    size: std::ffi::c_uint
}

@layout(transparent)
shape WindowHandle {
    raw: *mut void
}

@repr(u32)
variant MessageKind {
    Paint = 15
    Destroy = 2
}
```

Rules:

- `@layout(C)` preserves field order and uses the target C ABI's alignment and padding.
- `@layout(C, packed=N)` lowers alignment to `N`. Misaligned field access is unsafe and may require `.read_unaligned()`.
- `@layout(transparent)` is valid only for one non-zero-sized field plus zero-sized marker fields.
- `@repr(u8|u16|u32|u64|i8|i16|i32|i64)` fixes the discriminant size for fieldless variants.
- Payload variants are not FFI-safe unless wrapped in an explicit `@layout(C)` tagged shape.
- `int`, `uint`, and `bool` are FREAK types, not promises about C's `int`, `unsigned`, or `_Bool`. Use `std::ffi` aliases at the boundary.

### 16.4 Raw Pointer Dereferencing

Raw pointers are inert outside `trust me`. You may store them, compare
them, pass them through FFI, and check for null safely. Dereferencing,
pointer arithmetic, allocation, and freeing require a `trust me` block.

```
trust me "read OS message" on my honor as .ace {
    pilot msg: Message = *msg_ptr       -- read
    *msg_ptr = next_msg                 -- write, requires *mut Message

    pilot x = msg_ptr.read()
    msg_ptr.write(next_msg)

    pilot third = msg_ptr.offset(2).read()
    pilot bytes = msg_ptr.cast<tiny>()
}
```

Rules:

- `*ptr` reads the pointee. It requires `ptr: *T` or `ptr: *mut T`.
- `*ptr = value` writes the pointee. It requires `ptr: *mut T`.
- `ptr.read()` and `ptr.write(value)` are method forms of the same operations and obey the same trust/honor gates.
- `ptr.offset(n)` moves by `n * size_of<T>()` bytes, keeps type `*T` or `*mut T`, and requires `.ace` honor or higher.
- `ptr.cast<U>()` changes pointer type without changing address, preserves `*const` / `*mut`, and requires `.ace` honor or higher.
- `ptr.is_null()` checks for null. Dereferencing null is immediate undefined behavior.
- Reading uninitialized memory is undefined behavior unless using a type that explicitly allows it.
- `free(ptr)` must receive a pointer returned by `alloc` and must be called exactly once.
- Creating a `lend T` from a raw pointer requires proving the referent outlives the borrow. The compiler accepts that proof only inside `trust me` at `.ace` or higher.
- `ptr.read_unaligned()` reads the pointee without assuming its alignment (packed layouts, section 16.3) and requires `.ace` honor or higher.
- `alloc(bytes)` initializes a `*mut T` binding with zeroed memory; `free(ptr)` takes a `*mut T`. A negative size panics. `alloc(0)` gives back a unique non-null pointer that still needs `free`.

Honor matrix. Every raw-memory operation needs the rank in this table or
higher; an operation outside `trust me` is refused by name, and a block
without an honor clause counts as `.cadet`. The innermost block's honor
governs.

| Operation | Rank |
|-----------|------|
| store, compare, pass a raw pointer; `ptr.is_null()`; `null<T>()`; `size_of<T>()`; `align_of<T>()` | none (no `trust me`) |
| calling an `extern` task or a C function pointer (16.1); `*ptr`, `ptr.read()` | `.cadet` |
| `*ptr = value`, `ptr.write(value)`, `alloc(bytes)`, `free(ptr)`, `zeroed<T>()` | `.pilot` |
| `ptr.offset(n)`, `ptr.cast<U>()`, `ptr.read_unaligned()`, `copy_nonoverlapping<T>(...)`, `lend *ptr` | `.ace` |
| `direct_order [arch] { ... }` | `.commander` |
| everything above | `.humanity` (listed by `freak audit-trust`) |

> **V4 status:** every row is checked. V4 lowers all of it natively except
> `copy_nonoverlapping`, `lend *ptr`, and `direct_order`, which pass the
> rank check and are then refused as not yet supported.

### 16.5 OS Modules and Callbacks

The standard library exposes platform modules under `std::os`.

```
use[target_os="windows"] std::os::windows::{Hwnd, WndProc}
use[target_os="macos"] std::os::macos::{NsWindow, ObjcId}
use[target_os="linux"] std::os::linux::{XDisplay, XWindow}
```

Rules:

- Platform imports are conditionally resolved by target triple.
- Public cross-platform libraries should hide OS handles behind `@layout(transparent)` newtypes or safe shapes.
- OS callbacks must use an extern function type:
  `extern [system] task(hwnd: Hwnd, msg: c_uint, w: std::ffi::usize, l: std::ffi::isize) -> std::ffi::isize`.
- A FREAK task may be exposed as an FFI callback by annotating it
  `@extern_callback("C")` or `@extern_callback("system")` (or any supported
  calling convention). The compiler synthesizes a panic-abort trampoline that
  takes the foreign ABI, tail-calls the FREAK body, and is the symbol
  delivered when a bare reference to the task is passed into a matching
  `extern [ABI] task(...) -> T` slot. The annotated task's parameter and
  return types must already be FFI-safe; the compiler rejects the annotation
  with the same diagnostics it raises for extern signatures.

  ```
  @extern_callback("C")
  task on_tick(seed: std::ffi::c_int) -> std::ffi::c_int {
      give back seed + 1
  }

  extern [C] {
      task install(cb: extern [C] task(seed: std::ffi::c_int) -> std::ffi::c_int) -> std::ffi::c_int
  }

  task wire() -> std::ffi::c_int {
      pilot id: std::ffi::c_int
      trust me "install keeps on_tick, which lives as long as the program" {
          id = install(on_tick)    -- on_tick coerces to extern [C] task(...)
      }
      give back id
  }
  ```

- `freak build --shared` builds a shared library (`.so` on Linux, DLL on
  Windows). It exports each `launch`ed `@extern_callback` task of the built
  file under the task's own name, with the ABI the annotation names. No other
  FREAK task is visible, no `task main` is needed, and root values are set
  when the library is loaded.
- A callback must catch FREAK panics before returning to the OS. If a panic reaches a foreign callback boundary, the process aborts.
- The compiler emits a warning when an `extern` block declares a known stack-unwinder import — `setjmp`/`_setjmp`/`sigsetjmp`/`__sigsetjmp`, `longjmp`/`_longjmp`/`siglongjmp`, the Itanium `_Unwind_*` and `__cxa_*` primitives, or the Windows `RaiseException` — detected either by the member name or by an `@link_name("...")` override. These primitives can transfer control past FREAK destructors and the `@extern_callback` panic-boundary contract. Wrap them in a C shim that converts the non-local jump into an integer error code and expose only a `result<T, E>`-returning safe wrapper. Low-level code that genuinely needs these primitives (kernel modules, JIT trampolines, coroutine engines) may opt out of the warning with `@allow_unwinder` on the individual extern member or on the entire extern block.
- OS handles are resources. Wrap them in shapes with explicit `drop` behavior or standard-library RAII wrappers.

### 16.6 Boundary Wrappers

Public APIs should translate system failure into FREAK error types:

```
task create_window(title: word) -> result<Window, OsError>
task read_file(path: word) -> result<word, FsError>
task socket_connect(addr: Address) -> result<TcpSocket, NetError>
```

Rules:

- C integer error codes become `result<T, OsError>`, not magic numbers.
- `errno`, `GetLastError`, and platform-specific diagnostics must be captured before any other foreign call can overwrite them.
- Safe wrappers must document ownership of every pointer and handle: borrowed, transferred, retained, or released by callee.
- If ownership is ambiguous, the wrapper is unsafe. Sagiri's review comment: "Ambiguous command structure. Rejected."


### 16.7 Run-time Loading and std::ffi Helpers

```
use std::ffi

extern [C, load="greet"] {          -- greet.dll / libgreet.so / libgreet.dylib
    task greet_shout(s: *mut c_char) -> c_int
}

task main() -> void {
    pilot text = ffi::cstring("freak")    -- malloc'd NUL-terminated copy
    greet_shout(text)
    say ffi::from_cstring(text)           -- "FREAK", copied back into a word
    ffi::free(text)
}
```

`std::ffi` provides the boundary helpers. Addresses are plain FREAK `int`
values.

- `ffi::cstring(w) -> int` copies a word into new C memory; release it with `ffi::free`.
- `ffi::from_cstring(p) -> word` copies a NUL-terminated C string (a null pointer reads as `""`).
- `ffi::alloc(size) -> int` returns zeroed memory; `ffi::free(p)` releases memory from `alloc` or `cstring`.
- `ffi::read_i8` / `read_u8` / `read_i16` / `read_u16` / `read_i32` / `read_u32` / `read_i64` / `read_f32` / `read_f64` (`p`) and the matching `ffi::write_*(p, value)` access memory at an address.
- `ffi::open(name) -> int` loads a library by the same search rules as `load=` (0 on failure), `ffi::symbol(lib, name) -> int` returns a symbol's address (0 if missing), `ffi::close(lib)` unloads it and `ffi::last_error() -> word` explains the last failure.

Rules:

- Memory from `ffi::cstring` and `ffi::alloc` belongs to the caller until passed to `ffi::free` or handed to a C function that documents taking ownership.
- Pointers returned by C follow that function's own ownership contract. A borrowed pointer (such as a static string) stays owned by the C library, so copy what you need with `ffi::from_cstring` or `ffi::read_*`. A pointer the function hands to the caller (such as the result of `strdup`) must be released the way that library documents, for example by passing it to the library's own free function, or to `ffi::free` when it came from the C `malloc`.
- In V4 these helpers move behind `trust me` with the raw-pointer operations of §16.4.
---

## SECTION 17: COMPILER INTERNALS AND IDE PARSER SUPPORT

> **🔜 V4 — entire section.** The IDE-grade compiler — panic
> infrastructure (PanicInfo, controlled unwinding, `panic=abort` mode,
> `std::panic::catch`), tolerant parsing with `ErrorNode` /
> `IncompleteNode`, AST node-id stability across edits, incremental
> parsing, deterministic diagnostics, autocomplete on incomplete code,
> and the IDE-mode "compiler panic becomes diagnostic" guarantee — all
> ships with V4. Today the v1 Python parser aborts on the first error
> and the V3 self-hosting parser has limited recovery. Sortie IDE
> integration depends on this section landing.
>
> V4 today: a panic ends the whole process and does not unwind (maintainer
> decision, 2026-10-22): exit 101 by default, SIGABRT under `--panic abort`. No `eventually` body or destructor runs,
> and `std::panic::catch` does not exist yet. The rules in §17.1 are the
> destination.

Sortie, the language server, and the self-hosting compiler must survive
half-written code. A pilot who crashes because someone typed `task f(`
does not get assigned to the IDE team.

### 17.1 Panic Semantics

`panic(msg: word) -> never` stops normal control flow.

```
task impossible() -> int {
    panic("this route should not exist")
}

pilot parsed = std::panic::catch(|| => parse_file(path))
when parsed {
    ok(ast) -> use_ast(ast)
    err(p) -> report_panic(p.message, p.stack)
}
```

Rules:

- A panic creates `PanicInfo { message, location, stack, payload }`.
- Default behavior is unwinding within the current sortie: run `eventually` blocks, run destructors, release borrows, then leave the sortie as panicked.
- `panic=abort` build mode skips unwinding and aborts the whole process after printing diagnostics.
- `std::panic::catch(f)` catches panics from `f` in the current sortie and returns `result<T, PanicInfo>`.
- A child sortie panic is contained by the sortie boundary. APIs may expose it as `result<T, PanicInfo>`; plain `debrief handle` re-panics in the waiting sortie to preserve simple structured-concurrency semantics.
- Panics cannot cross FFI calls, OS callbacks, or C++ exception boundaries. Catch before crossing or abort.
- `panic` is for violated invariants. Recoverable OS, parse, network, and user-input failures use `result`.

### 17.2 Tolerant AST Nodes

Strict compiler mode may reject invalid source. IDE mode must return a
tree even when the file is actively on fire.

```
ErrorNode {
    span,
    message,
    expected: ["identifier", "}", "done"],
    found: token,
    recovered_children
}

IncompleteNode {
    span,
    construct: "task",
    expected: [")", "->", "{"],
    partial
}
```

Rules:

- The parser must never throw an uncaught panic for malformed source.
- `ErrorNode` represents tokens that are present but invalid.
- `IncompleteNode` represents a construct that began correctly but is missing required trailing syntax.
- Both nodes preserve source spans and trivia so formatting, highlighting, and autocomplete remain stable.
- The type checker assigns them `error` type and suppresses duplicate cascading errors nearby.
- Codegen is forbidden if any reachable `ErrorNode`, `IncompleteNode`, or `error` type remains.
- Tree-sitter and the self-hosting parser should use the same recovery boundaries: newline, `}`, `done`, `,`, `->`, and top-level declaration starts.

### 17.3 Base AST and Type Model

Every AST node used by compiler or IDE tooling must carry:

- `node_id`: stable within one parse.
- `span`: byte offsets plus line/column for diagnostics.
- `kind`: concrete node kind.
- `annotations`: annotation list, possibly empty.
- `visibility`: for declarations.
- `parent`: optional parent id for IDE navigation.

The canonical type model contains:

```
Primitive(name)
Never
ErrorType
ShapeType(name, args)
VariantType(name, args)
AliasType(name, args, target)
GenericParam(name, bounds)
TupleType(items)
FixedArrayType(element, length)
ListType(element)
MapType(key, value)
FunctionType(params, ret, abi)
DoctrineType(name, args)
DynType(doctrine)
BorrowType(inner, mutability, lifetime)
RawPointerType(inner, mutability)
SharedType(inner)
WeakType(inner)
```

Rules:

- `AliasType` may appear in diagnostics and IDE hover, but type equality expands to its target.
- `Never` coerces to any expected type and has no values.
- `ErrorType` unifies with any type only to continue analysis; it must not reach codegen.
- Type identity for shapes, variants, and doctrines is nominal and includes the defining package and module.
- Type identity for aliases is structural after expansion.
- Naming an alias in `impl D for Alias` does not create a separate doctrine impl slot. V4 rejects doctrine impls whose target resolves to an alias; use a one-field `shape` when nominal distinction is required.

### 17.4 Module Resolution Edge Cases

Resolution happens in phases:

1. Discover package roots from `hangar.toml`.
2. Discover module files and directories.
3. Parse declaration headers for `shape`, `variant`, `doctrine`, `alias`, `task`, and root `fixed pilot`.
4. Resolve imports and visibility.
5. Expand aliases and check type-level cycles.
6. Type-check bodies and constant initializers.
7. Run borrow checking and anime-layer audits.

Cyclic imports:

- Module import cycles are allowed for declarations. (V4 loads each module
  file once, so a cycle ends where it began. V3.5's package binder still
  rejects source module import cycles.)
- Alias cycles are compile errors unless broken by a nominal type boundary. `alias A = B; alias B = A` is rejected.
- Direct recursive shapes or variants are rejected unless recursion goes through indirection.
- Constant evaluation cycles are compile errors.
- Runtime module initialization cycles are forbidden. Root scope may contain declarations and constants only, not arbitrary executable statements.
  The standard library's own modules are the one exception (see 1.14): in
  V4 they keep the V3.5 root scope (root `pilot mut` state and root
  statements, run once before `main`) whatever the entry's mode; user
  modules and packages follow this rule. The entry file of a `script`
  root mode build is the other exception (see 1.14): its root statements
  are the program.

Namespace collisions:

- FREAK has separate namespaces for modules, types, values, and annotations.
- `shape`, `variant`, `doctrine`, and `alias` names share the type namespace.
- `task`, root `fixed pilot`, local `pilot`, and imported functions share the value namespace.
- Variant case constructors are accessed through the variant type namespace unless explicitly imported.
- A local declaration shadows an imported name only in an inner scope.
- Two explicit imports with the same final name in the same namespace are compile errors unless one is aliased.
- Two glob imports may collide silently until the name is used; use then becomes an ambiguity error.
- `launch use` re-exports a name and participates in collision checks as if declared locally.

### 17.5 Visibility Scoping

Visibility has three levels:

```
task private_helper() { ... }              -- module-private
launch(package) task parse_header() { ... } -- package-private
launch task compile() { ... }              -- universe-public
launch(universe) shape AstNode { ... }      -- explicit universe-public
```

Rules:

- No modifier means visible only inside the declaring module.
- `launch(package)` means visible to every module in the same Hangar unit, but invisible to dependent packages.
- `launch` and `launch(universe)` are equivalent. They export the item as public API to dependent packages.
- Public APIs may not expose private or package-private types in parameter, return, field, or variant payload positions.
- Package-private APIs may not expose module-private types outside their declaring module.
- `launch use` re-exports with the visibility written on the re-export, never with greater visibility than the original item.
- IDEs should display package-private symbols inside the workspace and hide them from external dependency completion unless explicitly requested.

### 17.6 IDE Robustness Requirements

Language servers, formatters, and refactoring tools must follow the same
combat rule as a TSF squad: lose one sensor, not the whole formation.

- Parsing must be cancellable and restartable by file.
- Diagnostics must be deterministic for the same source text and package graph.
- Incremental parsing must preserve node ids when text outside a node changes.
- Name resolution must produce partial symbol tables even with `ErrorNode`s.
- Autocomplete must work inside incomplete declarations, argument lists, `when` arms, and import paths.
- Formatter tools must not delete unknown annotations or trivia attached to error nodes.
- A compiler panic in IDE mode is reported as a tool bug diagnostic and must not crash the editor process.

Compiler voice (Mana): "Bad code is input. Crashing is behavior. Fix the behavior."

---

## END OF FREAK FULL BIBLE

This document supersedes freak-lite-bible.md for full compiler implementation.
For FREAK Lite (Python → C transpiler) use freak-lite-bible.md —
it is a strict subset of this document.

The full compiler is written in FREAK itself.
When FREAK compiles this compiler, the language is complete.
Until then: build, iterate, ship.

諦めるな。コードを書け。
Don't give up. Write the code.
