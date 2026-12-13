# Moving a V3 program to V4

This guide is for programs that build today with the shipping compiler
(V3.5, `freak build`, 0.16.x) and are moving to the V4 compiler. It lists
every difference the "Replaces V3" line has pinned so far
([release checklist](../src/compiler/v4/docs/release/RELEASE_CHECKLIST.md), tier 8), with a
before/after snippet for each.

Most V3.5 programs need no change at all: V4 keeps V3.5's semantics unless the
bible says otherwise. The changes you are most likely to hit are, in order:
root statements (section 1), `|>` precedence (2), word length and indexing (3)
and number printing (4).

## How to build with V4

| Where | Command |
|---|---|
| 0.16.0 release archives (preview bundle) | `freak v4 build /abs/app.fk --output=/abs/app` |
| CLI route, PR [#418](https://github.com/FREAK-lang-dev/Freak-lang/pull/418) (open) | `freak build app.fk --v4`, also `run` and `check`, with `-o`, `--opt=N`, `--target=TRIPLE`, `--emit-llvm`, `--bootstrap-root` |
| A source checkout | `python3 src/compiler/v4/tools/build_v4.py app.fk -o app [--bootstrap-root]` |

`freak build` without `--v4` still runs V3.5. V3.5 stays the default until the
parity rows of the checklist pass.

## How this guide was checked

Every "after" snippet below was built with
`python3 src/compiler/v4/tools/build_v4.py X.fk -o X` and run on Linux x86_64,
Clang 18. Every "before" snippet was built and run with a V3.5 `freak` built
from the `v0.16.0` tag and, where it differs, with one built from `main`
(the unreleased 0.16.1). The output shown is what the programs printed.

Each item says where its V4 behaviour lives:

- **on `main`**: checked at `6d4c065e`.
- **open PR**: checked on the PR's branch. These items change when the PR
  merges; this guide is updated then. The branches checked:
  - [#414](https://github.com/FREAK-lang-dev/Freak-lang/pull/414)
    (`claude/rv3-surface`, bitwise operators, `0x`/`0b`, scalar conversions),
    checked through `claude/rv3-surface2` at `ef6b8ad2`, which contains it.
  - `claude/rv3-surface2` at `ef6b8ad2` (no PR yet; stacked on #414):
    `eventually`, `{expr}` interpolation, keyword-name diagnostics, `isekai`,
    `foreshadow`/`payoff`, call prefixes, `done`, annotations.
  - [#416](https://github.com/FREAK-lang-dev/Freak-lang/pull/416)
    (`claude/rv3-modules`, module graph and `launch`), checked through
    `claude/rv3-modules2` at `2d00ca9b` (no PR yet; adds module scopes and
    Hangar packages on top of #416).
  - [#418](https://github.com/FREAK-lang-dev/Freak-lang/pull/418)
    (`claude/rv3-toolchain`, `freak build --v4`). The same root-mode switch is
    `build_v4.py --bootstrap-root` on `main`, which is what was run.

V4 diagnostics are quoted by their message text. `build_v4.py` prints them as
raw records; `freak build --v4` (#418) renders them like V3.5 does, with
`--> file:line:col`, the source line and carets.

---

## 1. Statements at the top level need `task main()` (on `main`)

V4 builds in **strict root mode** (bible 17.4): the top level of a file holds
declarations and `fixed pilot` constants only. V3.5 runs root `pilot`s and
root statements in source order, like a script.

Before (V3.5 prints `hello`):

```fk
pilot greeting = "hello"
say greeting
```

V4 refuses it: `root pilot needs bootstrap mode` and
`unexpected token at top level`. #418 adds a note to both naming the two fixes
below.

After (V4 and V3.5 both print `hello`):

```fk
task main() {
    pilot greeting = "hello"
    say greeting
}
```

A root variable that tasks update becomes a local of `main` that is passed
around. Root constants can stay where they are as `fixed pilot`:

```fk
fixed pilot LIMIT = 3

task main() {
    repeat LIMIT times {
        say "tick"
    }
}
```

**Keeping a script as it is.** `--bootstrap-root` (`build_v4.py
--bootstrap-root` today, `freak build --v4 --bootstrap-root` with #418) builds
the file in bootstrap compatibility mode, which runs root pilots and root
statements in source order as V3.5 does. This V3 script prints `12` on V3.5
and on V4 with `--bootstrap-root`:

```fk
pilot score = 0

task add(points: int) -> void {
    score = score + points
}

add(5)
add(7)
say score
```

A locked V4 bundle refuses `--bootstrap-root` (#418), and whether the eventual
default `freak build` stays strict is an open maintainer decision.

## 2. `|>` binds looser than every other operator (on `main`)

In V4 the pipe takes the whole expression on its left: `2 * 3 |> inc` is
`inc(2 * 3)`. V3.5 parses `|>` as a postfix step on the operand next to it, so
the same text is `2 * inc(3)`.

```fk
task inc(x: int) -> int {
    give back x + 1
}

task main() {
    pilot a = 2 * 3 |> inc
    pilot b = 2 * (3 |> inc)
    say a
    say b
}
```

V3.5 prints `8` and `8`. V4 prints `7` and `8`. To keep the V3.5 meaning,
parenthesize the pipe, as `b` does; that form means the same thing on both
compilers. `m or else 0 |> f` pipes the whole fallback in V4.

## 3. Word length and indexing count characters (on `main`)

Bible decision 2: word length, indexing and slicing use characters (Unicode
scalar values). V3.5's `length()`, `char_at()`, `substring()` and `w[i]` count
UTF-8 bytes. ASCII text behaves the same on both; anything else does not.

Before (V3.5):

```fk
task main() {
    pilot name = "café"
    say name.length()
    say name.char_at(3)
    say name.substring(1, 3)
}
```

V3.5 prints `5`, a broken byte, and `af` followed by a broken byte. V4 prints
`4`, `é` and `afé`.

V4 has no `w[i]` indexing for words yet (`word is not indexable`). Use
`char_at(i)`, which is what `w[i]` should have meant:

```fk
task main() {
    pilot name = "café"
    say name.char_at(3)
}
```

V4 prints `é`; V3.5's `name[3]` printed a broken byte. Byte access in V4 user
code is `word.byte_at(i)` (open: `claude/rv3-surface2`), which V3.5 0.16.1 also
has.

## 4. `num` prints with six significant digits (on `main`)

V4 prints a `num` with C's `%g`; V3.5 prints up to ten significant digits
(`%.10g`).

```fk
task main() {
    say 2.5
    say 3.0
    say 10.0 / 3.0
    pilot big = 123456789.0
    say big
}
```

| Line | V3.5 | V4 |
|---|---|---|
| `2.5` | `2.5` | `2.5` |
| `3.0` | `3` | `3` |
| `10.0 / 3.0` | `3.333333333` | `3.33333` |
| `123456789.0` | `123456789` | `1.23457e+08` |

`num.to_fixed(digits)` (V3.5 0.16.1; V4 on `claude/rv3-surface2`) prints a
fixed number of decimals on both, if output has to match exactly. Integers
(`int`) print the same on both.

## 5. `eventually` runs at scope exit, newest first (open: `claude/rv3-surface2`)

An `eventually` body runs when its scope exits: at the end of the block, on
`give back` (after the return value is computed), and on `break` and
`continue`, newest registration first. V3.5 0.16.1 does the same (PR #365).
**V3.5 0.16.0 and older ran the body inline, where it was written.**

```fk
task load(name: word) -> int {
    say "open {name}"
    eventually {
        say "close {name}"
    }
    if name == "empty" {
        give back 0
    }
    say "read {name}"
    give back 42
}

task main() {
    say load("save.dat")
    say load("empty")
}
```

0.16.0 prints `open save.dat`, `close save.dat`, `read save.dat`, `42`, ...
V4 and V3.5 0.16.1 print `open save.dat`, `read save.dat`, `close save.dat`,
`42`, `open empty`, `close empty`, `0`. If a program relied on the inline
order, move the statements out of the `eventually` block. `give back`,
`break` and `continue` that would leave an `eventually` body are rejected on
both.

On `main`, V4 still refuses every `eventually` block by name (`eventually
blocks are not supported by V4 yet`).

## 6. Bitwise operators and `0x` / `0b` literals (open: #414)

V3.5 0.16.1 and V4 (#414) both have `& | ^ ~ << >>`, the compound forms
`&= |= ^= <<= >>=` on `int` with Rust's precedence, and `0x` / `0b` literals
with `_` separators. 0.16.0 has none of them, and V4 on `main` names each one
(`hexadecimal literals are not part of FREAK`, `unknown character`).

```fk
task main() {
    pilot flags = 0b1010
    pilot mask = 0xFF
    say flags & 0b0010
    say flags | 1
    say mask ^ 0x0F
    say 1 << 4
    say ~0
}
```

V4 (#414) and V3.5 0.16.1 print `2`, `11`, `240`, `16`, `-1`.

Two things to watch:

- `|` right after an operand (a name, literal, `)`, `]` or `?`) is bitwise OR;
  any other `|` still opens a closure. `|>` is unchanged.
- V4 masks a shift count to its low six bits, so no shift is undefined.

## 7. Number conversions are explicit (`.to_int` on `main`; the rest open: #414)

A `num` never narrows to an integer by itself; V3.5 0.16.0 already refuses
this, so programs that build on 0.16 need no change. V4 names the fix:
`FREAK never drops a fraction silently; convert explicitly with .to_int(),
which traps if the value does not fit`.

Before (refused by both):

```fk
task main() {
    pilot ratio = 2.5
    pilot n: int = ratio
    say n
}
```

After (both print `2`):

```fk
task main() {
    pilot ratio = 2.5
    pilot n: int = ratio.to_int()
    say n
}
```

The same holds for call arguments (`show(ratio)` into `n: int`) and
assignments. `.to_int()` truncates toward zero (`-2.7` gives `-2`) and stops
the program when the value is out of range, on both compilers.

V4 (#414) also converts between all four scalar types with `.to_num()`,
`.to_int()`, `.to_uint()` and `.to_tiny()`, each checked. V3.5 has no `uint`
or `tiny` bindings and no `.to_uint()` / `.to_tiny()`:

```fk
task main() {
    pilot count: int = 7
    pilot half: num = count.to_num() / 2.0
    pilot rounded: int = half.to_int()
    pilot small: tiny = rounded.to_tiny()
    pilot wide: uint = rounded.to_uint()
    say half
    say rounded
    say small.to_int()
    say wide.to_int()
}
```

V4 (#414) prints `3.5`, `3`, `3`, `3`. `say` displays `word`, `int`, `num` and
`bool` only, so convert a `uint` or `tiny` with `.to_int()` before printing it.

## 8. Names that spell a keyword (on `main`; diagnostics open: `claude/rv3-surface2`)

V4 reserves keywords in **lowercase only**. `Task`, `Pilot`, `IF` are ordinary
names in V4; V3.5 matches keywords in any case and refuses them (`'Task' is a
FREAK keyword, so it can't be used as a binding name`).

```fk
task main() {
    pilot Task = 3
    say Task
}
```

V4 prints `3`. V3.5 refuses it. This only loosens: no V3.5 program breaks,
but a V4 program that uses such a name does not build on V3.5.

Lowercase keyword names differ in both directions:

- V3.5 refuses `pilot if = 2`, `pilot task = 1` and `pilot result = 1`. V4 on
  `main` accepts the declaration and `say if` prints `2`.
- V3.5 accepts `pilot back = 3` (`back` is only a keyword after `give`), and
  `say back + 1` prints `4`. V4 accepts the declaration and `say back` alone,
  but a keyword-named binding inside a larger expression (`back + 1`,
  `task + 1`) fails to type (`say currently displays word, int, num, or bool;
  got unknown`), and on `main` `say "{back}"` prints `{back}` literally. On
  `claude/rv3-surface2`, interpolating one is named: `'back' is a FREAK
  keyword (it belongs to 'give back'), so it can't be used as a value name`.
- A comparison or compound assignment on such a binding (`back < 3`,
  `back += 1`) gets past the checks and stops in codegen as `native rvalue
  not yet supported: Unknown`. std/string.fk's `string_reverse` named its
  counter `back`, and now names it `walked`.

Fix: rename any binding that spells a keyword, as V3.5 suggests (`back_`,
`result_`, or a longer name):

```fk
task main() {
    pilot back_ = 3
    say back_ + 1
}
```

V4 prints `4`.

## 9. `{expr}` interpolation (open: `claude/rv3-surface2`)

V3.5 0.16.1 interpolates any expression: `say "{n * 2}"`. 0.16.0 refuses
anything but a name (`unsupported interpolation expression`). V4 on `main`
interpolates names only and prints any other brace body literally, so
`say "{2.5} and {3.0}"` prints `{2.5} and {3.0}`. On `claude/rv3-surface2`, V4
lowers `{expr}` and prints `2.5 and 3`, as V3.5 0.16.1 does. Until that lands,
bind the value to a name first:

```fk
task main() {
    pilot n = 3
    pilot doubled = n * 2
    say "twice is {doubled}"
}
```

## 10. Modules need `launch` (open: #416)

V4 builds multi-file programs through a module graph (#416): `use a::b::{x}`
loads `a/b.fk` beside the entry file, `self::` is V3.5's spelling of the same
root, and `use std::m` loads the file `std/std.toml` lists. An item another
module imports **must be marked `launch`** in its own module; V3.5 has no
`launch` (its parser refuses it) and exports through `hangar.toml`.

Before (V3.5, `hangar.toml` with `[modules] tactics = "src/tactics.fk"`,
prints `12`):

```fk
-- src/tactics.fk
task engage(size: int) -> int {
    give back size * 3
}
```

```fk
-- src/main.fk
use self::tactics::{engage}

task main() {
    say engage(4)
}
```

V4 refuses the import: `'engage' is private to tactics; mark it launch there
to import it`.

After (V4 prints `12`):

```fk
-- src/tactics.fk
launch task engage(size: int) -> int {
    give back size * 3
}
```

V3.5 refuses this file (`unexpected 'launch'`), so a module with imported items
cannot build on both compilers from one source yet. Keep a V3.5 branch, or
move the program to V4 in one step.

Other module differences (#416 and `claude/rv3-modules2`):

- Import cycles between modules are allowed (bible 17.4); V3.5 rejects them.
- A `use` of a module file that does not exist is an error (`module not
  found`); V4 on `main` used to accept it silently.
- In a multi-file build, tasks no `launch` publishes get internal linkage.
- Hangar packages: `claude/rv3-modules2` loads `[modules]`, path
  dependencies and `hangar_modules/<name>` installs, and checks each import
  against `[exports]`; #416 alone names Hangar imports as not loaded yet.
- The std prelude (open: `claude/rv3-prelude`). V3.5's CLI pastes the
  `always` modules of `std.toml` (math, string, convert, algorithm, json,
  version) into every build, so `say std_abs(0 - 5)` needs no `use` there.
  V4 keeps that in bootstrap root mode only (`--bootstrap-root`): a script
  that calls such a task without declaring or importing it gets that std
  module joined, whole. A strict V4 file writes the import,
  `use std::math::{std_abs}`; without it V4 says `unknown task: std_abs`. A
  task the program declares itself always wins over the std one. `std::json`
  does not build on V4 yet (its own checklist row), so a prelude call into it
  still fails.

## 11. Runtime failures (on `main`)

Checked failures stop the program on both compilers, with different text and,
for some, a different exit status:

| Failure | V3.5 | V4 |
|---|---|---|
| list index out of range | `Runtime error: array index out of bounds` with a source snippet, exit 1 | `PANIC: index 5 out of bounds (len 3)`, exit 101 |
| `int` overflow | `FREAK: integer overflow in addition`, exit 1 | `FREAK V4: int addition overflow`, exit 1 |
| division by zero | `FREAK: integer division by zero in division`, exit 1 | `FREAK V4: int division by zero`, exit 1 |
| `num.to_int()` out of range | `FREAK: num to int conversion out of range`, exit 1 | `FREAK V4: num to int conversion out of range`, exit 1 |

Scripts that test the exit status of a failing program need the V4 values.
`build_v4.py --panic abort` raises SIGABRT instead of exiting 101.

## 12. Anime operators follow the bible (open: `claude/rv3-surface2`)

V3.5 reads `PLUS ULTRA`, `FINAL FORM` and `TSUNDERE` as prefix operators on
`int`, and `PLUS ULTRA x` doubles `x`. V4 follows bible 5.4: `a PLUS ULTRA b`
is `a * (1 + b * b)` between two operands, and `FINAL FORM` and `TSUNDERE` go
after their operand. `NAKAMA` is unchanged on `int` (`a + b + a * b / 10`).
V4 also takes `num` operands, and `TSUNDERE` on a `bool` flips it.

Before (V3.5 0.16.0, prints `10`, `25`, `-5`, `50`):

```fk
task main() {
    pilot power = 5
    say PLUS ULTRA power
    say FINAL FORM power
    say TSUNDERE power
    say 10 NAKAMA 20
}
```

V4 refuses each prefix use and names the V4 spelling, for example
`PLUS ULTRA goes between two operands, as in a PLUS ULTRA b` and
`FINAL FORM goes after its operand, as in x FINAL FORM`.

After (V4, prints the same four lines):

```fk
task main() {
    pilot power = 5
    say power PLUS ULTRA 1
    say power FINAL FORM
    say power TSUNDERE
    say 10 NAKAMA 20
}
```

`x PLUS ULTRA 1` is `x * 2`, the V3.5 meaning. Both operands of `NAKAMA`, the
right operand of `PLUS ULTRA` and the operand of `FINAL FORM` are read twice,
so V4 refuses one that calls a task; bind the call to a pilot first. A build that uses `FINAL FORM` prints
`...FINAL FORM activating. Please stand by.`

---

## 13. `fs::read` and `process::arg` give back results (on `main`)

Bible 7.7 types `fs::read(path)` as `result<word, word>`, and V4 does the
same for `process::arg(i)`. V3.5 gives back the word itself, `""` when the
file cannot be read or the index is out of range.

Before (V3.5 prints `read [Meiya]` and `arg []`):

```freak
task main() -> int {
    fs::write("rd_probe.txt", "Meiya")
    pilot text = fs::read("rd_probe.txt")
    say "read [" + text + "]"
    say "arg [" + process::arg(5) + "]"
    fs::delete("rd_probe.txt")
    give back 0
}
```

V4 refuses it: `invalid binary operation: + between word and
result<word,word>`. After (both lines the same on V4):

```freak
task main() -> int {
    fs::write("rd_probe.txt", "Meiya")
    check result fs::read("rd_probe.txt") {
        ok(text) -> { say "read [" + text + "]" }
        err(problem) -> { say "read failed: " + problem }
    }
    check result process::arg(5) {
        ok(value) -> { say "arg [" + value + "]" }
        err(problem) -> { say "arg []" }
    }
    fs::delete("rd_probe.txt")
    give back 0
}
```

`fs::read_checked(path)`, which V3.5 only lets `check result` take apart, is
`fs::read` on V4, so V3.5 code that uses it builds unchanged, unless the
file declares or imports its own `fs::read`: V4 then refuses the call with
`fs::read_checked needs the built-in fs::read`, and the fix is to rename
that `fs::read` (open: PR #460). A V3-shaped script built in bootstrap root
mode (`build_v4.py --bootstrap-root`, `freak build --v4 --bootstrap-root`) keeps
V3.5's words for both calls and prints what V3.5 prints. V3.5's other
`fs::` and `process::` builtins (`fs::list_dir`, the `fs::*_checked` result
handles, `process::exec`, the `process::command_*` tickets ...) keep V3.5's
types on V4 (open: same PR).

## What did not change

These items were listed as V3 differences when the checklist was written. Each
was checked again on V3.5 0.16.0, V3.5 `main` and V4 `main`, and all three
agree, so a program that builds on 0.16 needs nothing here:

- **A task with no return type is `-> void`** (decision 13). Both refuse
  `give back n * 2` in `task twice(n: int)`; write `task twice(n: int) -> int`.
- **`num` never narrows implicitly** (section 7). Both refuse
  `pilot n: int = 2.5`.
- **`TRUE` and `Yes` mean true.** V3.5 0.16.0, V3.5 `main`, the Python
  bootstrap lexer and V4 all print `true` for `say TRUE` and `say Yes`. The
  checklist's note that V3 reads them as false does not reproduce on any
  current compiler.
- **Semicolons and `pilot mut`.** `pilot mut count = 1;` and
  `count = count + 1;` build and print `2` on both.
- **Pilots are mutable and inner blocks may shadow** (decisions 12 and 14).
  `pilot x = 1` then `x = 5` works on both, `--strict-borrow` included, and an
  inner `pilot x = 2` shadows the outer `x` on both. `fixed pilot` is
  immutable on both.
- **`main` takes no parameters.** Both refuse `task main(args: List<word>)`
  and point to `process::args_count()` / `process::arg(i)`.

## New in V4 that V3.5 refuses

These do not change any V3.5 program, but a program that uses them builds on
V4 only. All are on `claude/rv3-surface2` (open):

- `isekai { ... } bringing back { a, b }` (bible 5.7)
- `foreshadow pilot x = ...` and `payoff x` / `payoff { a, b }` (bible 5.2)
- call prefixes `knowing this will hurt,`, `sadly`, `for science,` (bible 5.1)
- `done` as a block closer (bible 1.2)
- item annotations such as `@deprecated` kept on tasks, and `@link_name` on
  extern members linked as the C symbol, as V3.5 does

## Checking a whole program

The V4 parity runner (#409, open) builds every `tests/suite` program and the
V3 golden corpus with V4 in bootstrap root mode and compares exit status,
stderr and stdout with V3. At that PR, 16 of 33 programs pass and every
failure is a named compile-time rejection, not a miscompile; in strict root
mode 4 of 30 pass, which is section 1 at work. The same approach works for
your program: build it with `--bootstrap-root` first to separate root-mode
changes from everything else, then move the root statements into `main`.
