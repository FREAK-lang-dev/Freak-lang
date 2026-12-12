# Kernel FREAK in Rocq

Machine-checked proofs that FREAK's ownership and borrow rules (bible §4)
do what they promise. This is slice 1 of the plan in the
[scoping doc](https://claude.ai/artifact/LEgi7vLGmHeXtNoW7M3rVA).

**Headline result:** `kernel_sound` (in `theories/Soundness.v`). If every
task of a program passes the rules, running the program never goes wrong,
however long it runs. "Wrong" covers:

- reading, lending or moving a value after it was moved;
- writing a `fixed pilot` or writing through a `lend`;
- moving out of a `lend` or `lend mut` parameter;
- entering a task whose `lend mut` (or owned) slot is also reachable
  through another of its parameters, which is an aliased mutable lend;
- any type mismatch.

The proofs use no axioms and contain no `Admitted`. `make check` enforces
both.

## Build

```sh
sudo apt-get install coq      # Ubuntu 24.04 ships Coq 8.18
make -C formal/rocq check     # about 10 seconds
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
| `task f(a: T, lend b: T, lend mut c: T) -> T { ...; give back e }` | `task` with `ByVal` / `Lend` / `LendMut` params, body, return expression |
| `f(x, lend y, lend mut z)` | `ECall` with `AVal`, `ALend`, `ALendMut` |
| `w.length` | `ELen` (reads a word without moving it) |

Lends are second-class in this slice: they exist only as task arguments,
which is the shape of V4's `lend p: T` parameter contracts. Lend locals,
returned loans and lifetimes are slice 3.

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
| Loops | `TS_While`: the body leaves live what was live, the condition moves nothing | |

## Files

| File | Contents |
| --- | --- |
| `theories/Syntax.v` | types, values, expressions, statements, tasks |
| `theories/Semantics.v` | instrumented reference interpreter with fuel (`eval_expr`, `eval_stmt`, `run`) |
| `theories/Typing.v` | the ownership rules (`ty_expr`, `ty_args`, `ty_stmt`, `program_ok`) |
| `theories/Soundness.v` | the runtime invariant (`wf_frame`, `preserve`) and `kernel_sound` |
| `theories/Checker.v` | `check_program`, a runnable checker, and `check_program_sound` (it accepts only programs the rules accept) |
| `theories/Examples.v` | 16 programs mirroring cases in `tests/v4_safety` (by name): the 5 accepted ones check and run, the 11 rejected ones are refused and go `Wrong` when run |

## Next slices

1. A proven reference checker extracted to OCaml and run beside Meiya on
   `tests/v4_safety` (the checker itself is already here).
2. Lend locals, returned loans and lifetimes (§4.3).
3. Shapes, routes, `maybe` / `result`, partial moves, `when` exhaustiveness.
4. Drops: every owned value dropped exactly once.
5. MIR semantics and verified MIR passes.
