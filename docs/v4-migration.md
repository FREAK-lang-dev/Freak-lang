# Moving a V3 program to V4

This guide is for programs written for V3.5, the compiler `freak build` used
up to 0.16.x, that are moving to V4, the default since 0.17.0. It lists
every difference the "Replaces V3" line of the
[release checklist](../src/compiler/v4/docs/release/RELEASE_CHECKLIST.md)
has pinned, with a before/after snippet for each.

Most V3.5 programs need few changes: V4 keeps V3.5's semantics unless the
bible says otherwise. The changes you are most likely to hit are, in order:
root statements (section 1), using a word, list or shape after giving it
away (14), `use std::...` for standard library calls (15), `|>` precedence
(2), word length and indexing (3) and number printing (4).

## Which compiler builds what

`freak build`, `run`, `check` and `test` use V4 for a single file, and for a
project when its `hangar.toml` and that of every package it uses say
`edition = "alternative-4"`. Any other project keeps V3.5, and `freak` says why
on stderr:

```text
note: using V3.5: the package ballast isn't ready for V4 yet. --v4 uses V4 anyway, --v3.5 hides this note.
```

| To get | Do |
|---|---|
| V3.5 for one command | pass `--v3.5`. A V3.5 backend or option (`--c`, `--llvm-text`, `--strict-borrow`) means V3.5 too |
| V3.5 for a shell or a CI job | set `FREAK_DEFAULT_COMPILER=v3.5` |
| V4 for one command | pass `--v4` |
| V4 for a project | add `edition = "alternative-4"` to its `hangar.toml` once it builds with `--v4` |
| A new project | `freak init` and `hangar init` write a V4 project; `freak init NAME --v3.5` writes a V3.5 one |
| V4 from a source checkout | `python3 src/compiler/v4/tools/build_v4.py app.fk -o app [--bootstrap-root \| --script-root]` |

A single file written for V3.5 that V4 refuses still builds with `--v3.5`, and
the error says so.

## How this guide was checked

Every snippet carries a check comment (hidden when the page is rendered) with
what V4 and V3.5 do with it, and
[`tests/v4_migration_guide.py`](../tests/v4_migration_guide.py) builds and
runs them all. CI runs the V4 side in the "V4 parity with V3" job; the V3.5
side runs with `--v35 PATH`.

The current text was checked at `5e1baf97` on Linux x86_64 with Clang 18:
V4 through `build_v4.py` (the compiler that `freak build --v4` bundles), and
V3.5 through a `freak` CLI built from the same commit (0.16.1-dev), with both
its LLVM backend (the default) and `--c`. The two V3.5 backends agree on every
snippet. Statements about 0.16.0 come from the guide's earlier check against a
`freak` built from the `v0.16.0` tag.

V4 diagnostics are quoted by their message text. `build_v4.py` prints them as
raw records (`2|0@start:end|message|help`); `freak build --v4` renders them
like V3.5 does, with `--> file:line:col`, the source line and carets.

---

## 1. Statements at the top level need `task main()`

V4 builds in **strict root mode** (bible 17.4): the top level of a file holds
declarations and `fixed pilot` constants only. V3.5 runs root `pilot`s and
root statements in source order, like a script.

Before (V3.5 prints `hello`):

<!-- check: {"name": "root-before", "v4": {"refuses": ["root pilot needs bootstrap mode", "unexpected token at top level"]}, "v35": {"stdout": ["hello"]}} -->
```fk
pilot greeting = "hello"
say greeting
```

V4 refuses it: `root pilot needs bootstrap mode` and
`unexpected token at top level`. `freak build --v4` adds a note to both naming
the two fixes below.

After (V4 and V3.5 both print `hello`):

<!-- check: {"name": "root-after", "v4": {"stdout": ["hello"]}, "v35": {"stdout": ["hello"]}} -->
```fk
task main() {
    pilot greeting = "hello"
    say greeting
}
```

A root variable that tasks update becomes a local of `main` that is passed
around. Root constants can stay where they are as `fixed pilot`:

<!-- check: {"name": "root-fixed", "v4": {"stdout": ["tick", "tick", "tick"]}, "v35": {"stdout": ["tick", "tick", "tick"]}} -->
```fk
fixed pilot LIMIT = 3

task main() {
    repeat LIMIT times {
        say "tick"
    }
}
```

**Keeping a script as it is.** Two modes build a V3 script unchanged:

- `--bootstrap-root` (`freak build --v4 --bootstrap-root`, `build_v4.py
  --bootstrap-root`) runs root pilots and root statements in source order,
  as V3.5 does, and gives the file V3.5's other script-era rules: the std
  prelude (section 15) and V3.5's word-typed `fs::read` / `process::arg`
  (section 13).
- `--script-root` (`build_v4.py --script-root` only) runs the entry file's
  root statements and root pilots as the program, and keeps everything else
  strict: imported modules keep declarations-only root scope, and std comes
  in through `use`.

This V3 script prints `12` on V3.5 and on V4 in either mode:

<!-- check: {"name": "root-script", "v4": [{"refuses": ["root pilot needs bootstrap mode"]}, {"flags": ["--bootstrap-root"], "stdout": ["12"]}, {"flags": ["--script-root"], "stdout": ["12"]}], "v35": {"stdout": ["12"]}} -->
```fk
pilot score = 0

task add(points: int) -> void {
    score = score + points
}

add(5)
add(7)
say score
```

In bootstrap root mode, root pilots may hold words, shapes, tuples and fixed
arrays (a read copies the global, a write frees the old words); root pilots
holding lists, maps or handles are still refused by name. A locked V4 bundle
refuses `--bootstrap-root`, and whether the eventual default `freak build`
stays strict is an open maintainer decision.

## 2. `|>` binds looser than every other operator

In V4 the pipe takes the whole expression on its left: `2 * 3 |> inc` is
`inc(2 * 3)`. V3.5 parses `|>` as a postfix step on the operand next to it, so
the same text is `2 * inc(3)`.

<!-- check: {"name": "pipe", "v4": {"stdout": ["7", "8"]}, "v35": {"stdout": ["8", "8"]}} -->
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

## 3. Word length and offsets count characters

Bible decision 2: word length, indexing and slicing use characters (Unicode
scalar values). V3.5's `length()`, `char_at()`, `substring()` and `w[i]` count
UTF-8 bytes. ASCII text behaves the same on both; anything else does not.

<!-- check: {"name": "word-length", "v4": {"stdout": ["4", "\u00e9", "af\u00e9"]}, "v35": {"stdout": ["5", "\ufffd", "af\ufffd"]}} -->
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

<!-- check: {"name": "word-index", "v4": {"refuses": ["word is not indexable"]}, "v35": {"stdout": ["\ufffd"]}} -->
```fk
task main() {
    pilot name = "café"
    say name[3]
}
```

<!-- check: {"name": "word-char-at", "v4": {"stdout": ["\u00e9"]}, "v35": {"stdout": ["\ufffd"]}} -->
```fk
task main() {
    pilot name = "café"
    say name.char_at(3)
}
```

V4 prints `é`. When a program needs bytes, both compilers count bytes with
`w.byte_length()` and `w.byte_at(i)`:

<!-- check: {"name": "word-bytes", "v4": {"stdout": ["5", "195", "169"]}, "v35": {"stdout": ["5", "195", "169"]}} -->
```fk
task main() {
    pilot name = "café"
    say name.byte_length()
    say name.byte_at(3)
    say name.byte_at(4)
}
```

**`std::string` follows the same rule.** Its lengths, pad widths and offsets
count each compiler's word units, so they differ for non-ASCII text:

<!-- check: {"name": "string-pad", "v4": {"stdout": ["[0\u00e9]", "4"]}, "v35": {"stdout": ["[\u00e9]", "4"]}} -->
```fk
use std::string::{string_pad_left, string_char_count}

task main() {
    say "[" + string_pad_left("é", 2, "0") + "]"
    say string_char_count("café")
}
```

V4 pads `é` to two characters (`[0é]`); V3.5 sees two bytes already and
prints `[é]`. `string_reverse` and `string_char_count` read bytes on both and
give the same results: both count 4 characters in `café`.

## 4. `num` prints with six significant digits

V4 prints a `num` with C's `%g`; V3.5 prints up to ten significant digits
(`%.10g`).

<!-- check: {"name": "num-print", "v4": {"stdout": ["2.5", "3", "3.33333", "1.23457e+08"]}, "v35": {"stdout": ["2.5", "3", "3.333333333", "123456789"]}} -->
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

`num.to_fixed(digits)` prints a fixed number of decimals on both, if output
has to match exactly:

<!-- check: {"name": "num-to-fixed", "v4": {"stdout": ["3.333", "123456789.00"]}, "v35": {"stdout": ["3.333", "123456789.00"]}} -->
```fk
task main() {
    say (10.0 / 3.0).to_fixed(3)
    pilot big = 123456789.0
    say big.to_fixed(2)
}
```

Integers (`int`) print the same on both.

## 5. `eventually` runs at scope exit, newest first

An `eventually` body runs when its scope exits: at the end of the block, on
`give back` (after the return value is computed), and on `break` and
`continue`, newest registration first. V4 and V3.5 0.16.1 (PR #365) agree.
**V3.5 0.16.0 and older ran the body inline, where it was written.**

<!-- check: {"name": "eventually", "v4": {"stdout": ["open save.dat", "read save.dat", "close save.dat", "42", "open empty", "close empty", "0"]}, "v35": {"stdout": ["open save.dat", "read save.dat", "close save.dat", "42", "open empty", "close empty", "0"]}} -->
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
both. V4 does not support `?` while an `eventually` body is pending yet, and
says so.

## 6. Bitwise operators and `0x` / `0b` literals

V4 and V3.5 0.16.1 both have `& | ^ ~ << >>`, the compound forms
`&= |= ^= <<= >>=` on `int` with Rust's precedence, and `0x` / `0b` literals
with `_` separators. 0.16.0 has none of them.

<!-- check: {"name": "bitwise", "v4": {"stdout": ["2", "11", "240", "16", "-1"]}, "v35": {"stdout": ["2", "11", "240", "16", "-1"]}} -->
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

Both print `2`, `11`, `240`, `16`, `-1`. Two things to watch:

- `|` right after an operand (a name, literal, `)`, `]` or `?`) is bitwise OR;
  any other `|` still opens a closure. `|>` is unchanged.
- V4 masks a shift count to its low six bits, so no shift is undefined.

## 7. Number conversions are explicit

A `num` never narrows to an integer by itself; V3.5 0.16.0 already refuses
this, so programs that build on 0.16 need no change. V4 names the fix.

Before (refused by both):

<!-- check: {"name": "narrow-before", "v4": {"refuses": ["FREAK never drops a fraction silently; convert explicitly with .to_int(), which traps if the value does not fit"]}, "v35": {"refuses": ["cannot initialize int binding 'n' with num"]}} -->
```fk
task main() {
    pilot ratio = 2.5
    pilot n: int = ratio
    say n
}
```

After (both print `2`):

<!-- check: {"name": "narrow-after", "v4": {"stdout": ["2"]}, "v35": {"stdout": ["2"]}} -->
```fk
task main() {
    pilot ratio = 2.5
    pilot n: int = ratio.to_int()
    say n
}
```

The same holds for call arguments and assignments. `.to_int()` truncates
toward zero (`-2.7` gives `-2`) and stops the program when the value is out
of range, on both compilers.

V4 also converts between all four scalar types with `.to_num()`,
`.to_int()`, `.to_uint()` and `.to_tiny()`, each checked. V3.5 has no `uint`
or `tiny` bindings and no `.to_uint()` / `.to_tiny()`:

<!-- check: {"name": "scalar-conversions", "v4": {"stdout": ["3.5", "3", "3", "3"]}, "v35": {"refuses": ["non-shape value has no method 'to_tiny'", "non-shape value has no method 'to_uint'"]}} -->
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

V4 prints `3.5`, `3`, `3`, `3`. `say` displays `word`, `int`, `num` and
`bool` only, so convert a `uint` or `tiny` with `.to_int()` before printing it.

**A word's `.to_int()` gives back a `maybe<int>` on V4**, which is `nobody`
unless the whole text is a number. V3.5 gives back the `int` itself: the
number at the start of the text, or `0` (`"12x"` gives `12`, `"abc"` gives
`0`; on V4 both are `nobody`).

<!-- check: {"name": "word-to-int-before", "v4": {"refuses": ["n expects int but got maybe<int>"]}, "v35": {"stdout": ["43"]}} -->
```fk
task main() {
    pilot n: int = "42".to_int()
    say n + 1
}
```

V4 refuses it: `local declaration type mismatch` (`n expects int but got
maybe<int>`). After (V4 prints `43`, `-1`, `-1`):

<!-- check: {"name": "word-to-int-after", "v4": {"stdout": ["43", "-1", "-1"]}, "v35": {"refuses": ["unexpected 'or else'"]}} -->
```fk
task main() {
    pilot n = "42".to_int() or else 0
    say n + 1
    say "12x".to_int() or else -1
    say "abc".to_int() or else -1
}
```

V3.5 refuses `or else` on its plain `int`, so this line builds on V4 only.

**`.to_num()` on a word** changed the same way: `maybe<num>` on V4, the `num`
at the start of the text (or `0`) on V3.5.

<!-- check: {"name": "word-to-num-before", "v4": {"refuses": ["n expects num but got maybe<num>"]}, "v35": {"stdout": ["1.5"]}} -->
```fk
task main() {
    pilot n: num = "1.5kg".to_num()
    say n
}
```

After (V4 prints `0`, then `1.5`):

<!-- check: {"name": "word-to-num-after", "v4": {"stdout": ["0", "1.5"]}, "v35": {"refuses": ["unexpected 'or else'"]}} -->
```fk
task main() {
    say "1.5kg".to_num() or else 0.0
    say "1.5".to_num() or else 0.0
}
```

## 8. Names that spell a keyword

V4 reserves keywords in **lowercase only**. `Task`, `Pilot`, `IF` are ordinary
names in V4; V3.5 matches keywords in any case and refuses them (`'Task' is a
FREAK keyword, so it can't be used as a binding name`), shape names included.

<!-- check: {"name": "keyword-case", "v4": {"stdout": ["3"]}, "v35": {"refuses": ["'Task' is a FREAK keyword"]}} -->
```fk
task main() {
    pilot Task = 3
    say Task
}
```

V4 prints `3`. This only loosens: no V3.5 program breaks, but a V4 program
that uses such a name does not build on V3.5.

Lowercase keywords are the other way round. V4's lexer reserves `alias`,
`arc`, `back`, `bringing`, `dyn`, `give`, `me`, `training`, `trust` and
`variant`, which V3.5 accepts as names (`back`, `me` and `arc` are keywords
there only after `give`, `trust` and `training`). V4 refuses such a
binding by name only for `bringing`; the others work as plain local names,
also inside a larger expression, as on V3.5:

<!-- check: {"name": "keyword-back", "v4": {"stdout": ["small"]}, "v35": {"stdout": ["small"]}} -->
```fk
task main() {
    pilot back = 3
    if back < 4 {
        say "small"
    }
}
```

Interpolating one is still refused, by name: `'back' is a FREAK
keyword (it belongs to 'give back'), so it can't be used as a value name`.

<!-- check: {"name": "keyword-interp", "v4": {"refuses": ["'back' is a FREAK keyword (it belongs to 'give back'), so it can't be used as a value name"]}, "v35": {"stdout": ["3"]}} -->
```fk
task main() {
    pilot back = 3
    say "{back}"
}
```

Every other lowercase keyword (`result`, `done`, `got`, `each`, `if`,
`task`, `times`, `max`, `route`, ...) V3.5 already refuses as a name, so no
V3.5 program has one. V4 refuses `done`, `eventually`, `isekai`,
`foreshadow`, `payoff`, `sadly`, `deus_ex_machina` and `while` by name too.

Fix: rename a binding that V4 refuses, as V3.5 suggests (`back_`,
`result_`, or a longer name):

<!-- check: {"name": "keyword-rename", "v4": {"stdout": ["small", "4"]}, "v35": {"stdout": ["small", "4"]}} -->
```fk
task main() {
    pilot back_ = 3
    if back_ < 4 {
        say "small"
    }
    say back_ + 1
}
```

## 9. `{expr}` interpolation

V4 and V3.5 0.16.1 interpolate any expression: `say "{n * 2}"`. 0.16.0
refuses anything but a name (`unsupported interpolation expression`).

<!-- check: {"name": "interpolation", "v4": {"stdout": ["twice is 6", "2.5 and 3"]}, "v35": {"stdout": ["twice is 6", "2.5 and 3"]}} -->
```fk
task main() {
    pilot n = 3
    say "twice is {n * 2}"
    say "{2.5} and {3.0}"
}
```

Both print `twice is 6` and `2.5 and 3`. For 0.16.0, bind the value to a name
first.

## 10. Modules need `launch`

V4 builds multi-file programs through a module graph: `use a::b::{x}`
loads `a/b.fk` beside the entry file, `self::` is V3.5's spelling of the same
root, and `use std::m` loads the file `std/std.toml` lists. An item another
module imports **must be marked `launch`** in its own module; V3.5 has no
`launch` (its parser refuses it) and exports through `hangar.toml`.

Before (V3.5, prints `12`):

<!-- check: {"group": ["modules-before", "modules-after"], "file": "hangar.toml"} -->
```toml
[project]
name = "squad"
version = "0.1.0"
kind = "app"
entry = "src/main.fk"

[modules]
tactics = "src/tactics.fk"
```

<!-- check: {"group": "modules-before", "file": "src/tactics.fk"} -->
```fk
-- src/tactics.fk
task engage(size: int) -> int {
    give back size * 3
}
```

<!-- check: {"group": ["modules-before", "modules-after"], "file": "src/main.fk"} -->
```fk
-- src/main.fk
use self::tactics::{engage}

task main() {
    say engage(4)
}
```

<!-- check-group: {"group": "modules-before", "entry": "src/main.fk", "v4": {"refuses": ["'engage' is private to tactics; mark it launch there to import it"]}, "v35": {"stdout": ["12"]}} -->

V4 refuses the import: `'engage' is private to tactics; mark it launch there
to import it`.

After (V4 prints `12`):

<!-- check: {"group": "modules-after", "file": "src/tactics.fk"} -->
```fk
-- src/tactics.fk
launch task engage(size: int) -> int {
    give back size * 3
}
```

<!-- check-group: {"group": "modules-after", "entry": "src/main.fk", "v4": {"stdout": ["12"]}, "v35": {"refuses": ["unexpected 'launch'"]}} -->

V3.5 refuses this file (`unexpected 'launch'`), so a module with imported items
cannot build on both compilers from one source yet. Keep a V3.5 branch, or
move the program to V4 in one step.

Other module differences:

- Import cycles between modules are allowed (bible 17.4); V3.5 rejects them.
- A `use` of a module file that does not exist is an error (`module not
  found`).
- In a multi-file build, tasks no `launch` publishes get internal linkage,
  and each module may have its own private task of a given name (V4 gives
  them module-qualified symbols such as `ops::alpha::helper`). Types,
  constants and globals are scoped per module too, so two modules may each
  have a `Ship`.
- `use tactics` names a module and `tactics::engage` its launched items; `use
  tactics as t` picks the name. Shapes and constants can be imported under
  another name, like tasks.
- `launch(package)` items are importable by every module of their Hangar
  package and refused to a dependent (`imported item is package-private`).
- Hangar packages work as in V3.5: `freak build --v4` resolves, fetches and
  verifies path, Git and registry dependencies with the same code, reads the
  same `hangar.lock` and `.freak/store/`, takes `--locked`, `--offline` and
  `--frozen`, and builds only a source `hangar.toml` declares. New in V4:
  `use dep` names the package and `dep::item` its exports. As in V3.5, a
  package has no glob import (`use dep::*`). `freak v4 build` does not
  prepare packages, so it refuses Git and registry ones by name.

## 11. Runtime failures

Checked failures stop the program on both compilers, with different text and
a different exit status. V4 exits 101 for every one of them:

| Failure | V3.5 | V4 |
|---|---|---|
| list index out of range | `Runtime error: array index out of bounds` with the file, line, source snippet, index and length, exit 1 | `PANIC: index 5 out of bounds (len 3)` and the same details, exit 101 |
| `int` overflow | `FREAK: integer overflow in addition`, exit 1 | `FREAK V4: int addition overflow`, exit 101 |
| division by zero | `FREAK: integer division by zero in division`, exit 1 | `FREAK V4: int division by zero`, exit 101 |
| `num.to_int()` out of range | `FREAK: num to int conversion out of range`, exit 1 | `FREAK V4: num to int conversion out of range`, exit 101 |

V4 prints the file, line, source and values under every one of these, and
under word requests, missing map keys, `pop()` on an empty list and
`panic(...)`:

```text
PANIC: index 5 out of bounds (len 3)

 --> main.fk:5:9
  |
5 |     say xs[i]
  |         ^^^^^
  |
  = Array: xs
  = Index: 5
  = Length: 3
  = Valid indices: 0..2
  = Task: main
```

<!-- check: {"name": "panic-index", "v4": {"exit": 101, "stdout": ["start"], "stderr": ["PANIC: index 5 out of bounds (len 3)", "= Array: xs", "= Valid indices: 0..2"]}, "v35": {"exit": 1, "stdout": ["start"], "stderr": ["array index out of bounds"]}} -->
```fk
task main() {
    pilot xs = [1, 2, 3]
    pilot i = 5
    say "start"
    say xs[i]
}
```

<!-- check: {"name": "panic-overflow", "v4": {"exit": 101, "stderr": ["FREAK V4: int addition overflow"]}, "v35": {"exit": 1, "stderr": ["FREAK: integer overflow in addition"]}} -->
```fk
task main() {
    pilot big = 9223372036854775807
    say big + 1
}
```

<!-- check: {"name": "panic-divide", "v4": {"exit": 101, "stderr": ["FREAK V4: int division by zero"]}, "v35": {"exit": 1, "stderr": ["FREAK: integer division by zero in division"]}} -->
```fk
task main() {
    pilot zero = 0
    say 10 / zero
}
```

<!-- check: {"name": "panic-to-int", "v4": {"exit": 101, "stderr": ["FREAK V4: num to int conversion out of range"]}, "v35": {"exit": 1, "stderr": ["FREAK: num to int conversion out of range"]}} -->
```fk
task main() {
    pilot huge = 100000000000000000000.0
    say huge.to_int()
}
```

Scripts that test the exit status of a failing program need the V4 values.
`build_v4.py --panic abort` raises SIGABRT instead of exiting 101.

## 12. Anime operators follow the bible

V3.5 reads `PLUS ULTRA`, `FINAL FORM` and `TSUNDERE` as prefix operators on
`int`, and `PLUS ULTRA x` doubles `x`. V4 follows bible 5.4 (maintainer
decision, 2026-12-06): `a PLUS ULTRA b` is `a * (1 + b * b)` between two
operands, and `FINAL FORM` and `TSUNDERE` go after their operand. `NAKAMA` is
unchanged on `int` (`a + b + a * b / 10`). V4 also takes `num` operands, and
`TSUNDERE` on a `bool` flips it.

Before (V3.5 prints `10`, `25`, `-5`, `50`):

<!-- check: {"name": "anime-before", "v4": {"refuses": ["PLUS ULTRA goes between two operands, as in a PLUS ULTRA b", "FINAL FORM goes after its operand, as in x FINAL FORM"]}, "v35": {"stdout": ["10", "25", "-5", "50"]}} -->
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

After (V4 prints the same four lines; V3.5 refuses the postfix forms):

<!-- check: {"name": "anime-after", "v4": {"stdout": ["10", "25", "-5", "50"]}, "v35": {"refuses": ["unexpected 'say'"]}} -->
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
so V4 refuses one that calls a task; bind the call to a pilot first. A sign
after `NAKAMA` or `PLUS ULTRA` belongs to the right operand (`3 PLUS ULTRA -2`
is 15). A build that uses `FINAL FORM` prints
`...FINAL FORM activating. Please stand by.`

## 13. `fs::read` and `process::arg` give back results

Bible 7.7 types `fs::read(path)` as `result<word, word>`, and V4 does the
same for `process::arg(i)` in strict files. V3.5 gives back the word itself,
`""` when the file cannot be read or the index is out of range.

Before (V3.5 prints `read [Meiya]` and `arg []`):

<!-- check: {"name": "fs-read-before", "v4": [{"refuses": ["+ between word and result<word,word>"]}, {"flags": ["--bootstrap-root"], "stdout": ["read [Meiya]", "arg []"]}], "v35": {"stdout": ["read [Meiya]", "arg []"]}} -->
```fk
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
result<word,word>`. After (V4 prints both lines; V3.5 refuses `check result`
on a plain `fs::read`, `check result target must be a checked read result`):

<!-- check: {"name": "fs-read-after", "v4": {"stdout": ["read [Meiya]", "arg []"]}, "v35": {"refuses": ["check result target must be a checked read result"]}} -->
```fk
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
`fs::read` on V4, so V3.5 code that uses it builds unchanged:

<!-- check: {"name": "fs-read-checked", "v4": {"stdout": ["read [Meiya]"]}, "v35": {"stdout": ["read [Meiya]"]}} -->
```fk
task main() -> int {
    fs::write("rd_checked.txt", "Meiya")
    check result fs::read_checked("rd_checked.txt") {
        ok(text) -> { say "read [" + text + "]" }
        err(problem) -> { say "read failed: " + problem }
    }
    fs::delete("rd_checked.txt")
    give back 0
}
```

The exception is a file that declares or imports its own `fs::read`: V4 then
refuses the call with `fs::read_checked needs the built-in fs::read`; rename
that `fs::read`.

A file built in bootstrap root mode (`--bootstrap-root`) and every standard
library module keep V3.5's words for both calls, so the "before" program
prints what V3.5 prints there. V3.5's other `fs::` and `process::` builtins
(`fs::list_dir`, `fs::make_dir`, the `fs::*_checked` / `fs::*_ticket` result
handles, `process::exec`, `process::exec_capture`, the `process::command_*`
tickets, `process::input` ...) and the TCP calls keep V3.5's types on V4. V4
flushes what the program printed before it runs a shell command, so the
command's output always comes after it.

## 14. A word, list or shape you gave away is gone

V4's borrow checker, Meiya, is always on. Passing a `word`, `List`, `Map` or
shape to a task by value **moves** it (bible 4.1), and using the binding
afterwards is refused. V3.5 checks moves only under `--strict-borrow`; its
default build lets the program keep using the binding.

Before (V3.5 prints `hello!` and `hello`):

<!-- check: {"name": "move-word", "v4": {"refuses": ["Meiya remembers the field you already moved", "greeting was moved at statement 1, so statement 3 cannot use greeting yet", "Meiya refuses a use of an unavailable word binding"]}, "v35": [{"stdout": ["hello!", "hello"]}, {"flags": ["--strict-borrow"], "refuses": ["Shirogane. You gave this away. It no longer belongs to you. 'greeting' (line 9)"]}]} -->
```fk
task shout(text: word) -> word {
    give back text + "!"
}

task main() {
    pilot greeting = "hello"
    pilot loud = shout(greeting)
    say loud
    say greeting
}
```

V4 refuses it with two diagnostics:

- `Meiya remembers the field you already moved`: `greeting was moved at
  statement 1, so statement 3 cannot use greeting yet`
- `Meiya refuses a use of an unavailable word binding`: `greeting`

(A list gets `... unavailable list binding`; a shape field read after the
move names the field, `... cannot use takeru.kills yet`.) V3.5 with
`--strict-borrow` refuses the same program: `Shirogane. You gave this away.
It no longer belongs to you. 'greeting' (line 9)`, with a note pointing at the
move.

After, on both compilers: pass a copy with `.clone()` (both print `hello!` and
`hello`):

<!-- check: {"name": "move-clone", "v4": {"stdout": ["hello!", "hello"]}, "v35": [{"stdout": ["hello!", "hello"]}, {"flags": ["--strict-borrow"], "stdout": ["hello!", "hello"]}]} -->
```fk
task shout(text: word) -> word {
    give back text + "!"
}

task main() {
    pilot greeting = "hello"
    pilot loud = shout(greeting.clone())
    say loud
    say greeting
}
```

Or, on V4 only, lend the value instead of moving it (section 16):

<!-- check: {"name": "move-lend", "v4": {"stdout": ["12", "3", "Takeru", "2"]}, "v35": {"refuses": ["'lend' is a FREAK keyword (it marks ownership)"]}} -->
```fk
shape Eishi {
    name: word
    kills: int
}

task total(lend scores: List<int>) -> int {
    pilot sum = 0
    for each s in scores {
        sum = sum + s
    }
    give back sum
}

task report(lend p: Eishi) -> void {
    say p.name
}

task main() {
    pilot scores = [3, 4, 5]
    say total(lend scores)
    say scores.length()
    pilot takeru = Eishi { name: "Takeru", kills: 2 }
    report(lend takeru)
    say takeru.kills
}
```

The same program without the four `lend`s prints the same on V3.5 and is
refused by V4 (`scores was moved at statement 1, so statement 2 cannot use
scores yet`, `takeru was moved at statement 4, so statement 5 cannot use
takeru.kills yet`). `int`, `num`, `bool` and the other scalars are copied, not
moved, on both.

## 15. Standard library calls need `use std::...`

V3.5's CLI pastes the `always` modules of `std.toml` (math, string, convert,
algorithm, json, version) into every build, so V3 programs call `std_abs`,
`string_reverse` or `json_parse` without importing them. A strict V4 file
imports what it calls (maintainer decision, 2026-12-09):

<!-- check: {"name": "std-before", "v4": [{"refuses": ["unknown task: std_abs"]}, {"flags": ["--script-root"], "refuses": ["unknown task: std_abs"]}], "v35": {"stdout": ["5", "ayieM"]}} -->
```fk
task main() {
    say std_abs(0 - 5)
    say string_reverse("Meiya")
}
```

V4 refuses it: `unknown task: std_abs` (`no task called std_abs is declared or
imported; check the spelling, or declare it with task`). After (both print
`5` and `ayieM`):

<!-- check: {"name": "std-after", "v4": {"stdout": ["5", "ayieM"]}, "v35": {"stdout": ["5", "ayieM"]}} -->
```fk
use std::math::{std_abs}
use std::string::{string_reverse}

task main() {
    say std_abs(0 - 5)
    say string_reverse("Meiya")
}
```

The prelude stays in **bootstrap root mode only**: a `--bootstrap-root` file
that calls a task it neither declares nor imports gets the `always` module
that declares it joined, whole, as V3.5 does. `--script-root` files and
modules a program imports do not get it. A task the program declares itself
always wins over the std one.

<!-- check: {"name": "std-prelude", "v4": {"flags": ["--bootstrap-root"], "stdout": ["5", "ayieM"]}, "v35": {"stdout": ["5", "ayieM"]}} -->
```fk
say std_abs(0 - 5)
say string_reverse("Meiya")
```

What builds from std on V4: `std::math`, `std::string`, `std::convert`,
`std::algorithm`, `std::version`, `std::json`, `std::http`, `std::math3d`,
`std::random`, `std::crypto`, `std::tls`, `std::test`, `std::zip`,
`std::path`, `std::http_server`, `std::json_document` and `std::ui` (a window
on Windows only, as in V3.5), with V3.5's output (apart from word units, section 3). Std
modules keep V3.5's root `pilot` state and word-typed `fs::read` /
`process::arg` even when the program that imports them is strict. Refused by
name: `use std::runtime` (V3.5 backend glue).

A package written for V3.5 (`edition = "alternative-3"` in its `hangar.toml`)
keeps V3.5's module rules when a V4 program depends on it. The COCKPIT package
builds this way. Its calculator example reads numbers with V3.5's lenient
`to_num()`, so that entry file needs `--bootstrap-root`.

## 16. Borrows are written `lend`, at both ends

V3.5 has no borrows: `lend` is a reserved word it refuses everywhere. On V4
a parameter declared `lend p: T` borrows its argument (bible 4.2), and **the
call writes `lend` too**. (Bible 4.2's own example, `print_name(takeru)`,
leaves it out; V4 refuses that form.)

<!-- check: {"name": "lend-call", "v4": {"refuses": ["borrowed call argument needs lend", "total.scores expects lend; pass lend scores or lend mut scores explicitly"]}, "v35": {"refuses": ["'lend' is a FREAK keyword (it marks ownership)"]}} -->
```fk
task total(lend scores: List<int>) -> int {
    pilot sum = 0
    for each s in scores {
        sum = sum + s
    }
    give back sum
}

task main() {
    pilot scores = [3, 4, 5]
    say total(scores)
}
```

V4 refuses the call: `borrowed call argument needs lend` (`total.scores
expects lend; pass lend scores or lend mut scores explicitly`). Write
`total(lend scores)`, as section 14 does.

A task that gives back a borrow says so in its type and in its `give back`:

<!-- check: {"name": "lend-return", "v4": {"refuses": ["return type mismatch", "pick expects lend word but got word"]}, "v35": {"refuses": ["'lend' is a FREAK keyword (it marks ownership)"]}} -->
```fk
task pick(lend s: word) -> lend word {
    give back s
}

task main() {
    pilot line = "hello brave world"
    pilot first = pick(lend line)
    say line
}
```

V4 refuses `give back s` here (`return type mismatch`: `pick expects lend word
but got word`); `give back lend s` builds. V4 cannot print a `lend word` or
call word methods on one yet (`say currently displays word, int, num, or
bool; got lend word`, `lend word offers no method length`), and `+` between a
`lend word` and a `word` is refused, so for words `.clone()` (section 14) is
the practical fix today.

## 17. V3.5 methods V4 does not have

V4 refuses these with `receiver has no matching method` (`word offers no
method parse_int` and so on).

**`word.parse_int()`, `word.parse_num()` and `parse_status()`.** V3.5 reports a
bad number through a status you ask for afterwards. V4's `.to_int()` and
`.to_num()` are just as strict and give back a `maybe` (section 7). Before:

<!-- check: {"name": "missing-parse-num", "v4": {"refuses": ["word offers no method parse_num"]}, "v35": {"stdout": ["0", "1"]}} -->
```fk
task main() {
    pilot n = "3.1x".parse_num()
    say n
    say parse_status()
}
```

After (V4 prints `bad number`):

<!-- check: {"name": "missing-parse-num-after", "v4": {"stdout": ["bad number"]}, "v35": {"refuses": ["check result arm must be ok or err"]}} -->
```fk
task main() {
    check "3.1x".to_num() {
        got n -> say n
        nobody -> say "bad number"
    }
}
```

**`list.min_by("field")` and `list.max_by("field")`** (V3.5 0.16.1). V4 has no
key selector yet, so walk the list. Before:

<!-- check: {"name": "missing-min-by", "v4": {"refuses": ["List<Leg> offers no method min_by"]}, "v35": {"stdout": ["South"]}} -->
```fk
shape Leg { name: word, cost: int }

task main() {
    pilot routes = [Leg { name: "North", cost: 9 }, Leg { name: "South", cost: 4 }]
    say routes.min_by("cost").name
}
```

After (both print `South`):

<!-- check: {"name": "missing-min-by-after", "v4": {"stdout": ["South"]}, "v35": {"stdout": ["South"]}} -->
```fk
shape Leg { name: word, cost: int }

task main() {
    pilot routes = [Leg { name: "North", cost: 9 }, Leg { name: "South", cost: 4 }]
    pilot best = 0
    for each i in 1..routes.length() {
        if routes[i].cost < routes[best].cost { best = i }
    }
    say routes[best].name
}
```

**`==` between two lists.** V4 refuses it when it builds the program (`native
list operators are not yet supported`). Compare the lengths, then the elements.
Maps, sets, `maybe` and `result` have no `==` either. A shape has one through
its own `impl Eq`, whatever its fields hold.

<!-- check: {"name": "missing-list-equality", "v4": {"refuses": ["native list operators are not yet supported"]}, "v35": {"stdout": ["true"]}} -->
```fk
task main() {
    pilot a = [1, 2]
    pilot b = [1, 2]
    say a == b
}
```

One number differs: V3.5's lists start at 8 slots, so
`List::with_capacity(3).capacity()` is `8` there and `3` on V4.

## 18. `oni` green tasks

[`oni` green tasks](oni.md) work on V4 as on V3.5: all 19 `oni::` calls, the
same parking at `time::sleep`, `tcp::socket_*` and `http_server::next_request`,
and the same limits. This program prints `oni 7` on both:

<!-- check: {"name": "oni", "v4": {"stdout": ["oni 7"]}, "v35": {"stdout": ["oni 7"]}} -->
```fk
task greet(n: int) -> void {
    time::sleep(1)
    say "oni {n}"
}

task main() {
    oni::summon("greet", 7)
    repeat until oni::live() == 0 {
        pilot h = oni::next_ready()
        if h != 0 {
            oni::resume(h)
        } else {
            oni::poll(0 - 1)
        }
    }
}
```

`oni::summon` still takes the task's name in quotes, not the task itself:

<!-- check: {"name": "oni-task-value", "v4": {"refuses": ["oni::summon needs a task name"]}, "v35": {"refuses": ["needs the task name as a plain string literal"]}} -->
```fk
task greet(n: int) -> void { say "oni {n}" }

task main() {
    oni::summon(greet, 7)
}
```

What changes is where oni keep what they share. V3.5 programs often use root
`pilot`s for that, and strict V4 files have none (section 1): give results back
from an `-> int` task and read them with `oni::returned(h)`, or build with
`--bootstrap-root`. A local named `me` also needs a new name, since `me` is the
receiver on V4.

## 19. A call into C needs `trust me`

V3.5 calls a task declared in an `extern` block like any other. In V4 the call
stands in a `trust me` block that says why it is safe (bible 16.1). The
ownership checker cannot see into C, so this marks the places a reader has to
check by hand; `freak audit-trust` lists them. A call through a C function
pointer needs the same.

<!-- check: {"name": "c-call-bare", "v4": {"refuses": ["call to C needs a trust me block: abs"]}, "v35": {"stdout": ["42"]}} -->
```fk
extern [C] {
    task abs(value: std::ffi::c_int) -> std::ffi::c_int
}

task main() {
    say abs(0 - 42)
}
```

<!-- check: {"name": "c-call-trusted", "v4": {"stdout": ["42"]}, "v35": {"refuses": ["trust"]}} -->
```fk
extern [C] {
    task abs(value: std::ffi::c_int) -> std::ffi::c_int
}

task distance(value: int) -> int {
    pilot result: int
    trust me "abs reads no memory" {
        result = abs(value)
    }
    give back result
}

task main() {
    say distance(0 - 42)
}
```

Wrap each C task once, as `distance` does, and the rest of the program needs no
`trust me`. V3.5 does not have the block, so one source cannot call C on both
compilers. Two kinds of code are exempt: `std`, and a package whose
`hangar.toml` still says `edition = "alternative-3"`.

## What did not change

These items were listed as V3 differences when the checklist was written, or
have since been closed on V4. Each builds and prints the same on V3.5 and V4:

<!-- check: {"name": "same-void", "v4": {"refuses": ["twice expects void but got int"]}, "v35": {"refuses": ["void task 'twice' cannot give back a value"]}} -->
```fk
task twice(n: int) {
    give back n * 2
}

task main() {
    say twice(4)
}
```

- **A task with no return type is `-> void`** (decision 13). Both refuse the
  snippet above; write `task twice(n: int) -> int`.
- **`num` never narrows implicitly** (section 7). Both refuse
  `pilot n: int = 2.5`.
- **`TRUE` and `Yes` mean true**, and **semicolons and `pilot mut`** are
  accepted:

<!-- check: {"name": "same-bool-semicolon", "v4": {"stdout": ["true", "true", "2"]}, "v35": {"stdout": ["true", "true", "2"]}} -->
```fk
task main() {
    say TRUE
    say Yes
    pilot mut count = 1;
    count = count + 1;
    say count
}
```

  The checklist's note that V3 reads `TRUE`/`Yes` as false does not reproduce
  on any current compiler.
- **Pilots are mutable and inner blocks may shadow** (decisions 12 and 14).
  `fixed pilot` is immutable on both:

<!-- check: {"name": "same-shadow", "v4": {"stdout": ["2", "5"]}, "v35": {"stdout": ["2", "5"]}} -->
```fk
task main() {
    pilot x = 1
    x = 5
    if x > 0 {
        pilot x = 2
        say x
    }
    say x
}
```

- **`main` takes no parameters.** Both refuse `task main(args: List<word>)`
  (`main must not declare parameters`); V4 points to `process::args_count()`
  / `process::arg(i)`.

<!-- check: {"name": "same-main-params", "v4": {"refuses": ["main must not declare parameters", "process::args_count() and process::arg(i)"]}, "v35": {"refuses": ["main must not declare parameters"]}} -->
```fk
task main(args: List<word>) {
    say 1
}
```

- **Counted loops**: `for each i in a..b` (with `..=` and `step`), `repeat N
  times with i` and C-style `for (pilot i = 0; i < n; i += 1)` behave the same:

<!-- check: {"name": "same-loops", "v4": {"stdout": ["1", "3", "5", "0", "1", "0", "1"]}, "v35": {"stdout": ["1", "3", "5", "0", "1", "0", "1"]}} -->
```fk
task main() {
    for each i in 1..=5 step 2 {
        say i
    }
    repeat 2 times with k {
        say k
    }
    for (pilot j = 0; j < 2; j += 1) {
        say j
    }
}
```

- **Word ordering and the V3.5 word helpers**: `<`, `<=`, `>`, `>=` compare
  words byte by byte, and `trim()`, `replace(old, new)`, `repeated(n)`,
  `to_upper()`, `to_lower()`, `contains`, `starts_with` and `ends_with` give
  the same results for ASCII text:

<!-- check: {"name": "same-words", "v4": {"stdout": ["true", "a;b", "abab", "MEIYA", "true"]}, "v35": {"stdout": ["true", "a;b", "abab", "MEIYA", "true"]}} -->
```fk
task main() {
    say "apple" < "banana"
    say "  a,b ".trim().replace(",", ";")
    say "ab".repeated(2)
    say "meiya".to_upper()
    say "takeru".starts_with("ta")
}
```

- **The system builtins** `time::now_ms`, `time::sleep`, `process::env`,
  `process::exit`, `fs::write` / `append` / `exists` / `delete`, `ByteBuffer`
  and its 21 V3.5 methods, `io::write`, `chr(code)` and `word.code()`.

## New in V4 that V3.5 refuses

These do not change any V3.5 program, but a program that uses them builds on
V4 only:

- `isekai { ... } bringing back { a, b }` (bible 5.7)
- `foreshadow pilot x = ...` and `payoff x` / `payoff { a, b }` (bible 5.2)
- call prefixes `knowing this will hurt,`, `sadly`, `for science,` (bible 5.1)
- `done` as a block closer (bible 1.2)
- `uint` and `tiny` bindings and their conversions (section 7)
- `lend` / `lend mut` parameters and arguments (section 16)
- `.clone()` on lists, `maybe`, `result` and any type with a `Cloneable` impl,
  and `[value; N]` fills that clone through it
- a part or a method of a value just made: `make().name`, `make().tags[0]`
- item annotations such as `@deprecated` kept on tasks, and `@link_name` on
  extern members linked as the C symbol, as V3.5 does

<!-- check: {"name": "new-in-v4", "v4": {"stdout": ["fresh", "7"]}, "v35": {"refuses": ["unexpected 'isekai'", "unexpected 'foreshadow'"]}} -->
```fk
task main() {
    isekai {
        pilot found = 7
        say "fresh"
    } bringing back { found }
    foreshadow pilot debt = 1
    payoff debt
    say found
}
```

## Checking a whole program

The V4 parity runner (`tests/v4_parity/run_parity.py`, CI job "V4 parity
with V3") builds every `tests/suite` program and the V3 golden corpus with V4
in bootstrap root mode and compares exit status, stderr and stdout with V3:
all 24 suite programs in the contract and all 6 golden cases pass. The same
approach works for your program: build it with `--bootstrap-root` first to
separate root-mode changes from everything else, then move the root
statements into `main`, import what it calls from std (section 15), and fix
what Meiya reports (sections 14 and 16).
