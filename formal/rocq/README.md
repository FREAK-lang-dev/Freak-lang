# Kernel FREAK in Rocq

Machine-checked proofs that FREAK's ownership and borrow rules (bible §4)
do what they promise, and a proven checker that runs beside V4's borrow
checker (Meiya) to find where the two disagree. Slices 1 to 3 of the plan
in the [scoping doc](https://claude.ai/artifact/LEgi7vLGmHeXtNoW7M3rVA).

**Headline result:** `kernel_sound` (in `theories/Soundness.v`). If every
task of a program passes the rules, running the program never goes wrong,
however long it runs. "Wrong" covers:

- reading, lending or moving a value after it was moved;
- writing a `fixed pilot` or writing through a `lend`;
- moving out of a `lend` or `lend mut` parameter;
- entering a task whose `lend mut` (or owned) slot is also reachable
  through another of its parameters, which is an aliased mutable lend;
- reading or writing through a loan held in a local after what it borrows
  was moved, ended, or went out of scope (a dangling loan);
- writing through a `lend mut` local after the loan was moved on;
- any type mismatch.

The proofs use no axioms and contain no `Admitted`. `make check` enforces
both.

## Build

```sh
sudo apt-get install coq      # Ubuntu 24.04 ships Coq 8.18
make -C formal/rocq check     # about 12 seconds
```

The files use only the standard library and build on Coq 8.18 and Rocq 9.
CI runs `make check` in the "Rocq proofs" workflow whenever `formal/`
changes.

## What is modelled

Kernel FREAK is the part of V4 that ownership is about:

| FREAK | Kernel FREAK (`theories/Syntax.v`) |
| --- | --- |
| `int`, `bool` (Copy), `word` (Move) | `TInt`, `TBool`, `TWord`, `is_copy` |
| `pilot x = e`, `fixed pilot x = e` | `SLet Mut`, `SLet Fixed` |
| `x = e` | `SAssign` |
| `if` / `else`, `while` | `SIf`, `SWhile` |
| `task f(a: T, lend b: T, lend mut c: T) -> T { ...; give back e }` | `task` with `ByVal` / `Lend` / `LendMut` params, body, return expression; a by-value parameter is owned and writable, like a plain `pilot` |
| `f(x, lend y, lend mut z)` | `ECall` with `AVal`, `ALend`, `ALendMut` |
| `w.length` | `ELen` (reads a word without moving it) |
| `pilot r = lend x`, `pilot r = lend mut x` | `SLetRef` with `RLend` / `RLendMut`: the loan is a value (`VRef`) of type `TRef` |
| `pilot q = r` | `SLetRef` with `RVar`: copies a shared loan, moves a `lend mut` one |
| `r = lend y` | `SSetRef`: the old loan ends, the new one starts |
| reads and writes through `r` | `EDeref`, `ELen` through a loan, `SStore` (write through a `lend mut` loan), lending `r` to a task lends what it points at |
| a loan's last use (NLL) | `SEnd r`, placed by the translator after the last use |
| a block's locals die at its `}` | the interpreter kills every slot an `if` arm or loop pass made (`kill_from`), so a loan that outlives its target reads a dead slot |

Shadowing (`pilot x` again) is renamed away by the translator, so the
kernel itself forbids it. Tasks still take and return no loans: returned
loans and lifetimes are the next slice.

## Where each bible rule lives

| Bible rule | Rule (`theories/Typing.v`) | What enforces it at run time (`theories/Semantics.v`) |
| --- | --- | --- |
| §4.1 "After a move, the original binding is invalid" | `T_Move` marks the binding moved; `T_Copy`, `T_Len`, `TA_Lend` need it live | `EVar` / `ELen` on a moved slot is `Wrong` |
| §4.1 "Primitives are copied, not moved" | `T_Copy` leaves the context unchanged | `EVar` on a Copy slot copies |
| `fixed pilot` cannot change | `TS_Assign` and `TA_LendMut` need `writable` | assignment and `lend mut` through a non-writable slot are `Wrong` |
| A lent parameter is still the caller's | `T_Move` needs `movable` (owned bindings only) | moving through a lend slot is `Wrong` |
| §4.2 "Can have ONLY ONE mutable borrow at a time" | `lent_ok`: a `lend mut` name appears once among a call's lends | `frame_unique` at task entry |
| §4.2 "Cannot move while borrowed" | `lent_ok`: every lent name is still live after all arguments | task entry needs each lent slot to hold a value |
| `if` arms join | `TS_If` keeps a binding live only if both arms leave it live | |
| Loops | `TS_While`: from a loop invariant (the context with some bindings given up as moved), the body leaves live what the invariant has live and the condition moves nothing; `check_stmt` finds the invariant | |
| §4.2 "Cannot move while borrowed", for loans in locals | a loan local records the names it may borrow (`KRef m srcs`); `T_Move`, `TS_End` need `loans_on x false = false` | a live loan local always points at a live slot (`refs_ok` in `Soundness.v`) |
| §4.2 one `lend mut` or many shared loans | `TR_Lend` needs no live `lend mut` loan of the name, `TR_LendMut` no live loan at all; reads (`T_Copy`, `T_Len`, `TA_Lend`) need no live `lend mut`, writes (`TS_Assign`, `TA_LendMut`) no live loan | |
| A loan cannot outlive what it borrows (§4.3, review #324) | `join` kills a loan that may borrow a name declared inside an arm | the arm's slots are dead after it |
| ... nor a loop pass's locals (review: loop rewrite) | `ctx_le`: a loan live at the loop head borrows only names declared before the loop, and a pass adds no sources | each pass's slots are dead after it |
| Lending a loan local to a task | `TA_LendRef`, `TA_LendMutRef`; `lent_ok` counts the names each lend reaches (`roots`, `uses`) | `frame_unique` at task entry |

## Files

| File | Contents |
| --- | --- |
| `theories/Syntax.v` | types, values, expressions, statements, tasks |
| `theories/Semantics.v` | instrumented reference interpreter with fuel (`eval_expr`, `eval_stmt`, `run`) |
| `theories/Typing.v` | the ownership rules (`ty_expr`, `ty_args`, `ty_stmt`, `program_ok`) |
| `theories/Soundness.v` | the runtime invariant (`wf_frame`, `refs_ok`, `preserve`) and `kernel_sound` |
| `theories/Checker.v` | `check_program`, a runnable checker, and `check_program_sound` (it accepts only programs the rules accept) |
| `theories/Examples.v` | 24 programs mirroring cases in `tests/v4_safety` (by name) and the holes in `docs/v4-memory-safety-review.md` §3.1: the 9 accepted ones check and run, the 15 rejected ones are refused and go `Wrong` when run |
| `extract/Extract.v`, `extract/kcheck.ml` | `check_program` and `run` extracted to OCaml, and `kcheck`, a command-line driver around them |
| `diff/fk2kernel.py` | translates FREAK source in the kernel's reach into kcheck's input |
| `diff/gen_programs.py` | random FREAK programs inside that reach |
| `diff/diff_meiya.py` | runs kcheck and Meiya on the same programs and sorts the verdicts |
| `diff/expected_diffs.list` | known, explained differences on the corpus (empty today) |

## The proven checker beside Meiya

`make -C formal/rocq kcheck` extracts `Checker.check_program`, the checker
`check_program_sound` covers, to OCaml and links `extract/kcheck`. It
needs `ocamlfind` and `ocamlopt` (Ubuntu: `ocaml ocaml-findlib`). The
only code outside the proof is the extraction mapping (Coq strings and `Z`
to OCaml `string` and `int`) and kcheck's s-expression reader.

`diff/diff_meiya.py` runs it and the V4 compiler (lex through borrowck) on
the same programs:

```sh
make -C formal/rocq kcheck
python -u formal/rocq/diff/diff_meiya.py --kcheck formal/rocq/extract/kcheck              # tests/v4_safety
python -u formal/rocq/diff/diff_meiya.py --kcheck formal/rocq/extract/kcheck --fuzz 5000  # generated programs
python -B -m unittest discover -s formal/rocq/diff -p "test_*.py"                           # translator tests
```

Each program lands in one bucket: `agree`; `kernel-only` (the proven rules
reject, Meiya accepts: a Meiya soundness hole or a kernel rule stricter
than V4); `meiya-borrowck` (Meiya's borrow checker rejects, the proven
rules accept: Meiya stricter than needed, or a translation gap); or
`meiya-other` (Meiya rejects before borrowck, for rules the kernel does
not model). On the corpus, an unlisted `kernel-only` or `meiya-borrowck`
case fails the run. On generated programs every such case is saved under
`build/rocq_diff/findings`. Both modes also check `kernel_sound` on the
spot: an accepted program whose interpreter run goes wrong fails the run.

The loop search re-checks a body once per try, and nested loops repeat
their own searches inside each try, so the worst-case work grows
exponentially with loop nesting depth. Real programs need one or two tries
per loop and nest a few levels deep. The corpus and the fuzzer stay well
inside that, and kcheck runs under a 60 s timeout. Sharing results across
tries would mean a stateful checker and a reworked
`check_program_sound`, which is left for later.

`fk2kernel.py` reaches the cases built from words, ints, bools, shapes
(as opaque Move values whose construction, Copy field reads and field
writes become calls), `lend` / `lend mut` arguments, loans held in locals
(`pilot r = lend x`, rebinding, passing `r` on), shadowed names, `if`,
`while`, `repeat`, `say`, `.length()`, `.clone()` and word `+`. A
liveness pass ends each loan at its last use, as V4 does. Its docstring
lists the mapping and what it refuses.

Results (2026-12-13, Meiya at `c00d64a`): 42 of 546 safety cases are in
reach and all 39 ownership verdicts agree; 3 are `meiya-other` (an infinite
shape, a reserved shape name, a keyword as a binding name). 25,000
generated programs agree as well (2,784 accepted by both, 22,216 rejected
by both). Building the diff found two real differences, both in the kernel,
not in Meiya, and the kernel now follows V4 on both, with the proofs redone:

- V4 lets a task reassign a by-value parameter (`r = "x"` for `r: word`);
  the kernel treated parameters as `fixed`.
- V4 accepts a loop whose body leaves a word moved when nothing reads it
  before it is reassigned; the kernel required every pass to leave
  everything live. `TS_While` now types the loop from an invariant.

Slice 3 (2026-12-23, Meiya at `c30dff2`): loans held in locals. 61 of 585
safety cases are in reach (19 more, mostly `borrowck_lends`) and all 58
ownership verdicts agree; the same 3 are `meiya-other`. 15,000 generated
programs, two in three holding loans in locals, agree too (2,153 accepted
by both, 12,478 rejected by both, 369 `meiya-other`), and no accepted one
goes wrong. Meiya facts the diff pinned down, which the translator now
follows:

- A loan ends at its last use, also on one path of an `if`, and a loan
  that a loop pass rebinds before reading is dead at the start of the pass.
- Passing a `lend mut` loan local to a task moves it (`poke(r); poke(r)` is
  refused); a shared loan local is copied.

One known difference, which the generator avoids: inside a loop, Meiya lets
each pass move the same `lend mut` loan local again (`pilot q = r`, or
`poke(r)`) while nothing else holds it, though it refuses the same two
moves in straight-line code. The kernel calls the second pass a use after
move. As far as the diff shows this is not unsafe (when another copy is
live, Meiya does refuse), only inconsistent.

## Next slices

1. Returned loans and lifetimes (§4.3): tasks that take and give back loans.
2. Shapes, routes, `maybe` / `result`, partial moves, `when` exhaustiveness.
3. Drops: every owned value dropped exactly once.
4. MIR semantics and verified MIR passes.

Each slice widens what `fk2kernel.py` reaches, so the diff covers more of
the corpus as the kernel grows.
