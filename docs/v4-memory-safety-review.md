# Review: memory safety claims for generated code

Release checklist tier 8: "Security review of generated-code memory safety
claims before the README says 'memory safe'". This document is that review. It
lists every place the project claims memory safety, maps each claim to the
mechanism and tests behind it in V4, and lists the holes. It ends with
recommended wording. The row stays open until the maintainer (TeRiRi) signs
off.

Checked at `main` `6d4c065e` (2026-12-05), Linux x86_64, Clang 18. Every repro
below was built with `python3 src/compiler/v4/tools/build_v4.py X.fk -o X` and run
there.

## Verdict

**V4 is not yet memory safe as a whole, and the shipping compiler is less so.**

- V4's checker (Meiya) and runtime checks cover the safe language well: 451
  safety cases at the time of the review, 0 failures, and generated-code
  sanitizer gates in CI. The review found memory errors that every V4 stage
  accepted (a dangling loan, a double transfer, loans and moves hidden by a
  shadowed name, and two ways to free a list under a live loan); Meiya now
  refuses all of them (3.1). No accepted memory error is known today, but some
  forms are still stopped only by a codegen fence (3.2).
- `extern` calls are not gated behind `trust me` in V4, although bible 16.1
  says calling a foreign symbol is unsafe.
- `freak build` (V3.5, what users run today) checks ownership only behind
  `--strict-borrow`, and then only mutability and single-owner moves. Its
  default is "leak-everything". The claim reads as a property of the language
  people install; for that compiler it is not true.

Recommendation: do not say "memory safe" unqualified until the "Before the
claim" list at the end is closed. Use the wording in "Recommended README
wording" now.

## 1. Where the claim is made

| Where | Text | Compiler a reader would use |
|---|---|---|
| `README.md` "Memory Safety (Phase 1)" | Phase-1 borrow checker behind `--strict-borrow`; default is leak-everything; full rules are V4 work | V3.5. Accurate today; it does not say "memory safe" |
| `freak-full-bible.md` §4 (line "The borrow checker enforces memory safety without a garbage collector.") | Unqualified, describes the full language | Language spec; §0.2 marks §4 "⚠️ Partial" |
| `freak-full-bible.md` §16 ("FREAK is memory-safe until you deliberately walk to the perimeter fence. The fence is marked `extern`, `@layout(C)`, raw pointers, and `trust me`.") | Unqualified, names the escape hatches | Language spec |
| `src/cli/main.fk` (`freak about`) | Until 0.16.1: "FREAK is a compiled, statically typed, memory-safe systems language." Since 0.16.2: "... systems language with ownership.", no claim | Printed by the shipping V3.5 CLI |
| `packaging/winget/manifests/.../FREAK.freak.locale.en-US.yaml`, every version 0.13.1 to 0.16.0 | "A compiled, statically-typed, memory-safe systems programming language" (`ShortDescription` and `Description`) | Installs V3.5 |
| `AGENTS.md`, `CLAUDE.md` (project description) | "memory-safe systems language" | Contributor and agent docs |
| freaklang.dev (site bundle checked 2026-12-05) | Hero line in every locale: "a compiled, statically-typed, memory-safe systems language"; feature card "Borrow Checked" says `--strict-borrow` today and full `lend` / lifetimes / `Shared<T>` with V4 | Installs V3.5. The site source is not in this repository |

The GitHub repository description does not claim memory safety. Homebrew and
Scoop manifests, the install scripts and the editor extensions do not either.

## 2. What backs the claim in V4

### Mechanisms

| Property | V4 mechanism | Where it is enforced |
|---|---|---|
| Single ownership, no use after move | Meiya (`freak_borrowck`) move analysis over MIR, including partial moves, branch/loop joins and closure captures | Compile time |
| No aliasing of a mutable loan, loans do not outlive their source | Meiya loan facts: `lend` / `lend mut`, last-use (non-lexical) expiry, returned loans with named and elided lifetimes, outlives bounds | Compile time |
| Every owned value dropped once | Drop placement from MIR (`v4_mir_drop_plan_*`, static and conditional drop flags) read by codegen through the transform accessors; owned words are freed | Compile time, plus a runtime guard: every word operation checks that its storage is live owned storage and aborts if not |
| Index in range | Bounds checks on fixed arrays, lists, `char_at` / `substring` | Runtime, `PANIC: index i out of bounds (len n)`, exit 101 |
| No silent integer wrap | Checked `+ - * /`, division by zero, checked `.to_int` / `.to_uint` / `.to_tiny` / `.to_num`, shift counts masked to six bits | Runtime trap |
| No null | `maybe` / `result` never unwrap implicitly; `when` / `check` exhaustiveness | Compile time |
| Unsafe operations are fenced | Raw pointer read / write / deref / offset / cast / alloc / free only inside `trust me`, gated by honor level (bible §16.4) | Compile time |
| Foreign signatures are FFI safe | `extern` parameter and return types, `@layout(C)`, `@repr`, callbacks, `lend word` parameters | Compile time |
| Shared ownership | `Shared<T>` / `Weak<T>` / `SharedMut<T>` as counted boxes with runtime borrow state | Compile time and runtime |
| Unsupported forms fail closed | Codegen refuses any rvalue or plan it cannot lower by name (`native ... not yet supported`) | Compile time |

### Evidence

**Safety corpus** (`tests/v4_safety`, run in V4 CI on every PR). Run for this
review with the cached compiler:

```
python3 -u tests/v4_safety/run_safety.py --compiler build/v4_smoke/v35_seed/freak_v4_compiler/freak_v4_compiler
V4 safety: cases=451 pass=435 known=16 fail=0 xpass=0 elapsed=10.0s known-issues=#245,#248,#249,#250,#251
```

| Area | Cases | Pass | Known (issue) |
|---|---|---|---|
| `borrowck_moves` | 49 | 49 | |
| `borrowck_lends` | 61 | 61 | |
| `borrowck_lifetimes` | 28 | 28 | |
| `borrowck_closures` | 32 | 31 | 1 (#248) |
| `bounds` | 23 | 21 | 2 (#249, #250) |
| `numeric` | 26 | 22 | 4 (#249, #250) |
| `init` | 5 | 2 | 3 (#245) |
| `option_result` | 39 | 39 | |
| `exhaustiveness` | 13 | 13 | |
| `unsafe` | 48 | 48 | |
| `ffi` | 23 | 23 | |
| `shared` | 24 | 24 | |
| `dyn` | 37 | 37 | |
| `mutability` | 8 | 8 | |
| `types` | 26 | 26 | |
| `diagnostics` | 9 | 3 | 6 (#251, wording only) |
| **Total** | **451** | **435** | **16** |

A known case states the correct behaviour for an open bug; if it starts
passing, the run fails (XPASS) so the fix removes the marker. The open PRs of
the Replaces V3 line add more (#414: 5 numeric cases, #416: 19 module cases).

**Generated-code sanitizer and ownership gates** (`.github/workflows/v4-ci.yml`,
18 steps named "sanitizer"). Generated programs and the C runtime helpers they
call are built with `-fsanitize=address,undefined` (some add
`float-cast-overflow`) and run, among them: owned words
(`tests/v4_owned_word_codegen.py`), word bounds and receiver lifetimes
(`tests/v4_word_bounds_codegen.py`), Unicode lowercase, closed scalar sums,
training caps, typed OS entry, panic abort, the filesystem read bridge, the
private compiler arrays and the checked integer helpers. The owned-word gate
also runs every program with both runtime ownership audits
(`FREAK_RUNTIME_OWNERSHIP_AUDIT`, `FREAK_C_RUNTIME_OWNERSHIP_AUDIT`) and
requires exact output and zero live owners at exit.

**Valgrind** is not a CI gate. The lane rules ask every new example program to
be run under valgrind once by hand (exact output, clean); that is review
practice, not a regression gate.

**V3.5 (shipping)**: runtime bounds and overflow checks, AddressSanitizer runs
of the array runtime (`tests/v3_array_runtime.py --sanitize`), the array and
list torture tests, and LeakSanitizer on word replacement. No borrow checking
unless `--strict-borrow`.

## 3. Holes

### 3.1 Accepted by every V4 stage, wrong at run time (soundness)

Each repro below reports `v4-diagnostics lex=0 parse=0 hir=0 resolve=0 ty=0
mir=0 borrowck=0 codegen=0` on `6d4c065e` and produces a native binary.

**#324 (P1): a `lend mut` rebound to a block-local value outlives the block. Fixed.**

```fk
task main() -> int {
    pilot mut a = (10, 3)
    pilot mut r = lend mut a
    if true {
        pilot mut tmp = (20, 1)
        r = lend mut tmp
    }
    say r.0
    give back 0
}
```

Printed `20`: a read of `tmp` after its scope ended. Nothing detected it at run
time; the stack slot is still in the frame. With word fields (the issue's
repro) the runtime word guard aborted: `FREAK: V4 word panic: word value is not
live owned storage`, exit 134. This is a use after scope in generated code, the
exact class the claim excludes. Meiya now ends a loan with the block that
declared its source and refuses any later use, whether the loan left through a
second holder, a call, a tuple, a closure, or the next pass of a loop.
Evidence: the `block_loan_*` cases in `tests/v4_safety/cases/borrowck_lifetimes`
and `lend_slot_scope_escape`.

**Shadowed names hid loans and moves. Fixed.**

Meiya compares paths as text. An inner binding that reused a name on every path
looked like a write to the outer one, so the outer one's loans and moves were
forgotten:

```fk
shape Note { text: word }

task main() -> int {
    pilot n = Note { text: "hi" }
    pilot taken = n
    if taken.text == "hi" {
        pilot n = 1
        say n
    } else {
        pilot n = 2
        say n
    }
    say n.text
    give back 0
}
```

Using `n` after it moved was accepted, and so was writing or moving a lent value
and the #324 pattern above. Words and lists already had a path per binding; in a
body where locals share a name every type now has one. Evidence: the
`shadowed_*` cases and `block_loan_hidden_by_shadow`.

**#270 (P1): one word-holding shape passed to two owned parameters. Fixed.**

```fk
shape Note { text: word }

task consume(a: Note, b: Note) -> int {
    give back 0
}

task main() -> int {
    pilot n = Note { text: "hi" }
    say consume(n, n)
    give back 0
}
```

Both parameters drop the same word. The runtime guard turns the double free
into an abort (`word value is not live owned storage`, exit 134). The same
double transfer of a `List<T>` was refused; shapes and other aggregates with
owned leaves were not. Meiya now refuses any use of a value after the statement
itself moved it (`n was moved earlier in statement 1, which then uses n
again`): two arguments, two operands, two interpolations, a by-value `self`
called twice, or a field read after the whole value is taken. Generic bodies
are checked per instance. Evidence: the `statement_*` cases in
`tests/v4_safety/cases/borrowck_moves`.

**Two ways to free a list under a live loan. Fixed.**

```fk
shape Crew { ids: List<int> }

task see(lend n: int) -> int { give back n + 0 }

task main() -> int {
    pilot z = 5
    pilot mut b = Crew { ids: [1] }
    pilot mut p = lend z
    repeat 2 times {
        b.ids = [3]
        say see(p)
        p = lend b.ids[0]
    }
    give back 0
}
```

The second pass replaces `b.ids` while `p` still points into it, and the read
after that is a use after free (valgrind: invalid read; no runtime check sees
it). Meiya only compared a write with loans taken before it in the block; a
write in a loop now meets the loans of the pass before. The same read was
reachable by writing through a `lend mut` local after it had moved to another
holder (`pilot mut p = q`, then `q.ids = [..]`), which is now a use after move.
Evidence: `loop_rewrite_*` and `moved_loan_*` in
`tests/v4_safety/cases/borrowck_lends`.

The runtime word guard is why the word cases above stopped instead of
corrupting the heap. It is
defense in depth, not a proof: it covers owned words only, and #324 and the
list cases were dangling reads it cannot see.

### 3.2 Caught only by a codegen fence

The checker accepts these; codegen refuses them by name today, so no binary is
produced. Each becomes a soundness hole as soon as codegen learns the form.
Removing any of these fences must come with the checker fix.

- **#245 (P1)** reading an uninitialized local (`pilot a: int` then `give back
  a`) passes TY, MIR and Meiya; codegen stops with `native rvalue not yet
  supported: Unknown`. `freak check` and the language server accept it.
- **#248 (P2)** `||` zero-parameter closures lower to `Unknown` and skip
  capture checks.
- **#326 (P2)** a loan pushed into `List<(lend mut Ship, int)>` gets no
  diagnostic; Meiya marks the body `blocked` silently, and the codegen fence
  `native aggregate lend slots are not yet supported` hides it.
- **#274 (P1)** is fixed: control flow inside index operands, map keys, literal
  fields and store targets runs in source order
  (`option_result/list_index_short_circuit_run`,
  `option_result/list_index_question_run`). It used to run short-circuits
  eagerly, then was fenced.

### 3.3 Miscompiles that are not memory errors

- **#299 (P1)** is fixed: `and` / `or` in shape and route constructor fields
  skip the right side (`option_result/literal_field_short_circuit_run`). They
  used to evaluate both.
- **#249 (P2)** out-of-range literals and fractional indexes pass the
  frontend and are refused only by the native backend.
- **#250 (P2)** runtime safety failures use three exit paths (panic exit 101,
  trap exit 1, word abort 134). Not unsafe, but a supervisor cannot tell a
  safety stop from a normal failure by status alone.

### 3.4 By design: the perimeter fence

- **`trust me` and raw pointers.** Gated by honor level and covered by 48
  `unsafe` cases. Code inside is unchecked by definition; `freak audit-trust`
  lists the blocks.
- **FFI calls are not gated.** Bible 16.1: "Importing a symbol is safe; calling
  it is unsafe unless the imported task is wrapped by a standard-library API
  that proves the contract." V4 accepts a call outside `trust me`:

  ```fk
  extern [C] {
      task abs(v: std::ffi::c_int) -> std::ffi::c_int
  }

  task main() {
      say abs(0 - 42)
  }
  ```

  builds and prints `42`. Only the signature types are checked. The bible's own
  `count_byte` example in 16.1 also calls an extern outside `trust me`, so the
  spec contradicts itself. **Maintainer decision:** gate extern calls behind
  `trust me` (as 16.1 says), or amend 16.1 to say a signature of FFI-safe types
  is the whole contract and the foreign code is trusted. V3.5 gates neither
  calls nor its pointer helpers (bible 16, V3.5 note).
- **Foreign code** is outside the checker in every design; a C library can
  corrupt memory regardless.

### 3.5 Not claimed, and should not be

- **Leaks.** Memory safety does not promise freedom from leaks. V3.5's default
  is leak-everything; V4 frees owned words and checks zero live owners in its
  gates, but general arena reclamation is V4 work (bible §0.2 §4).
- **Data races.** V4 has no threads. V3.5's `oni` runs green tasks on one OS
  thread. `Send` / `Sync` are V4 work. A "no data races" claim has nothing to
  rest on yet.
- **Stack overflow** from deep recursion: no V4 gate or safety case tests it,
  and this review did not check it. V3.5 `oni` stacks name their overflows
  (#398).

### 3.6 Coverage gaps in the gates

- Valgrind is manual (section 2).
- The sanitizer gates cover selected generated programs and runtime helpers;
  the safety corpus itself runs its `run` cases without sanitizers.
- V3.5 `--strict-borrow` is opt-in and not run over `std/` (which is not
  BC-clean), so the shipping compiler's checker covers user code only when
  asked.

## 4. Recommended README wording

Until the list below closes, for the README tagline, `freak help`, the WinGet
description and the website hero:

> FREAK is a compiled, statically typed systems language with checked
> arithmetic, bounds-checked indexing and no null. The V4 compiler adds an
> ownership and borrow checker (Meiya); memory safety is its goal, and the
> [safety review](docs/v4-memory-safety-review.md) lists what is proven and
> what is still open.

For the README "Memory Safety" section, keep the Phase 1 text for V3.5 and add:

> The V4 compiler checks ownership, loans and lifetimes on every build (not
> behind a flag), checks bounds and integer overflow at run time, and fences
> raw pointers behind `trust me`. Its safety corpus is 451 programs. It is not
> yet a guarantee: open soundness issues are listed in
> [docs/v4-memory-safety-review.md](docs/v4-memory-safety-review.md).

This review changes no claim text itself; the wording above is for the
maintainer to apply (README, `src/cli/main.fk`, the next WinGet manifest, the
site).

## 5. Before the claim

The README can say "memory safe" (meaning: safe code, outside `trust me` and
`extern`, cannot cause use after free, double free, out-of-bounds access, or
reads of uninitialized or dead memory) when all of these hold:

1. #324 and #270 fixed in Meiya, with safety cases. Done.
2. #245 fixed in the checker (definite initialization), not only fenced at
   codegen; same for #248 and #326.
3. Extern calls gated behind `trust me` (3.4; decided by TeRiRi, 2026-12-24),
   and the bible made consistent.
4. V4 is the compiler `freak build` runs by default (the Replaces V3 line), or
   the claim is scoped to V4 in words.
5. The safety corpus has no known case in the `borrowck_*`, `init` and
   `bounds` areas except wording (#251).
6. Optional but cheap: a CI job that runs the safety corpus's `run` cases with
   `-fsanitize=address,undefined` or valgrind.

Sign-off: TeRiRi. Decided 2026-12-24: the fixes come first, then the claim.
