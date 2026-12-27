# V4 compiler: work removed at unchanged output

How many instructions the V4 compiler runs to turn one source file into LLVM
text, before and after the "needless work" changes. Every module it writes is
byte-identical before and after.

**Result:** 21 to 39% fewer instructions on six programs.

| Program | What it holds | Before | After | Change |
|---|---|---:|---:|---:|
| tasks800 | 800 small tasks | 6,998,272,221 | 4,838,718,993 | -31% |
| calls800 | 800 tasks that call each other | 11,321,212,593 | 6,914,046,565 | -39% |
| impl200 | 200 shapes with methods | 7,945,341,607 | 5,194,608,281 | -35% |
| mixed200 | 200 rounds of tasks, shapes, loops | 2,742,129,341 | 1,776,643,120 | -35% |
| loops128 | 128 sibling loops | 2,413,182,684 | 1,906,613,540 | -21% |
| json | a script that uses `std::json` | 2,183,910,817 | 1,618,807,800 | -26% |

## Method

- Before is main at `fcd32471`. After is this change on the same main.
- Both compilers are built by `tools/v35_seed.py`'s `build_tool` from
  `tools/build_llvm.fk` at Clang -O1, on Linux x86_64 (Ubuntu Clang 18.1.3).
- Instructions are callgrind totals (`valgrind --tool=callgrind`) of one
  compiler run: target `x86_64-unknown-linux-gnu`, `unwind`, `strict`
  (`bootstrap` for json), `std=` set. Counts do not depend on what else the
  machine is doing. They are not times.
- The first five programs come from the generators in `v4_scale_bench.py`.
- Output: the complete stdout, module included, was compared for these
  programs and for the 290 files of `src/compiler/v4/examples`,
  `tests/v4_parity` and `tests/v4_safety`, each in strict and bootstrap mode.
  The one difference is `examples/std_prelude_glob`, whose bug the same change
  fixes. That sweep took 14.9 s before and 9.7 s after.

## What was needless

| Work | Now |
|---|---|
| Ownership and control plans of a finished MIR file checked by the borrow checker and again by codegen | Checked once per sealed file |
| A text fingerprint of the whole MIR to see if it changed | The seal says so |
| One word built per source character; token positions printed and parsed back | Bytes and numbers |
| All nine operator tiers searched in expressions with no operator | Starts at the loosest tier present |
| A call's MIR row printed and split again to read its callee | Asked directly |
| Every argument's whole signature read to learn that it is not borrowed | Its own mode first |
| C library names searched for in a 4 KB list; layouts and records from the top of a list | Intern tables (`freak_intern`) |
| Each `always` std module read and scanned by every module that calls an unbound name | Read once per build |
| Two walks per owned local for "alive" and "moved" at exit | One walk |
