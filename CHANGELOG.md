# FREAK changelog

Every meaningful user-facing change, release by release, with the pull
requests and issues behind it. The short, readable announcement for each
release lives in [`docs/releases/`](docs/releases/). This file is the full
record.

Entries come from `changelog.d/` fragments (see
[`changelog.d/README.md`](changelog.d/README.md)) and are assembled by
`tools/changelog.py build` at release time. *V4* means the Project 00-Unit
compiler, the default behind `freak build` / `freak run` since 0.17.0 and a
bundled preview before that; *V3.5* means the compiler that was the default
until then.

## 0.17.0 "Takemikazuchi"

Released for New Year 2027. Announcement: [docs/releases/v0.17.0.md](docs/releases/v0.17.0.md).

### V4 / Project 00-Unit

- FREAK calls itself memory-safe again, and this time V4 checks it: code outside `trust me` blocks and outside C cannot use freed memory, free twice, read out of bounds or read a variable that has no value. The README says what backs this up. Builds with `--v3.5` do not get it. ([#649](https://github.com/FREAK-lang-dev/Freak-lang/pull/649))
- `freak build --v4` works in every folder you can write, as V3.5 does: a second Windows drive (`D:\`), a folder another account owns (a container's bind mount), a shared folder, and a folder reached through a link (`/tmp` on macOS). It used to refuse them with "file publication requires safe owned destination". It also works when *FREAK* itself was started through a link, as Scoop does. ([#636](https://github.com/FREAK-lang-dev/Freak-lang/pull/636), [#620](https://github.com/FREAK-lang-dev/Freak-lang/issues/620))
- *V4* is the default compiler. Projects that aren't marked for it, or that use a package that isn't, still build with *V3.5*, and a one-line note says why. `--v3.5` and `--v4` choose for one command. `freak init` and `hangar init` start new projects on V4, V4 builds show the same live build view as V3.5, and `--timings` works with both. ([#647](https://github.com/FREAK-lang-dev/Freak-lang/pull/647))
- *V4* refuses to read a variable that has no value yet. `pilot a: int` declares it, and every path has to store a value before the first read, lend or capture; the error points at the read. Declaring now and storing later also builds, where it used to stop with "native rvalue not yet supported: Unknown". ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648))
- *V4* reads names such as `max`, `result`, `arc` and `me` on the left of an operator, so `max + 1` works; it used to be refused as `Unknown`. ([#610](https://github.com/FREAK-lang-dev/Freak-lang/pull/610))
- *V4* refuses numbers that can't fit while compiling: `300` for a `tiny`, `-1` for a `uint`, `9223372036854775808` for an `int`, and values worked out from constants. A list index has to be `int` or `uint`. A number compared with a `uint` counts as a `uint`, so `wide > 5` works above `int`'s range. ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648), [#249](https://github.com/FREAK-lang-dev/Freak-lang/issues/249))
- *V4*'s checker refuses a list or map whose elements hold loans, such as `List<(lend mut Ship, int)>`, and says so at the declaration. `freak check` and the editor used to accept it, and only the build stopped. ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648))
- V4 has V3.5's `oni` green tasks: `oni::summon` and the other `oni::` calls,
  with `time::sleep`, `tcp::socket_*` and `http_server::next_request` parking
  inside an oni. See [docs/oni.md](https://github.com/FREAK-lang-dev/Freak-lang/blob/main/docs/oni.md). ([#633](https://github.com/FREAK-lang-dev/Freak-lang/pull/633))
- *V4* crashes now say what went wrong and where. An index out of range, a failed number operation or conversion, a missing map key, a word request past the end and `panic(...)` all print the file, line, source, values and task, for example `Array: scores`, `Index: 3`, `Valid indices: 0..2`. ([#610](https://github.com/FREAK-lang-dev/Freak-lang/pull/610), [#352](https://github.com/FREAK-lang-dev/Freak-lang/issues/352))
- Every *V4* panic ends the program with status 101, whatever went wrong, so a script or service manager can tell a FREAK panic from an ordinary failure. `build_v4.py --panic abort` still aborts instead. ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648), [#250](https://github.com/FREAK-lang-dev/Freak-lang/issues/250))
- `freak build file.fk --shared` builds a shared library: a DLL on Windows, a `.so` on Linux. Every `launch task` marked `@extern_callback("C")` can be called by its own name from C, C# or a Unity script. macOS `.dylib` files are not covered yet. See `docs/shared-libraries.md`. ([#638](https://github.com/FREAK-lang-dev/Freak-lang/pull/638))
- *V4* reports broken syntax where it is: a missing `}`, `)` or `]`, a missing right side, `xs[]`, `a ? b : c`, `i++` and `let x = 3` each get their own error and line. A missing final `}` no longer compiles. One mistake now gives one error, without the extra "say value has no supported display contract". ([#610](https://github.com/FREAK-lang-dev/Freak-lang/pull/610))
- *V4* asks for `trust me` around every call into C, as the bible says: C code is outside the ownership checker, so the program has to say why the call is safe. Any honor level will do, and declaring or naming a C task still needs nothing. `freak audit-trust` now lists the C calls inside each block, any C calls outside one, and the blocks of V4 files it used to skip. ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648))
- V4 now names a `when` or `check` arm spelled with `=>` instead of `->`.
  Before, such a `when` compiled with no diagnostic and silently matched
  nothing, `_` included. Closures (`|x| => x + 1`) keep their `=>`. ([#631](https://github.com/FREAK-lang-dev/Freak-lang/pull/631))
- On Windows, `freak build --v4` hands Clang plain `C:/...` paths. With the stock LLVM and a separate MinGW installed, the linker could not open the `//?/C:/...` form. ([#636](https://github.com/FREAK-lang-dev/Freak-lang/pull/636), [#621](https://github.com/FREAK-lang-dev/Freak-lang/issues/621))
- *V4* reads `<` and `>` inside call arguments and shape fields as comparisons, so `pick(x < y, 7)` and `Hit { hit: x < y, n: 7 }` build. A shape literal inside a call can also stand in an `if` or `while` condition. ([#664](https://github.com/FREAK-lang-dev/Freak-lang/pull/664), [#273](https://github.com/FREAK-lang-dev/Freak-lang/issues/273))
- *V4* builds `fib.push(fib[i - 1] + fib[i - 2])` and `seen.set("b", seen.length())`: the argument is finished before the list or map changes. A literal, `some(...)` or `or else` value that holds no loan no longer keeps what it read on loan, so `m = some(v.clone())` then `v = "z"` builds. ([#664](https://github.com/FREAK-lang-dev/Freak-lang/pull/664))
- *V4* no longer says that a tuple nested in a tuple contains itself. ([#664](https://github.com/FREAK-lang-dev/Freak-lang/pull/664))
- *V4* understands closures without parameters: `|| => n + 1` and `mut || { count += 1 }`, with the same capture checks as every other closure. They used to stop with "V4 cannot read this expression". ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648))

### Runtime

- The V3.5 runtime API moves from `freak-v3-runtime-api-11` to
  `freak-v3-runtime-api-12`: compiled programs call new helpers for lists of
  numbers and booleans. FREAK source and the ABI (`freak-v3-abi-1`) don't change, and
  standard library bundles that ask for level 11 still work. ([#634](https://github.com/FREAK-lang-dev/Freak-lang/pull/634))
- On Windows, `process::command_new("name")` searches `PATH` for `name.exe`, as it does on Linux and macOS. `freak` now finds a Clang that is only on `PATH`. Relative `PATH` entries and batch files are not searched. A name with `.exe` that no entry has still means the current folder, as before. ([#636](https://github.com/FREAK-lang-dev/Freak-lang/pull/636), [#622](https://github.com/FREAK-lang-dev/Freak-lang/issues/622))

### Standard library

- `std::time` has dates, time zones, durations and stopwatches, shaped after C#'s
  `DateTime`, `TimeSpan`, `TimeZoneInfo` and `Stopwatch`:
  `datetime_from_ms(ms).in_zone("Europe/Bucharest").format("dddd, dd MMMM yyyy HH:mm")`.
  Works on V3.5 and V4 on every platform, with the time zone database compiled in;
  the [guide](https://github.com/FREAK-lang-dev/Freak-lang/blob/main/docs/std-time.md) has a C# phrasebook. ([#630](https://github.com/FREAK-lang-dev/Freak-lang/pull/630))

### Hangar

- Two freak commands in the same project no longer collide: `freak run` right
  after an editor started a background check used to stop with "graph
  preparation is active or private cache lock is unavailable". The second
  command now waits its turn, up to 15 seconds. ([#627](https://github.com/FREAK-lang-dev/Freak-lang/pull/627))
- On Windows, `freak` and `hangar` work in a project that was made in an Administrator terminal. Windows makes the Administrators group the owner of such a folder, and *FREAK* refused to write `hangar.toml` and `hangar.lock` there. ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648), [#645](https://github.com/FREAK-lang-dev/Freak-lang/issues/645))

### CLI and developer tooling

- `build_cli.bat` builds `freak` from a source checkout on Windows again. It stopped at its first source file with "The system cannot find the file specified". ([#637](https://github.com/FREAK-lang-dev/Freak-lang/pull/637))
- `freak build`, `run`, `check` and `test` take `--v3.5`, the counterpart of `--v4`. ([#636](https://github.com/FREAK-lang-dev/Freak-lang/pull/636))
- `freak uninstall` removes FREAK completely with one command: the install, its
  build cache, the Hangar sign-in and the PATH entries. It lists everything and
  asks first (`--dry-run` only lists), hands Homebrew, Scoop and WinGet copies to
  their manager, and never deletes your projects. ([#625](https://github.com/FREAK-lang-dev/Freak-lang/pull/625))
- On Linux, `freak build` works below a folder you may enter but not list, such as Homebrew's build sandbox. It used to stop with "cannot inspect source's enclosing project directory". ([#636](https://github.com/FREAK-lang-dev/Freak-lang/pull/636))

### Editor integration

- The VS Code, Zed, Lite XL and Vim/Neovim plugins now come only from the
  [freak-editors releases](https://github.com/FREAK-lang-dev/freak-editors/releases/latest).
  FREAK releases used to attach a second copy under a different version number. ([#628](https://github.com/FREAK-lang-dev/Freak-lang/pull/628))

### Performance

- `std::http_server` does less work per request, and answers to pipelined requests
  go out together. Measured: On one core, 1.5x the requests a second without pipelining and 11x with 16 requests in flight per connection ([benchmarks/v35/stack_push.md](https://github.com/FREAK-lang-dev/Freak-lang/blob/main/benchmarks/v35/stack_push.md)). ([#634](https://github.com/FREAK-lang-dev/Freak-lang/pull/634))
- JSON documents parse, walk and serialize much faster and use far less memory.
  Results, errors and limits are unchanged. Measured: Parsing 65x to 416x faster on string-heavy documents and 3.2x on numbers, with peak memory down from 155-934 MB to 16 MB ([benchmarks/v35/stack_push.md](https://github.com/FREAK-lang-dev/Freak-lang/blob/main/benchmarks/v35/stack_push.md)). ([#634](https://github.com/FREAK-lang-dev/Freak-lang/pull/634))
- Short words, lists of numbers and booleans, and turning integers into words are
  faster in V3.5. `List<bool>` now takes one byte per element instead of eight. The
  short-word part is Linux x86-64 only. Measured: 4.3x on filling and dropping lists of short words with half the memory, 1.95x on boolean masks, 1.2x to 1.4x on short words and byte buffers ([benchmarks/v35/stack_push.md](https://github.com/FREAK-lang-dev/Freak-lang/blob/main/benchmarks/v35/stack_push.md)). ([#634](https://github.com/FREAK-lang-dev/Freak-lang/pull/634))

### Bug fixes

- V4 no longer refuses `time::now_ms() - started` (a `module::call()` followed by
  an operator and a name) as an unknown route constructor. ([#633](https://github.com/FREAK-lang-dev/Freak-lang/pull/633))

### Compatibility and migration

- The editor plugins are no longer attached to FREAK releases; download them from the freak-editors releases. ([#628](https://github.com/FREAK-lang-dev/Freak-lang/pull/628))
- V3.5 now requires the runtime with API marker `freak-v3-runtime-api-12` (was `freak-v3-runtime-api-11`). Upgrade the whole install; `freak doctor` flags a mismatch. ([#634](https://github.com/FREAK-lang-dev/Freak-lang/pull/634))
- `freak build`, `run`, `check` and `test` use *V4* for single files and for projects whose packages all say `edition = "alternative-4"`. A V3.5 script with statements outside `task main()` needs `--v3.5`, or a `task main()`. `FREAK_DEFAULT_COMPILER=v3.5` keeps V3.5 for a whole shell or CI job. See the [migration guide](docs/v4-migration.md). ([#647](https://github.com/FREAK-lang-dev/Freak-lang/pull/647))
- A whole number that doesn't fit its type, such as `pilot t: tiny = 300`, and an index that is not `int` or `uint` are now compile errors. They used to fail when the program ran, or not build at all. ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648), [#249](https://github.com/FREAK-lang-dev/Freak-lang/issues/249))
- `pop()` on an empty list now panics with `pop from an empty list` instead of `index -1 out of bounds (len 0)`. ([#610](https://github.com/FREAK-lang-dev/Freak-lang/pull/610), [#352](https://github.com/FREAK-lang-dev/Freak-lang/issues/352))
- Overflow, division by zero, failed conversions and bad text requests exit 101 (they used 1 or 134), and so does every panic of a program from `freak build --v4` (it used 134). ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648), [#250](https://github.com/FREAK-lang-dev/Freak-lang/issues/250))
- Calling a task declared in an `extern` block, or a C function pointer, outside `trust me` is now a compile error in V4. Put the call in `trust me "why it is safe" { ... }`. V3.5 and packages written for it are unchanged. ([#648](https://github.com/FREAK-lang-dev/Freak-lang/pull/648))
- A `when` or `check` arm written `pattern => result` is now an error in V4; write `pattern -> result`. It used to compile and match nothing. ([#631](https://github.com/FREAK-lang-dev/Freak-lang/pull/631))

## 0.16.2 "Afterburner"

Released 2026-12-25. Announcement: [docs/releases/v0.16.2.md](docs/releases/v0.16.2.md).

### V4 / Project 00-Unit

- V4's borrow checker now refuses a `lend` that outlives the block of the value it points to, and no longer loses track of a loan or a move when an inner binding reuses the same name. It also refuses to replace a value that the previous pass of a loop still lends, and to write through a `lend mut` that moved. Such programs compiled before and could read dead or freed memory, or stop with a word panic. ([#570](https://github.com/FREAK-lang-dev/Freak-lang/pull/570), [#324](https://github.com/FREAK-lang-dev/Freak-lang/issues/324))
- V4: a task named like a C function (`rename`, `read`, `exit`) no longer clashes with the C library. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- V4: `.clone()` works on lists, `maybe` and `result`, and `[value; N]` fills clone through your own `Cloneable` impl. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- V4 builds `std::ui` programs and the COCKPIT package, with the same output as V3.5. As in V3.5, only Windows has a window backend. Packages written for V3.5 (`edition = "alternative-3"`) keep V3.5's module rules when a V4 program uses them. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- V4 writes DWARF line tables on request: `freak build --v4 -g` (also `freak run --v4 -g`
  and `--emit-llvm -g`) gives every task a subprogram and every instruction its source
  file, line and column, imported modules and `std/` included, so `gdb`, `lldb` and
  `addr2line` show FREAK lines and backtraces. On macOS the `.dSYM` is
  written beside the program. Builds without `-g` are unchanged. ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- V4 now runs owned `dyn` values in `maybe` and `result`, as map values, and through task values and closures. `for each` over a `List<dyn D>` lends each item, and `xs[i]` can move one out. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- V4: `?`, `and` and `or` inside an index, a map key, a literal field or a store target run in source order and skip what they should skip. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608), [#274](https://github.com/FREAK-lang-dev/Freak-lang/issues/274), [#299](https://github.com/FREAK-lang-dev/Freak-lang/issues/299))
- `freak build --v4` (and `run`, `check`, `test`) builds projects with Git and registry packages: it resolves, fetches and verifies them as `freak build` does, with the same `hangar.lock`, store, `--locked`, `--offline` and `--frozen`, and it refuses a source file `hangar.toml` does not declare. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- `build_v4.py --incremental` now skips the whole back half of the compiler for
  modules an edit did not touch, not only their object files: their MIR, borrow
  check and code generation are reused too. Editing one module of a 21-module,
  14,500-line program rebuilds in about a fifth of the time of a clean build.
  Any error still comes from a full compile, so no message is lost. ([#565](https://github.com/FREAK-lang-dev/Freak-lang/pull/565))
- V4: array literals and fills go up to 4,096 slots, and one value may own up to 1,024 words (both were 256). ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- V4 can fill a fixed array with words or lists: `[[]; 3]`, `[""; 8]` or `[row; 4]` gives every slot its own copy. Task values can also take and give back lists. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- V4 can store a loan into a slot that already exists: `holder.0 = lend mut b`, `outer = inner`, a route reassigned to a case that holds a `lend`, array slots in a loop, and `mut` closures that store a loan of one captured value into another. The borrow checker keeps every owner such a slot may lend from frozen while the slot is used. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- V4's borrow checker now catches a value moved again by the next pass of a loop. Such programs compiled before and used an emptied value. `x = f(x)` in a loop stays valid, and a task stored in a variable can be called any number of times. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- The [V4 migration guide](docs/v4-migration.md) now covers everything that changes for a V3.5 program on V4 today, including using a word, list or shape after passing it to a task (refused by V4's borrow checker), `use std::...` for standard library calls outside bootstrap root mode, explicit `lend`, and the V3.5 methods V4 does not have yet. Every snippet in it is built and run on V4 in CI. ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- V4 modules may each have their own shape, route, doctrine, alias or constant of one name. `use tactics` (or `use tactics as t`) names a whole module, so its items are `tactics::engage`; `use dep` does the same for a Hangar package's exports; and any item, not only a task, can be imported under another name with `as`. ([#562](https://github.com/FREAK-lang-dev/Freak-lang/pull/562))
- V4: reading the result of a `mut` closure (`pilot n = step(1)`) no longer uses the closure up, so it can be called again. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- V4's compiler front end is about 9 to 13 times faster on programs of a thousand
  lines and more, and no longer slows down on very large files: on its own 96,000
  lines it went from over 15 minutes to under one. The packaged V4 engine is now
  built with optimization on, so `freak bootstrap-v4` takes about a minute longer. ([#565](https://github.com/FREAK-lang-dev/Freak-lang/pull/565))
- V4: `move` closures own the words, lists, shapes and boxes they take, `mut` closures can change them, and closures take and return word-owning shapes. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- V4: read a part of a value, or call a method on it, right where it is made: `make().name`, `make().tags[0]`, `P { x: 1 }.peek()`. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- Programs built by V4 run faster on integer division and on words. `int` `/`
  and `%` compile to a plain divide when the divisor is not 0 or -1 (a constant
  divisor becomes a multiply and shift), with the same error and exit status
  as before for division by zero and overflow. Joining words, `to_word` on an
  `int` and `contains` are faster in the V4 runtime. Measured: signed `int` `/` and `%` loops 2x to 3x faster at -O2 (the `ints` program, 40M iterations); the `words` program 0.84 s to 0.66-0.70 s; concat-heavy bootstrap code no longer rescans the growing word. Evidence: [benchmarks/v4/runtime_vs_v3.md](benchmarks/v4/runtime_vs_v3.md) ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- V4 now runs `Shared<T>` and `Weak<T>` handles inside shapes, tuples, arrays, routes, lists, map values, generic types and other handles. `Shared<dyn D>` works too, and `Shared::new(v)` works out its type by itself. A borrow view or a `SharedMut` guard can be passed on, called on, looped over and, for a guard, replaced as a whole. A `maybe` or `result` value can live in a box too. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- V4's borrow checker now catches a shape or one of its fields moved twice inside one statement, including inside an interpolated string. Such programs compiled before and stopped at run time with a word panic. ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556), [#270](https://github.com/FREAK-lang-dev/Freak-lang/issues/270))
- V4 builds `std::json_document` and `std::http_server`: every `json_document::` and `http_server::` builtin V3.5 types now runs on V4 with V3.5's output, so strict JSON documents and the bounded HTTP/1 server work through `use std::json_document::*` and `use std::http_server::*`. A V4 request word turns bytes that are not UTF-8 (an obs-text header value) into U+FFFD; the ByteBuffer calls keep the raw bytes. Native targets only. ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- V4 checks every standard library module with its borrow checker (Meiya), and all of them pass. `std::zip` now builds on V4. `use std::runtime`, and V3.5's `http_server::` and `json_document::` builtins, are now refused with a message that names them. ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- Methods can now take and give back `maybe` and `result` values in V4, including methods of generic types and doctrine methods, and tasks that do may also lend shapes, lists and word fields. Before, V4 only allowed this in plain tasks. (#275) ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- V4: `maybe` and `result` hold any payload (shapes that own words, lists, other `maybe`/`result` values, `Shared` handles) and can be a field, slot or list element anywhere. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- V4: `?` belongs to the call right before it, so `a + f()?` adds the unwrapped value. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- V4 has the V3.5 built-ins it was missing: `List::new`, `List::with_capacity` and `List::filled`, list `clear`, `capacity`, `contains` and `join`, `word.split` and `word.checksum`, the wrapping, shift and rotate methods on `int`, `ByteBuffer.byte_at` and `set_byte`, and `ask`. `word.to_num()` now works in every V4 file and gives back a `maybe<num>`. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- `when`, `check route` and `only on` now match a named value where it lives in V4, so `when self`, `when` on a lent word or route, and matching the same value twice all work. Only an arm that binds an owned part moves that part. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- V4 builds a `when` over a `word` with string literal arms
  (`when name { "Takeru" -> ... }`), which V3.5 already accepted; it used to
  stop with "native word operators require compiler-owned intrinsic
  identities". ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- Programs built with V4 that work on words run much faster. Short words no
  longer need their own allocation, string literals and single ASCII characters
  are never copied, and `a = a + b` (also on a shape's field) grows the word in
  place. The benchmarks went from 0.59 s to 0.15 s for word processing and from
  1.6 s to 0.27 s for JSON, level with V3.5 or ahead of it. ([#565](https://github.com/FREAK-lang-dev/Freak-lang/pull/565))

### Runtime

- Expanded the standalone Linux x86-64 `freak runtime compile` (R2F ABI-1) subset
  across the `c`, `llvm-text`, `llvm`, and `irbuilder` backends to support full
  wrapping/guarded 64-bit integer arithmetic, comparisons, short-circuit booleans,
  typed `int`/`bool` locals, structured control flow (`if`/`else if`/`else`,
  `repeat while`/`until`/`N times`/`with`, `break`, `continue`), and acyclic
  intra-module helper calls, plus experimental pure-FREAK scalar and UTF-8 modules
  under `freakc/runtime/experimental/`. Replaced the multi-process Python driver
  for `freak runtime compile` with a native in-process single-pass driver
  (`freakc/runtime/freak_r2f_native.inc`) and parallel multi-threaded LLVM /
  `posix_spawn` backend pools, keeping byte-for-byte identical `.o`/`.a` outputs
  and JSON `--report` receipts (**14.38x–37.63x** faster on embedded
  `irbuilder`/`llvm` across 1/16/32-module builds with zero child processes,
  **9.37x–14.88x** on 3-module builds, and **10.61x–15.03x** on 16/32-module
  external `c`/`llvm-text` builds). ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- Added explicit `--backend railgun --railgun-driver /abs/path/to/railgun` support
  to standalone Linux x86-64 `freak runtime compile` in both the native in-process
  driver (`freakc/runtime/freak_r2f_native.inc`) and reference Python coordinator
  (`freakc/runtime/runtime2freak/runtime_library.py`), lowering `-O0` through
  SLAMFIRE + MUZZLE (`--import`) and `-O2`/`-O3` through APFSDS + MUZZLE
  (`--import --release`) with parallel `posix_spawn` execution, strict `PATH`-free
  driver validation, and zero fallback to GCC, Clang, or embedded LLVM. Updated
  MUZZLE's ELF64 writer (`src/compiler/v4/railgun/muzzle.fk`) to omit empty
  optional sections and unused `STT_SECTION` symbols so RAILGUN objects pass
  unchanged ABI-1 admission. ([#559](https://github.com/FREAK-lang-dev/Freak-lang/pull/559))

### Standard library

- The bible's standard library section now says which listed APIs V3.5 and V4 have and which are still planned. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))

### CLI and developer tooling

- `freak about` now calls FREAK a "systems language with ownership" instead of
  "memory-safe", which stays off until V4 has earned it. ([#597](https://github.com/FREAK-lang-dev/Freak-lang/pull/597))
- `freak` and `hangar` now animate in a terminal: a pixel-art stage plays while
  builds, tests and package commands work, and `freak flex` shows every scene.
  Use `--reduced-motion` or `--no-animation` for a calmer view, `--motion=1000`
  for a finale after `build` and `check`, or set `FREAK_MOTION` as your default. ([#573](https://github.com/FREAK-lang-dev/Freak-lang/pull/573))
- Plain `freak` now shows the logo and where to start. `freak help` lists every
  command and flag, on an animated split-flap board. Hangar is its own
  command: `hangar`, which every install already includes. `freak hangar` still works
  and runs the same thing, but prints a note asking for the short form. ([#585](https://github.com/FREAK-lang-dev/Freak-lang/pull/585))
- A failed command now falls apart and comes back as a laughing skull under the
  full error (about 1.4 s, full motion only). The build stage has new running
  comments and gets angrier the longer a build takes, except while it compiles
  the runtime for the first time. `freak` opens with one of 16 logos at
  random, each its own gag: a cat holds it, it hangs upside down, it is missing, a
  skull bites it, a UFO takes the A. `FREAK_LOGO=<number>` pins one. ([#585](https://github.com/FREAK-lang-dev/Freak-lang/pull/585))
- Captain Tomoshi, FREAK's tsundere flight captain, joins the CLI when you ask for
  her with `--waifu` or `FREAK_WAIFU=1`. She reacts under the real result of
  builds, tests and Hangar commands, as a picture on terminals with Sixel and as
  pixel art elsewhere (`FREAK_WAIFU_ART=image|pixels` overrides the choice). ([#585](https://github.com/FREAK-lang-dev/Freak-lang/pull/585))
- `python3 tools/code_graph/ask.py callers parse_program` answers [code graph questions](tools/code_graph/README.md#agent-quick-start) from any directory without registering an MCP server or restarting the client. The first call in a checkout starts the build in the background and searches text until it finishes. New worktrees copy an existing graph. ([#567](https://github.com/FREAK-lang-dev/Freak-lang/pull/567))
- First-time graph setup can reuse verified GitHub Actions data from main and reindex only changed files and affected compiler units. ([#557](https://github.com/FREAK-lang-dev/Freak-lang/pull/557))
- Codex, Claude Code and Antigravity can now [set up the FREAK code graph](tools/code_graph/README.md#agent-quick-start) on first use. The helper builds a local index, registers the watcher when missing and can answer a query before the client reloads MCP tools. ([#557](https://github.com/FREAK-lang-dev/Freak-lang/pull/557))
- The [local code graph](tools/code_graph/README.md) can now trace transitive callers and query compiler-resolved calls for V3.5 and V4. The new `coverage` query shows which front ends checked each FREAK file. ([#557](https://github.com/FREAK-lang-dev/Freak-lang/pull/557))
- The [code graph](tools/code_graph/README.md)'s compiler `callers` and `impact` answers now say when files no compiler accepted contain matching calls, and where the first one is, instead of leaving those callers out silently. ([#567](https://github.com/FREAK-lang-dev/Freak-lang/pull/567))
- The [FREAK code graph](tools/code_graph/README.md) can now refresh automatically as tracked files change. Connected Codex and other MCP clients share the updated index without restarting. ([#557](https://github.com/FREAK-lang-dev/Freak-lang/pull/557))
- Source checkouts can build a local FREAK code graph and query declarations and candidate call sites over MCP. See [the setup guide](tools/code_graph/README.md). ([#557](https://github.com/FREAK-lang-dev/Freak-lang/pull/557))
- Builds made from `main` between releases now report the next patch as a
  prerelease (for example `freak 0.16.2-dev`) instead of claiming the last
  release. Release binaries still print exactly the released version. ([#586](https://github.com/FREAK-lang-dev/Freak-lang/pull/586))
- Dev releases: pre-release builds of `main` named like `0.17.0-dev.3`, for trying
  changes before the next release. Install one with `FREAK_RELEASE_TAG=<tag>`;
  the installers and `freak upgrade` still pick stable releases only. ([#566](https://github.com/FREAK-lang-dev/Freak-lang/pull/566))
- `freak doc file.fk --test` builds and runs the ```freak examples in your doc
  comments, like `cargo test --doc`. Each example is a program that imports
  the module it documents; it passes when it builds and exits 0. Mark a fence
  `ignore`, `no_run`, `compile_fail` or `should_panic` to change that, and
  start a line with `# ` to hide setup code from the page but keep it in the
  test. ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- `freak build` and `freak init` work again when FREAK is installed behind a
  link, as Scoop does with `current`, or on Linux below a directory you may enter
  but not list; 0.16.1 stopped with "STDLIB API MISMATCH". On Windows, `freak
  build --v4` now finds the LLVM-MinGW that WinGet or Scoop installed with FREAK. ([#591](https://github.com/FREAK-lang-dev/Freak-lang/pull/591))
- V3.5 `freak --version --verbose` (also `freak -V --verbose` and `freak version --verbose`) reports the compiler identity, expected and installed runtime/stdlib compatibility markers, resolved stdlib bundle, and internal cache and Hangar lock schemas without a native compilation probe. The V4 preview’s `freak v4 --version --verbose` reports its own compiled snapshot and wire identities, including HIR, MIR, Meiya, queries and 00-Unit. Plain version output is unchanged; future revision entries for named compatibility contracts must document their old and new identities, reason, and compatibility impact. ([#583](https://github.com/FREAK-lang-dev/Freak-lang/pull/583))

### Performance

- C backend builds no longer copy a word each time it is passed to a task. The
  call lends the caller's bytes, and only a task that keeps the word copies it.
  `word_to_int(array_get(..))` reads a cached value instead of parsing the digits
  again. Programs that pass long words around run much faster. ([#565](https://github.com/FREAK-lang-dev/Freak-lang/pull/565))
- `std::http_server` is faster: it parses each request in one pass, batches
  the responses to pipelined requests into fewer writes, and reads a declared
  request body straight into its buffer. New `http_request_gone(request)` tells
  a handler that its client has already hung up. Measured: one core, 256 connections: plaintext +42%, single-query db +14%, 16-deep pipelined plaintext 2.8x. Evidence: [benchmarks/v35/http_server_lane_ab.md](benchmarks/v35/http_server_lane_ab.md) ([#574](https://github.com/FREAK-lang-dev/Freak-lang/pull/574))
- Release archives now ship FREAK's C runtime already compiled for Linux, macOS
  and Windows (MinGW and MSVC Clang), so the first build of a program no longer
  waits for Clang to compile the runtime. `std::tls` programs gain the most. Measured: First `freak build` of hello: 11.4 s to 0.15 s on Linux x64, 8.1 s to 0.5 s on macOS (later macOS builds 4.7 s to 0.35 s), measured on GitHub runners ([run 51129782544](https://github.com/FREAK-lang-dev/Freak-lang/actions/runs/51129782544)). ([#579](https://github.com/FREAK-lang-dev/Freak-lang/pull/579))
- The V3.5 CLI now performs automatic two-tier demand-driven stdlib stripping by default for bundled payloads (`build`, `run`, `check`, and `transpile`), dynamically indexing top-level exports from the active std manifest before lexing and enabling per-task selective lowering on admitted modules without needing `--selective-stdlib`. Programs using `FREAK_HOME`, updated `hangar std` bundles, `--link`/`--lib-dir`, `use std::ffi`, `extern`, or dynamic `oni::summon(...)` names conservatively retain full stdlib lowering. ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- Programs built by V3.5 copy fewer words: lists, maps and copies share a word
  instead of cloning it, string literals are never released, `a + b + c`
  chains append into one growing word, and shape constructors fill their
  fields in batches. Measured: one core, 256 connections, showdown app: plaintext +23%, json +13%, single-query db +8%. Evidence: [benchmarks/v35/codegen_lane_ab.md](benchmarks/v35/codegen_lane_ab.md) ([#575](https://github.com/FREAK-lang-dev/Freak-lang/pull/575))

### Bug fixes

- `freak bootstrap-v4` in Git Bash on Windows can read the Git checkout again.
  Before, `--locked` skipped its check against the Git commit without saying so,
  and an unlocked bundle couldn't name the commit it was built from. ([#600](https://github.com/FREAK-lang-dev/Freak-lang/pull/600))
- On Windows, an `std::http_server` running several workers no longer leaves a client without an answer when two workers race for the same new connection: workers now accept one connection at a time. ([#611](https://github.com/FREAK-lang-dev/Freak-lang/pull/611))
- `freak run` no longer stops with a raw file error when another build replaces its run proof at the same moment; it refuses to launch and explains the shared output, as it does for any other replacement. ([#590](https://github.com/FREAK-lang-dev/Freak-lang/pull/590))
- `freak v4 --version` names the commit the bundled V4 was built from. Since
  0.16.0 it showed the pinned October commit of the locked bootstrap, although
  the release already contained a current V4. ([#581](https://github.com/FREAK-lang-dev/Freak-lang/pull/581))
- V4 `when` arms on a `word` decode escapes in the pattern: `"a\nb"` now matches
  a newline instead of silently falling through to `_`. An unknown escape or an
  `{interpolation}` in a pattern is refused with its own message. ([#558](https://github.com/FREAK-lang-dev/Freak-lang/pull/558))

### Compatibility and migration

- Pipes, CI and other tools keep the plain output. `FREAK_MOTION=off` or `--no-animation` turns the animations off in a terminal. ([#573](https://github.com/FREAK-lang-dev/Freak-lang/pull/573))
- Debuggers show no source lines inside FREAK's own C runtime when the packaged objects are used; build with `FREAK_RUNTIME_BUNDLE=off` to get them back. Your program's own lines are unaffected. ([#579](https://github.com/FREAK-lang-dev/Freak-lang/pull/579))
- Bundled stock V3.5 builds, runs, checks, and transpiles now strip unreferenced auto-loaded stdlib modules and uncalled tasks automatically; pass `--full-stdlib` or set `FREAK_STD_LOAD_ALL=1` to restore full stdlib loading and emission. ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556))
- V4 now refuses a loan that is used after the block that declared the lent value has ended. Declare the value outside that block, or clone what you need out of it. ([#570](https://github.com/FREAK-lang-dev/Freak-lang/pull/570), [#324](https://github.com/FREAK-lang-dev/Freak-lang/issues/324))
- V4 no longer reads packages from `hangar_modules/`; run `hangar install` or `hangar update`, or let `freak build --v4` fetch them. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- `[v; N]` over a shape with your own `Cloneable` impl now calls your `clone` for every slot after the first, unless the shape is `Copy`. V4 used to copy the first value into every slot. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607), [#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))
- V4 now refuses two uses it used to accept: writing through a `lend mut` after it was moved to another binding, and rewriting a value in a loop while a loan taken in the previous pass is still read. Take a new loan, or clone what you need out of the old one. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- V4 now refuses a loop that would move the same shape, handle, `dyn` value or field again on its next pass. Clone or lend it, or store a new value before the pass ends. ([#607](https://github.com/FREAK-lang-dev/Freak-lang/pull/607))
- V4 now refuses a statement that uses a value again after moving it, such as `hull(ship) + hull(ship)`. Clone the value for the first use, or let the task take it as `lend`. ([#556](https://github.com/FREAK-lang-dev/Freak-lang/pull/556), [#270](https://github.com/FREAK-lang-dev/Freak-lang/issues/270))
- V4 used to apply the `?` in `a + f()?` to the whole sum. ([#608](https://github.com/FREAK-lang-dev/Freak-lang/pull/608))

## 0.16.1 "Afterburner"

Announcement: [docs/releases/v0.16.1.md](docs/releases/v0.16.1.md).

### Language and syntax

- Bitwise operators `& | ^ ~ << >>` and their compound forms `&= |= ^= <<= >>=`
  work on `int`, with Rust's precedence, plus `0x`/`0b` integer literals with
  `_` separators, in V3.5 and V4.
- `int` gains bit-level methods for hashing and crypto code: `wrapping_add`,
  `wrapping_sub` and `wrapping_mul` (two's-complement, never trap, unlike
  `+ - *`), `shr_logical(n)` (zero-filling right shift) and `rotate_left(n)` /
  `rotate_right(n)`. V3.5 only; V4 follows in a later release. ([#464](https://github.com/FREAK-lang-dev/Freak-lang/issues/464), [#465](https://github.com/FREAK-lang-dev/Freak-lang/issues/465))
- String interpolation takes expressions, not just names: `"{n * 2}"`,
  `"{xs[0]}"`, `"{process::args_count() > 0}"`. Parse errors inside a brace
  point at the exact column in the string; type errors point at the line. V3.5. ([#345](https://github.com/FREAK-lang-dev/Freak-lang/pull/345), [#171](https://github.com/FREAK-lang-dev/Freak-lang/issues/171), [#280](https://github.com/FREAK-lang-dev/Freak-lang/issues/280))
- V3.5 adds `list.min_by("field")` and `list.max_by("field")` for lists of
  shapes. Select by an `int` or `num` field and get the whole shape back. Ties
  keep the first element, and calling either method on an empty list panics. ([#362](https://github.com/FREAK-lang-dev/Freak-lang/pull/362))
- `0x` and `0b` literals now take all 64 bits as `int`'s two's-complement bit
  pattern, so `0x8000_0000_0000_808A` or `0xFFFF_FFFF_FFFF_FFFF` (`-1`) can be
  copied straight from a spec. Decimal literals keep the signed range. V3.5 and V4. ([#466](https://github.com/FREAK-lang-dev/Freak-lang/issues/466))

### V3.5 compiler

- Using a keyword as a name now says so ("'done' is a FREAK keyword ... so it
  can't be used as a variable name"), and `List<List<T>>` says nested lists
  are V4 instead of a cascade of `>` errors. ([#345](https://github.com/FREAK-lang-dev/Freak-lang/pull/345), [#280](https://github.com/FREAK-lang-dev/Freak-lang/issues/280))
- Rejecting a reserved word as a name (`pilot result = 1`) is now one error: later
  uses of that name, including inside `{...}` interpolation, are no longer reported
  again, and errors inside an interpolation quote the real source line. ([#357](https://github.com/FREAK-lang-dev/Freak-lang/pull/357))
- On native Linux, V3.5 `freak build --no-clang-debug` uses Clang `-g0` for generated C and runtime sources. This reduces debugger and source-level stack trace detail. FREAK still emits its usual LLVM metadata and leaves debug data in supplied objects alone.
- On native Linux, V3.5 `freak build --parallel-probes` lets the runtime cache query Clang's version, resource directory and target concurrently. Use it with drivers that support simultaneous queries. Sequential queries remain the default.
- Buffer C and LLVM intermediate output and publish complete artifacts atomically. ([#375](https://github.com/FREAK-lang-dev/Freak-lang/pull/375))
- V3.5 move errors now point to both the invalid use and an earlier transfer
  on a path that reaches it. An immutable assignment that the type checker
  already rejected is no longer repeated by the strict borrow checker. ([#366](https://github.com/FREAK-lang-dev/Freak-lang/pull/366))
- Add an opt-in Linux size profile for build and run that discards unused native sections. ([#376](https://github.com/FREAK-lang-dev/Freak-lang/pull/376))

### V4 / Project 00-Unit

- V4 compiles `PLUS ULTRA`, `NAKAMA`, `FINAL FORM` and `TSUNDERE` with the bible
  5.4 formulas on `int` and `num` (and `TSUNDERE` on `bool`). A build that uses
  `FINAL FORM` prints `...FINAL FORM activating. Please stand by.`
- V4: a zero-filled fixed array with more than 256 slots, such as
  `[0; 65536]`, no longer crashes Clang at `-O0`. V4 now writes these fills
  as a single memset.
- V4 compiles the bitwise operators `& | ^ ~ << >>`, their compound forms and
  `0x` / `0b` literals natively, with V3.5's results (shift counts use their low
  six bits; `|>` stays V4's loosest operator). `.to_num()`, `.to_int()`,
  `.to_uint()` and `.to_tiny()` now convert between `int`, `uint`, `tiny` and
  `num` in V4, trapping when a value does not fit. ([#414](https://github.com/FREAK-lang-dev/Freak-lang/pull/414))
- `freak build --v4` finds the standard library: the bundled V4 compiler reads `use
  std::...` modules from `FREAK_HOME/std` when it has a `std.toml`, else from the `std/` of
  the install it ships in. Before, every file-backed std module (all but the `std::mem`
  and `std::ffi` facades) stopped at `unknown standard module`.
- V4 now accepts the call prefixes `knowing this will hurt,`, `sadly` and
  `for science,` at the start of a call statement or a `when` arm; the call
  runs as usual. A prefix inside an expression or before something that is not
  a call is an error that names it.
- `freak build --v4` and `freak run --v4` take V3's optimization profile flags (`--lto`, `--flto`,
  `--lto=thin|full|off`, `+03`, `--size-sections`), and `freak build --v4 --target=TRIPLE` now links a
  native program for that target when Clang has a sysroot for it (for example arm64 Linux from x86-64).
- `freak build --v4`, `freak run --v4` and `freak check --v4` without a file build the entry a
  `hangar.toml` project declares (`--manifest-path=PATH` picks the manifest), and `freak test --v4`
  builds and runs each project test with the V4 compiler. Projects with package dependencies are
  refused by name until V4 loads Hangar packages.
- `freak build`, `freak run` and `freak check` take `--v4` to compile one file with the bundled V4
  compiler, passing `-o`, `--opt=N`, `--target=TRIPLE` and `--emit-llvm` through; V4 errors now print
  as `file:line:col` with the source line and carets. V4 keeps the strict root scope (bible 17.4):
  a V3-style script with top-level statements gets a note pointing at `task main()` or `--bootstrap-root`. ([#418](https://github.com/FREAK-lang-dev/Freak-lang/pull/418))
- V4 builds V3.5's counted loops: `for each i in a..b` (with `..=` and
  `step`), `repeat N times with i` and C-style `for (pilot i = 0; i < n; i += 1)`.
  They behave as in V3.5: bounds evaluate once, the index cannot be
  reassigned, and a step that is not positive stops the program with
  `range step must be positive`.
- V4 now closes blocks with `done`, as the bible promises: a `done` at the start
  of a line closes the innermost block, and a block header written without `{`
  (`task`, `if`, `else`, `repeat`, `for each`, `when`, ...) opens a block that a
  `done` at the same indentation closes. A `done` after code on its line is an
  error.
- V4 now compiles `eventually` blocks: each body runs as its scope exits, newest
  first, on falling off the end, `give back` (after the value is computed),
  `break` and `continue`, in the same order as V3.5. `eventually if cond { }`
  works too. `?` while an eventually body is pending is not supported yet and
  says so.
- V4 now compiles `foreshadow pilot x = value` and `payoff x` /
  `payoff { a, b }`. A foreshadowed binding works like any `pilot` binding, and
  a payoff that names something no foreshadow set up is an error.
- V4 builds load Hangar packages: the project's `hangar.toml` names its
  `[modules]` and `[dependencies]`, path dependencies and packages installed
  under `hangar_modules/` are read, and `use geo_kit::{area, perimeter as edge}`
  selects what a package's `[exports]` publishes. Git and registry packages
  from Hangar's store and namespace imports (`use dep`) are not loaded by V4
  yet and are refused by name.
- V4 now takes V3.5's 0.16.1 additions: `{expr}` interpolation, `word.byte_at(i)`,
  `word.code()`, `chr(code)`, `num.to_fixed(digits)`, `io::write` and
  `io::write_err`, with V3.5's results. Using a word that V3.5
  reserves (such as `back`, `done` or `eventually`) as a value or
  binding name gets V3.5's "'x' is a FREAK keyword" error.
- V4 now compiles `isekai { ... } bringing back { a, b }`: the block starts in a
  fresh scope that cannot see the enclosing variables, and the names it brings
  back become variables of the enclosing scope. Bringing back something the
  block does not declare, or leaving the block with `give back`, `break` or
  `continue`, is an error that says so.
- `launch(package)` now stops at its package in V4: every module of the package
  can import the item, and a dependent that selects it through the package's
  `[exports]` is refused (`imported item is package-private`).
- V4 now folds `size_of<T>()` and `align_of<T>()` in root `fixed pilot`
  constants, array lengths and repeat counts when every supported target gives
  the same answer, and refuses a target-dependent one (anything holding a raw
  pointer) by name. Native V4 programs can also read integer and `true`/`false`
  root constants, which used to stop at code generation. ([#415](https://github.com/FREAK-lang-dev/Freak-lang/pull/415))
- V4 lists have `xs.pop()`, which removes and gives back the last element as
  V3.5 does. Popping an empty list stops the program with
  `index -1 out of bounds (len 0)`.
- V4 builds programs that span several files: `use tactics::{engage, Formation}`,
  `use tactics::*`, `use util::math::{double}` and `use std::math` load the
  module's file (beside the entry file, or under std/), and modules may import
  each other. `launch`, `launch(universe)` and `launch(package)` parse; only
  launched items can be imported, and unlaunched tasks of a multi-file build get
  internal linkage. Modules still share one namespace, and Hangar packages are not
  loaded yet: both are refused by name.
- V4 gives tasks module scopes: each module of a multi-file build may have its
  own private `helper`, a local may reuse another module's private task name,
  and two modules may launch the same name (import one under another name with
  `as`). Such tasks get module-qualified symbols (`ops::alpha::helper`). Types,
  constants and globals still share one namespace across modules.
- Owned and boxed `dyn Doctrine` values compile natively, and so do drops of
  discarded route and dyn-holding values and scalar projections out of
  word-owning call results. Other drop cases are still refused by name. ([#332](https://github.com/FREAK-lang-dev/Freak-lang/pull/332))
- In bootstrap root mode, V4 now builds root pilots that are shapes, tuples or
  fixed arrays holding words (`pilot hero = Hero { name: "Takeru" }`): a read
  copies the global and a write frees the old words. Globals holding lists,
  maps or handles are still refused by name.
- The bundled V4 compiler now ships its runtime precompiled for the host, so a default
  `freak build --v4` links in well under a second instead of compiling the C runtime on every build.
- V4 can build a V3-style script: `build_v4.py --script-root` (compiler root mode
  `script`) runs the entry file's root statements and root `pilot`s as the
  program, with no `task main`. Unlike `--bootstrap-root`, everything else stays
  strict V4: imported modules keep declarations-only root scope, and std comes in
  through `use`.
- V4 builds programs that use `std::algorithm` and prints exactly what V3.5
  prints for them. V4 now accepts V3.5's bare `extern task f(x: int) -> int`
  runtime bridges, V3.5's `array_new`/`array_get`/... word-array handles in
  every file, `word_builder::*` and `List.reserve(n)`. The borrow checker no
  longer refuses a word declared, used and moved inside one loop when another
  loop follows it.
- V4 builds programs that use `ByteBuffer`, `std::random` and `std::crypto`
  and prints exactly what V3.5 prints for them. `ByteBuffer::new()`,
  `ByteBuffer::with_capacity(n)` and every V3.5 buffer method work, copies of a
  buffer name the same buffer as in V3.5, and `w.byte_length()` counts a
  word's UTF-8 bytes.
- `std::http` on V4 keeps a UTF-8 character that a chunked reply splits across
  two chunks: the response is read and dechunked as bytes before it becomes
  text, where it used to come out as U+FFFD.
- V4 builds programs that `use std::json` or `use std::http`, including strict
  files: standard library modules keep V3.5's root `pilot` state, while your own
  files still follow the strict rules. Both modules now count bytes, so JSON with
  non-ASCII text and HTTP bodies with UTF-8 (`Content-Length`, chunked replies)
  come out the same on V3.5 and V4.
- V4 builds programs that use `std::math`, `std::math3d`, `std::convert`,
  `std::version` and `std::test` and prints exactly what V3.5 prints for them.
  V4 gains V3.5's `math::sqrt`/`pow`/`sin`/`cos`/`tan`/`floor`/`ceil`, word
  ordering (`<`, `<=`, `>`, `>=`, byte by byte), `trim()`, `replace(old, new)`,
  `repeated(count)`, `time::now_ms`/`monotonic_ns`/`sleep`, `process::pid`/`exit`/`platform_name`/`env`
  and `fs::write`/`append`/`exists`/`delete`. Other
  V3.5 builtins such as `fs::list_dir` are refused by name.
- V3-shaped scripts built with `--bootstrap-root` can call the std prelude
  again: a call to `std_abs`, `int_to_hex`, `ver_compare` or another task of
  V3.5's always-loaded std modules, with no `use`, joins that std module, as
  V3.5 does. A task the script declares itself wins. Strict V4 files still
  import std names with `use std::...`.
- V4 builds programs that call V3.5's `fs::make_dir`, `fs::list_dir`,
  `process::exec`, `process::exec_capture`, `process::set_env`,
  `process::input`, `process::executable_path`, `process::stdout_is_terminal`
  and `process::platform_is_windows`, and V3.5's `process::command_*`
  tickets (configure, spawn or run, feed stdin, capture or inherit output)
  and the checked file system calls (`fs::*_checked`, `fs::*_ticket`,
  `fs::result_*`, `fs::canonical_path`, `fs::sha256_bytes`,
  `fs::read_checked`) and the TCP calls (`tcp::socket_*` and the legacy
  `tcp::connect` / `send` / `recv`), with V3.5's results. V4 flushes what the program printed before it runs a
  shell command, so the command's output always comes after it.
  `fs::read_checked` needs the built-in `fs::read`: a file that declares or
  imports its own `fs::read` gets a named error and must rename it.
- `std::string` builds on V4: `use std::string::{string_reverse}` and the other
  `string_*` tasks no longer stop at `unsupported word literal escape`. Output matches
  V3.5's, except that lengths, pad widths and offsets count V4 word units (scalars).
  `string_reverse` and `string_char_count` now read byte values instead of `"\x80"`
  byte-escape literals, so the same std file serves both compilers; V3.5's results,
  malformed UTF-8 included, are unchanged.
- `std::tls` works on V4: V4 builds link the TLS runtime (vendored mbedTLS) into programs
  whose module declares a `freak_tls_*` symbol, as V3 links it for programs that use
  `std::tls`, so they no longer stop at link time with undefined `freak_tls_*` symbols.
  The V4 bundle made by `freak bootstrap-v4` ships these units and links them only for
  such programs; other programs link exactly as before. All 24 programs of the V3 test
  suite's parity contract now pass on V4 (the other 3 are programs V3.5 itself rejects).
- V4 fixes from review of the surface features. A sign after `NAKAMA` or
  `PLUS ULTRA` now belongs to the right operand (`3 PLUS ULTRA -2` is 15).
  `PLUS ULTRA` accepts a call on its left. Anime operators that read an operand
  twice nest at most 8 deep, with a named error instead of a very long compile.
  `eventually` bodies keep a given-back word field readable, stop at a body
  that panics, and give a closure each exit's own copy of the body's locals.
  A binding named `each` and a program's own `fs::result_*` task compile again.
- V4 now builds more V3-shaped scripts: unannotated root pilots take their
  initializer's type (`pilot b = a + 2`), root pilots may hold shapes, tuples
  and fixed arrays of plain values, `fixed pilot` constants of any type can be
  read, and `for each` walks fixed arrays. `say h.m()` with a by-value `self`
  method and rewriting a word right after `w.length() + 1` are no longer
  refused by Meiya.
- V4 programs can call `word.to_upper()`. It uses Unicode 17 default full
  uppercase (`"straße".to_upper()` is `"STRASSE"`), like V4's `to_lower()`.

### Runtime

- V3.5: an out-of-bounds array or `List` index now reports where it happened:
  file, line and column, the source line with the access underlined, the array's
  name, the index, the length and valid range, and the task, the same on the C
  and LLVM backends at every `--opt` level. Successful accesses cost one extra
  instruction and no allocations. Thanks to our primary human developer, whose
  report about untraceable failures in programs with several arrays started it. ([#353](https://github.com/FREAK-lang-dev/Freak-lang/pull/353))
- Inside an oni, `http_server::next_request` now parks instead of blocking the thread, and several requests can be out at once, each answered from its own oni (akuma's hyakki mode relies on this). Finished oni stacks are reused instead of being unmapped. Going past the ~32,000 live-oni limit on Linux, or running off an oni's stack, now prints a message that says what happened. ([#398](https://github.com/FREAK-lang-dev/Freak-lang/pull/398))
- On Windows, a GUI program (one with no console of its own) that starts a
  console program with `process::command_spawn`/`command_run` no longer opens
  a console window for the child. Programs that have a console behave as before.
- V3.5 word indexing errors report the attempted byte index and valid bounds,
  or explain that an empty word has no valid byte indexes. ([#392](https://github.com/FREAK-lang-dev/Freak-lang/pull/392))

### Standard library

- `word.byte_at(i)` and `word.code()` read byte and character values, `chr(n)`
  is available to every program, `num.to_fixed(digits)` formats numbers, and
  `fs::stat_checked` results expose the file modification time through
  `fs::result_modified_ms`. V3.5. ([#345](https://github.com/FREAK-lang-dev/Freak-lang/pull/345))
- `ByteBuffer.byte_at(i)` and `ByteBuffer.set_byte(i, v)` read and overwrite a
  byte in place without moving the cursor, bounds-checked through the usual
  sticky status. V3.5 only; V4 follows in a later release. ([#467](https://github.com/FREAK-lang-dev/Freak-lang/issues/467))
- `std::http_server` exposes the peer address and supports byte ranges and
  conditional file responses. File streaming uses `sendfile` on macOS and Linux. ([#329](https://github.com/FREAK-lang-dev/Freak-lang/pull/329))
- `say_err` prints a line to stderr, and `io::write` / `io::write_err` print
  without a newline (stdout is flushed), for prompts and progress output. V3.5. ([#345](https://github.com/FREAK-lang-dev/Freak-lang/pull/345))
- `std::http` and `std::json` no longer drop the character that follows a
  malformed UTF-8 byte: `\xc3AZ` now reads as U+FFFD, `A`, `Z` instead of
  U+FFFD, `Z`.
- The V3.5 TLS runtime uses Everest for X25519 and supports TLS 1.3 session
  ticket resumption with PSK and ephemeral key exchange. ([#344](https://github.com/FREAK-lang-dev/Freak-lang/pull/344))

### New and stabilized APIs

- Programs can now talk to a child process's standard input: `process::command_stdin_pipe(job)`
  before spawning, then `process::command_write(job, text)` (0 queued, -1 no pipe,
  -2 stdin closed, -3 over 64 MiB waiting), `process::command_stdin_pending(job)` and
  `process::command_close_stdin(job)`. Writes never block and a child that stops
  reading can't kill the program with SIGPIPE, so language servers and REPLs can run
  under `command_spawn` + `command_poll`. V3.5, C and LLVM backends, Windows and POSIX.
- `crypto_wipe(buffer)` in `std::crypto` zeroes every byte a `ByteBuffer` holds
  (its whole capacity) and empties it, with stores the compiler can't optimize
  away, so keys, passwords and random bytes don't outlive their use. V3.5. ([#463](https://github.com/FREAK-lang-dev/Freak-lang/issues/463))
- `ui::draw_pixels(window, x, y, width, height, pixels)` (and `Canvas.draw_pixels`)
  copies a block of RGBA bytes from a `ByteBuffer` into the window, clipped like
  every other draw call. A package that paints its own antialiased frame can now
  show it in a native window, a band at a time if it wants to stay small. V3.5,
  Windows backend. ([#411](https://github.com/FREAK-lang-dev/Freak-lang/pull/411))
- `ui::move_pixels(window, x, y, width, height, dx, dy)` (and `Canvas.move_pixels`)
  moves what the window already shows in a rectangle. The frame keeps its pixels
  between frames, so a scrolled view can move its content and repaint only the
  strip that scrolled in. Overlap-safe, clipped like every other draw call.
  V3.5, Windows backend.

### Compilation targets and platform support

- V4 can build for `wasm32-unknown-wasip1` with a WASI preview 1 runtime. ([#328](https://github.com/FREAK-lang-dev/Freak-lang/pull/328))
- V4 wasm32 modules can read files: `fs::read` resolves paths against the
  directories the WASI host grants (`wasmtime --dir`, or `--dir` on
  `run_wasi.mjs`) and behaves as it does natively inside them. The wasm runtime
  also reads the WASI environment, clocks and random source, ready for the V4
  std surfaces that will use them. ([#410](https://github.com/FREAK-lang-dev/Freak-lang/pull/410))

### Hangar

- Hangar packages can call C: a dependency's `extern [C, link=...]` and
  `extern [C, load=...]` blocks build once its hangar.toml lists each library
  in a new `[native]` table (`sqlite3 = "link"`), so every package shows the
  native libraries it uses. Two packages and the app can bind the same C symbol.
- A Hangar project's own sources (its entry and modules) can now declare
  `extern [C, ...]` blocks, so an app built with `freak build` in a project can
  call C libraries. Dependencies still can't: two packages could bind the same
  C symbol.
- A manifest that declares both `foo-bar` and `foo_bar` is refused when the
  graph is built, since both would import as `foo_bar`. Before, the first
  build picked one and wrote a lock the next run rejected. ([#354](https://github.com/FREAK-lang-dev/Freak-lang/pull/354), [#198](https://github.com/FREAK-lang-dev/Freak-lang/issues/198))
- Version constraints follow Cargo and npm for 0.x packages: a bare version
  means the same as a caret, and shortened carets treat missing parts as
  wildcards (`^0` is `<1.0.0`, `^0.0` is `<0.1.0`, `^1.4` is `<2.0.0`). ([#354](https://github.com/FREAK-lang-dev/Freak-lang/pull/354), [#205](https://github.com/FREAK-lang-dev/Freak-lang/issues/205), [#206](https://github.com/FREAK-lang-dev/Freak-lang/issues/206))
- `hangar auth logout` only forgets the local sign-in once the registry
  confirms the session is revoked (or already gone). If the registry can't be
  reached, the sign-in is kept so you can retry, and the command exits 1.
  `hangar auth logout --local` forgets it without asking the registry. ([#354](https://github.com/FREAK-lang-dev/Freak-lang/pull/354), [#199](https://github.com/FREAK-lang-dev/Freak-lang/issues/199))
- `hangar outdated` reads `hangar.lock` directly, so it works on a fresh clone
  before anything is installed. It only offers updates your constraints allow
  and lists newer releases outside them separately. `hangar update <name>`
  fails when no dependency has that name instead of reporting success. ([#354](https://github.com/FREAK-lang-dev/Freak-lang/pull/354), [#201](https://github.com/FREAK-lang-dev/Freak-lang/issues/201), [#202](https://github.com/FREAK-lang-dev/Freak-lang/issues/202), [#203](https://github.com/FREAK-lang-dev/Freak-lang/issues/203))
- The first time Hangar fetches a registry version, it checks the archive against the sha256 the registry published for it, before the lock pins that hash. `hangar publish` takes `--ai-review` or `--no-ai-review` and prints the archive's sha256. When a version is held for review, it says so and gives a status link. When the registry refuses an archive, it lists every problem. ([#356](https://github.com/FREAK-lang-dev/Freak-lang/pull/356))
- `hangar search <words>` finds packages on the registry by name or description,
  and `hangar tree` draws the locked dependency graph from `hangar.lock`
  (packages already shown are marked `(*)`). ([#355](https://github.com/FREAK-lang-dev/Freak-lang/pull/355))
- `hangar publish` checks `project.version` against strict SemVer 2.0.0 (three
  numeric parts, no leading zeros, valid pre-release and build identifiers)
  before packing anything. `std::version` gains `ver_valid_strict`. ([#354](https://github.com/FREAK-lang-dev/Freak-lang/pull/354), [#204](https://github.com/FREAK-lang-dev/Freak-lang/issues/204))

### CLI and developer tooling

- When another build replaces `freak run`'s output before launch (for example
  `freak run x.fk` and `freak run x.fk --c` at the same time), the refusal now names
  the output file, explains that both backends share it, and shows the `-o` command
  that keeps concurrent builds apart. The safety check itself is unchanged. ([#357](https://github.com/FREAK-lang-dev/Freak-lang/pull/357))
- `freak version` on a build from source says `0.16.1-dev` (or
  `-dev+<sha>` when the builder stamps one); only release builds print the bare
  version, so "tested on 0.16.1" means the release. ([#355](https://github.com/FREAK-lang-dev/Freak-lang/pull/355))
- Hovering a shape field in freak-lsp (its declaration, a `Pilot { name: ... }`
  literal key, or an access like `p.name` or `p.engine.thrust`) now shows the
  field's type, instantiated for generic shapes, and its `---` doc comment.
  Go to definition on those uses jumps to the field.
- `freak doc` generates HTML documentation (and `doc.json` with `--json`) from
  the V4 front end. Write `---` above an item and `--!` at the top of a module;
  bodies are Markdown with `[name]` links that resolve to real items.
- Editor hover (freak-lsp and the V4 editor service) now shows the `---` doc
  comments written above a task, shape, route, doctrine or other item.
- Reduce Linux TAR download size by storing one compiler binary and an ordered Hangar alias.
- `freak run`, `freak build` and `freak doctor` now check Clang before building and say
  the same thing about it: not found, `FREAK_CLANG` pointing nowhere, not runnable,
  not reporting a Clang version, or too old, each with the install command for your
  platform. `freak run` without Clang no longer fails with "process command: empty or
  NUL-containing OS argument". FREAK still never installs Clang unless you run
  `freak doctor --fix`. ([#357](https://github.com/FREAK-lang-dev/Freak-lang/pull/357))
- The opt-in standalone runtime builder supports embedded textual LLVM and
  native IRBuilder on Linux x86-64 at O0, O2 and O3, without invoking a Clang
  driver. The default C provider and application build defaults are unchanged. ([#386](https://github.com/FREAK-lang-dev/Freak-lang/pull/386))
- `freak runtime compile` builds checked standalone ABI-1 objects and static
  libraries on Linux x86-64. It is opt-in and does not change application builds. ([#384](https://github.com/FREAK-lang-dev/Freak-lang/pull/384))
- The Homebrew formula installs the bundled V4 compiler and the `freak init` templates, and its
  `brew test` builds a program with `freak build --v4`.

### Editor integration

- Compiler releases include four editor packages with updated FREAK syntax and
  Kamishibai `.koma` highlighting. VS Code discovers `freak lsp`, keeps the
  Python fallback, and adds Hangar search and dependency-tree commands. ([#405](https://github.com/FREAK-lang-dev/Freak-lang/pull/405), [freak-editors#14](https://github.com/FREAK-lang-dev/freak-editors/pull/14), [freak-editors#15](https://github.com/FREAK-lang-dev/freak-editors/pull/15), [freak-editors#16](https://github.com/FREAK-lang-dev/freak-editors/pull/16), [freak-editors#17](https://github.com/FREAK-lang-dev/freak-editors/pull/17), [freak-editors#18](https://github.com/FREAK-lang-dev/freak-editors/pull/18), [#399](https://github.com/FREAK-lang-dev/Freak-lang/issues/399))
- Release archives ship `freak-lsp`, the native language server, in `v4/`.
  `freak lsp` starts it over stdio, so editors can use `["freak", "lsp"]` when
  `freak-lsp` itself is not on PATH. ([#355](https://github.com/FREAK-lang-dev/Freak-lang/pull/355))
- `freak-lsp` clears out-of-date V3.5 checks after edits and tags diagnostics with
  the editor’s document version. Live V4 diagnostics clear when their buffer
  changes and rerun when typing in that buffer settles.
  V3.5 parser reports include the suggested correction and a narrower source range. ([#401](https://github.com/FREAK-lang-dev/Freak-lang/pull/401))
- `freak-lsp` now suggests typed fields and methods as you type after a dot on
  a local, parameter, or string literal. Set `initializationOptions.languageVersion`
  to `"v4"` to include preview completions such as `List.get` and named arguments.
  Shipping V3.5 mode includes `word.trim`, `split` and `replace`, and scalar
  `List.contains` and `join`. Partial member names narrow the suggestions. ([#402](https://github.com/FREAK-lang-dev/Freak-lang/pull/402))
- `freak-lsp` shows parameter hints for ordinary task calls with matching
  parentheses, including parameter types and borrow modes, the return type, and
  the active argument as you type. ([#400](https://github.com/FREAK-lang-dev/Freak-lang/pull/400))
- `freak lsp --version` reports the bundled language server's release version.
  Editors can use it to discover the server and detect a mismatched installation. ([#393](https://github.com/FREAK-lang-dev/Freak-lang/pull/393))

### Performance

- V3.5 `ByteBuffer.write_byte` stores the byte in place when the buffer has room,
  so byte-at-a-time writers (hashes, encoders, protocol framing) run faster on
  both backends. Measured: Kekkai HMAC-SHA-256 on LLVM -O3 (callgrind instructions): 6.79 M -> 3.41 M, ML-KEM-768 keygen + encaps + decaps 23.4 M -> 19.4 M ([measurements](https://github.com/FREAK-lang-dev/Freak-lang/pull/507)).
- V3.5 list indexing is cheaper. `xs[i]` and `xs[i] = v` (and `xs[i] += v`)
  on a list binding, with an index and value built only from int/bool
  literals, bindings, built-in operators and other such reads, no longer
  take and drop a reference to the list around the access: one runtime
  call instead of three, on both backends. Stores into `List<int>` and
  `List<num>` (and `push`) also skip the element copy and drop. Measured: Kekkai on LLVM -O3 (callgrind instructions): Argon2id (1 MiB, 1 pass) 218 M -> 104 M, ML-KEM-768 keygen + encaps + decaps 32.0 M -> 23.9 M; C backend alike ([measurements](https://github.com/FREAK-lang-dev/Freak-lang/pull/503#issuecomment-7673717519)).
- V3.5 `xs.push(v)` on a list binding with a plain value no longer takes and
  drops a reference to the list around the push: one runtime call instead of
  three, on both backends. "Plain" (for pushes, `xs[i]` and `xs[i] = v`) now
  also covers the int bit methods (`wrapping_add`, `shr_logical`,
  `rotate_left`, ...) on plain operands and ByteBuffer reads on a ByteBuffer
  binding (`read_byte`, `read_int`, `byte_at`, `length`, ...).

  Fixed on LLVM: `xs.push(f())` where `f` rebinds `xs` stopped with "invalid
  or released container handle"; it now behaves like the C backend (the push
  goes to the list `xs` named when the call started). Measured: Kekkai ML-KEM-768 keygen + encaps + decaps on LLVM -O3 (callgrind instructions, net of the driver): 17.2 M -> 15.7 M; C backend alike ([measurements](https://github.com/FREAK-lang-dev/Freak-lang/pull/503#issuecomment-7673717519)).
- `freak run` checks that a cached binary is still fresh much faster. Runtime and
  std files are hashed in process instead of starting one `sha256sum` or
  `certutil` per file, `PATH` is searched without a shell per entry, and what the
  compiler, linker and runtime probes proved is kept between runs and re-checked
  by file stamps (`FREAK_RUN_TOOL_FACTS=off` proves it every run instead). Measured: cache-hit `freak run` of a small program on Linux: 5.0 s -> 0.08 s ([measurements](https://github.com/FREAK-lang-dev/Freak-lang/pull/439#issuecomment-7475488763)).
- V3.5 package binding now walks each block's statements in one pass. Large
  flat blocks no longer repeatedly scan earlier statements during check or build. ([#368](https://github.com/FREAK-lang-dev/Freak-lang/pull/368))
- On Linux, V3.5 native builds can hash Clang's shared libraries during code generation. The runtime object cache still checks the current libraries before reusing a result.
- Hangar now checks for duplicate manifest facts without repeatedly searching
  earlier records in a lock. Projects with large dependency locks spend less
  time validating them, including on verified V3.5 run-cache hits.
- V3.5 `freak build --selective-stdlib` experimentally omits unreachable tasks from implicitly loaded standard modules after full type checking in stock installations with the packaged payload beside the executable. Explicit `FREAK_HOME` overrides and updated std bundles keep full lowering. The install-layout check does not authenticate payload files. ([#391](https://github.com/FREAK-lang-dev/Freak-lang/pull/391))
- Consolidated V3.5 Clang preflight and IRBuilder target probes into a single `clang -###` pass across Linux, macOS, and Windows, added an authenticated private `linkplan-v1` cache with direct `ld.lld` linking and transparent Clang fallback for packaged Windows runtime bundles, added selective Win32 UI linking and optional `-O2`/`noui` bundle selection, and kept non-default runtime policy/stats builds on the source-runtime path. ([#504](https://github.com/FREAK-lang-dev/Freak-lang/pull/504))
- V3.5 no longer recopies the entire LLVM debug metadata section for every definition. Large LLVM builds spend less time generating that section, with the same debug information and source locations. ([#367](https://github.com/FREAK-lang-dev/Freak-lang/pull/367))
- Process long list literals in source order without repeatedly scanning their expression IDs during checking and C or LLVM emission.
- Speed up V3.5 LLVM IR / IRBuilder emission and Hangar multi-package resolution with hash-indexed symbol/shape/declaration tables, typed multi-argument and string-literal IRBuilder calls, on-demand shadow `.ll` output (`FREAK_IRBUILDER_SHADOW=1`), bulk `ByteBuffer` copies, and fast byte-indexed TOML/lockfile/import scanning without changing language semantics or diagnostics.
- Reduce LLVM lowering time for large scopes and package graphs by reusing checked callable signatures and scanning variable types from the newest binding. ([#390](https://github.com/FREAK-lang-dev/Freak-lang/pull/390))
- V3.5 no longer repeats return-flow analysis exponentially as conditionals get deeply nested. Missing-return diagnostics and loop-control rules are unchanged. ([#370](https://github.com/FREAK-lang-dev/Freak-lang/pull/370))
- Speed up V3.5 compilation and generated C/LLVM programs with a 4-class small-word slab allocator on 64-bit native hosts, faster decimal integer conversions, 4x growth for large dynamic arrays, a 512 KiB compiler output staging buffer, and hardware-accelerated Windows CNG SHA-256 hashing for buffers of 4 KiB and larger.
- Speed up V3.5 lexing, parsing, type checking, and C emission across large sources and self-hosting builds without changing language semantics, diagnostics, or generated code.
- Reduce serializing work for the textual LLVM artifact and IRBuilder shadow. ([#374](https://github.com/FREAK-lang-dev/Freak-lang/pull/374))
- Reduce source assembly and token movement while preparing the implicit standard library. ([#373](https://github.com/FREAK-lang-dev/Freak-lang/pull/373))
- Speed up duplicate binding checks in large V3 scopes while preserving shadowing and diagnostic order.
- V3.5 checks wide `when` blocks without repeatedly decoding their earlier arms. Integer, word and boolean duplicate checks use indexed equality where possible. Mixed numeric comparison rules and diagnostic order are unchanged. ([#371](https://github.com/FREAK-lang-dev/Freak-lang/pull/371))
- Added an experimental in-process Win64 x86-64 + SSE2 PE32+ `--O0` backend and a base-image generator that reports a manifest digest for controlled local qualification. This does not enroll release artifacts or establish trust in a downloaded pair by hashing that pair on the consumer. The generated images preserve ASLR/HIGH_ENTROPY_VA/DEP and separate code from writable data; generated frames do not yet carry native Win64 unwind information. ([#505](https://github.com/FREAK-lang-dev/Freak-lang/pull/505))

### Security

- Hangar recovery re-checks that a retained transaction history directory is
  still private (owner-only on POSIX, owner-only DACL on Windows) before it
  creates recovery files there, and refuses to recover otherwise. New runtime
  builtin `fs::private_dir_checked(dir)` backs the check. ([#287](https://github.com/FREAK-lang-dev/Freak-lang/pull/287), [#287](https://github.com/FREAK-lang-dev/Freak-lang/issues/287))

### Bug fixes

- V3.5 now runs `eventually` blocks when their scope exits, on both the C and
  LLVM backends: at the end of the block, on `give back` (after the return
  value is computed), and on `break`/`continue`, newest first. Before this they
  ran inline where they were written, so cleanup could happen before a
  resource's last use. They do not run on `process::exit` or a panic. ([#365](https://github.com/FREAK-lang-dev/Freak-lang/pull/365))
- V3.5 HTTP servers now release partial request bodies as soon as the parser rejects a request, without changing its status or response. ([#504](https://github.com/FREAK-lang-dev/Freak-lang/pull/504))
- Use the ordinary Clang driver for Windows builds that select a Clang configuration file. A consolidated probe does not establish which exact configuration bytes it read, so configuration-backed plans are neither cached nor used for direct linking.
- Preserve non-ASCII paths and records in Windows link plans, decline cached plans when a configuration search directory cannot be verified, and include the Win32 UI runtime for native UI symbols referenced through an explicit extern `@link_name`.
- The V4 preview sends subprocess diagnostics to stderr and keeps program
  stdout clean during `freak run --v4`. ([#418](https://github.com/FREAK-lang-dev/Freak-lang/pull/418))

### Compatibility and migration

- `|` between two expressions is now bitwise or; closures `|x|` and pipes `|>` are unchanged. `&&`, `||` and `!` still get the "spelled `and`/`or`/`not`" error.
- V3.5 requires the matching runtime with API marker `freak-v3-runtime-api-11`. ([#467](https://github.com/FREAK-lang-dev/Freak-lang/issues/467))
- V3.5 requires the matching runtime with API marker `freak-v3-runtime-api-11`. ([#463](https://github.com/FREAK-lang-dev/Freak-lang/issues/463))
- An `eventually` body used to run inline where it was written; it now runs when its scope exits. Code that relied on the inline order needs the statements moved out of the block. `give back`, `break` and `continue` that would leave an `eventually` body are now rejected. ([#365](https://github.com/FREAK-lang-dev/Freak-lang/pull/365))
- A bare dependency version on a 0.x package (`"0.2.0"`) now stays below 0.3.0, like `^0.2.0` always did. Shortened carets read omitted parts as wildcards, so `^0` and `^0.0` match more versions than before. ([#354](https://github.com/FREAK-lang-dev/Freak-lang/pull/354), [#205](https://github.com/FREAK-lang-dev/Freak-lang/issues/205), [#206](https://github.com/FREAK-lang-dev/Freak-lang/issues/206))
- Registries must use https. Plain http still works for loopback hosts, or anywhere with `HANGAR_ALLOW_HTTP=1`. ([#356](https://github.com/FREAK-lang-dev/Freak-lang/pull/356))
- A `{...}` body that reads like an expression but doesn't parse is now an error instead of literal text; write `\{` and `\}` for literal braces. Object-like text such as `{a: 1}` stays literal. ([#345](https://github.com/FREAK-lang-dev/Freak-lang/pull/345), [#171](https://github.com/FREAK-lang-dev/Freak-lang/issues/171), [#280](https://github.com/FREAK-lang-dev/Freak-lang/issues/280))
- V3.5 requires the matching runtime with API marker `freak-v3-runtime-api-11`. ([#362](https://github.com/FREAK-lang-dev/Freak-lang/pull/362))
- V3.5 requires the matching runtime with API marker `freak-v3-runtime-api-11`. ([#411](https://github.com/FREAK-lang-dev/Freak-lang/pull/411))
- Windows direct `ld.lld` linking, `linkplan-v1` toolchain caching, and packaged runtime object bundles can be disabled via `FREAK_DIRECT_LINK=off`, `FREAK_TOOLCHAIN_CACHE=off`, and `FREAK_RUNTIME_BUNDLE=off`; Windows console builds omit `win32_backend` and extra Win32 UI libraries in source builds, `--c` bundled builds, and `--llvm` bundled builds when `freak_llvm_runtime_noui` is packaged (standard 3-file `--llvm` bundles retain `freak_ui_win32.obj`). ([#504](https://github.com/FREAK-lang-dev/Freak-lang/pull/504))
- Successful in-process IRBuilder `freak build` runs no longer emit a shadow `.ll` sidecar by default; pass `FREAK_IRBUILDER_SHADOW=1`, `--llvm-text`, or use `freak transpile` when textual `.ll` output is needed.
- Direct Win64 x86-64 PE32+ `--O0` emission is opt-in. Set `FREAK_X64PE_MANIFEST_SHA256` to the full manifest digest obtained from a trusted producer through a trusted channel, independent of the installed base pair. The compiler verifies the exact manifest bytes before using its executable digest and symbol addresses. Missing or invalid pins use the ordinary compiler path; `FREAK_FAST_X64=off` always disables the direct backend. Unsupported builds use the existing compiler path (LTO uses textual LLVM IR). ([#505](https://github.com/FREAK-lang-dev/Freak-lang/pull/505))
- V4 reads the anime operators as bible 5.4 writes them: `a PLUS ULTRA b` between two operands, `x FINAL FORM` and `x TSUNDERE` after one. V3.5's prefix `PLUS ULTRA x` becomes `x PLUS ULTRA 1`.
- In V4, `0x` / `0b` literals are now accepted instead of refused, and a `|` right after an operand is bitwise or; closures `|x|` and pipes `|>` are unchanged. ([#414](https://github.com/FREAK-lang-dev/Freak-lang/pull/414))
- In V4, a `{...}` body that reads like code is now an expression instead of literal text (`"{n * 2}"` prints 6), and an unclosed one before code is an error; write `\{` and `\}` for literal braces, as in V3.5.
- V4 now names a `use` of a module that has no file (`module not found`) and a `use std::m` that std.toml does not list (`unknown standard module`); both used to be accepted silently. `std::mem` and `std::ffi` are unchanged.

## 0.16.0 "Afterburner"

Released 2026-12-01 (tag `v0.16.0`, commit `6704b885`). The announcement
gives 2026-11-25, the day of the feature freeze; the tag was cut on
2026-11-30 and the GitHub release published on 2026-12-01.
Announcement: [docs/releases/v0.16.0.md](docs/releases/v0.16.0.md).
49 pull requests merged between `v0.15.2` and `v0.16.0`; the ones users can
notice are listed below.

### Language and syntax

- V3.5: `==` on lists compares contents, so `["x"] == ["x"]` is `true`. It
  used to compare list handles. ([#286](https://github.com/FREAK-lang-dev/Freak-lang/pull/286), [#279](https://github.com/FREAK-lang-dev/Freak-lang/issues/279))
- V3.5: `extern [C, link="name"] { ... }` and `extern [C, load="name"] { ... }`
  blocks declare functions from prebuilt C shared libraries. `link=` links at
  build time, `load=` resolves each function on first call. Blocks can be
  limited to a target with `if target_os = "..."`, and `@link_name("sym")`
  binds a FREAK name to a different C symbol. Bible §16.2 and §16.7; guide
  `docs/native-ffi.md`. ([#282](https://github.com/FREAK-lang-dev/Freak-lang/pull/282))
- `oni` is now a reserved builtin namespace. ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))

### V3.5 compiler

- `freak build` and `freak run` build each LLVM module in process through
  LLVM 22.1.8's IRBuilder, optimize it there and emit an object file
  directly; clang is only the linker. The textual `.ll` is still written next
  to the source. If the IRBuilder rejects a module, the build prints one dim
  line and continues from the textual IR. `--llvm-text` or
  `FREAK_IRBUILDER=off` selects the 0.15 path, `--lto=thin|full` always links
  textual IR, and `FREAK_IRBUILDER_TRACE=1` prints which path ran. Background:
  `docs/v35-irbuilder.md`. ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292), [#283](https://github.com/FREAK-lang-dev/Freak-lang/pull/283))
- Passing a `word` to a task no longer copies it: LLVM builds share the
  string and C builds borrow it. ([#286](https://github.com/FREAK-lang-dev/Freak-lang/pull/286), [#285](https://github.com/FREAK-lang-dev/Freak-lang/issues/285))
- FFI signatures use the `std::ffi` C aliases (`c_int`, `c_long`, `usize`,
  `c_double`, `c_bool`, `*const c_char`, ...) at their real C width. Types
  that are not FFI-safe (`word`, `List`, plain `int`) are rejected by name.
  A `load=` library or symbol that is missing stops the program with a
  message naming it. Both backends. ([#282](https://github.com/FREAK-lang-dev/Freak-lang/pull/282))

### V4 / Project 00-Unit

These changes are in the V4 compiler that ships as the bundled `freak v4`
preview. Everything listed compiles to native code; forms V4 cannot lower
yet are refused by name.

- Closures: a closure value is a code pointer plus an environment, and
  `Callable`, `MutCallable` and one-shot calls run natively.
  ([#243](https://github.com/FREAK-lang-dev/Freak-lang/pull/243))
- Closures nested in closures, closures that capture closures, and closures
  that take or return `word`. TY infers a closure's result from every
  `give back` and arrow body and names the error when they disagree; editor
  hover agrees with the compiled result. Closure effect summaries are
  checked. ([#260](https://github.com/FREAK-lang-dev/Freak-lang/pull/260))
- Closures inside generic instances, and loans held in aggregate slots.
  ([#320](https://github.com/FREAK-lang-dev/Freak-lang/pull/320))
- `lend` and `lend mut` parameters are passed as pointers to the caller's
  place, and borrowed results (`-> lend 'a T`) return the lent place's
  address. ([#254](https://github.com/FREAK-lang-dev/Freak-lang/pull/254))
- Drops follow a drop plan sealed by the borrow checker (Meiya): reverse
  declaration order, runtime drop flags where needed, in-place repair after
  partial moves, and route payloads dropped by tag.
  ([#255](https://github.com/FREAK-lang-dev/Freak-lang/pull/255))
- `lend dyn Doctrine` and `lend mut dyn Doctrine` parameters: a fat pointer
  plus a sealed vtable per (type, doctrine) pair.
  ([#261](https://github.com/FREAK-lang-dev/Freak-lang/pull/261))
- Generics are monomorphized: generic tasks, shapes, routes and generic
  impls, with methods callable by receiver, operator (including
  `Index`/`IndexMut`), pipe, associated or UFCS call.
  ([#265](https://github.com/FREAK-lang-dev/Freak-lang/pull/265))
- `List<T>` with unboxed elements: literals, `push`, `length`,
  bounds-checked `get` and indexing (panics with
  `index i out of bounds (len n)`), and `for each` over a list.
  ([#269](https://github.com/FREAK-lang-dev/Freak-lang/pull/269))
- Lists inside shapes, tuples, fixed arrays, other lists, route payloads and
  recursive types such as `route Tree { Node { kids: List<Tree> } }`.
  ([#290](https://github.com/FREAK-lang-dev/Freak-lang/pull/290))
- Lists of `maybe` and `result` values.
  ([#319](https://github.com/FREAK-lang-dev/Freak-lang/pull/319))
- `Map<K, V>` (literals, access, mutation) and `Set<T>`.
  ([#293](https://github.com/FREAK-lang-dev/Freak-lang/pull/293))
- `Shared<T>`, `Weak<T>` and the `SharedMut<T>` guard, with runtime borrow
  state behind `.borrow()`, `.borrow_mut()` and `.get_mut()`.
  ([#291](https://github.com/FREAK-lang-dev/Freak-lang/pull/291))
- Raw memory: `alloc`, `free`, `null<T>()`, `zeroed<T>()`, `size_of<T>()`,
  `align_of<T>()` and `p.read_unaligned()`. Every raw-memory operation in
  bible §16.4 is checked at its honor rank.
  ([#318](https://github.com/FREAK-lang-dev/Freak-lang/pull/318))
- A `lend s: word` parameter of an `extern [C]` member is passed to C as
  `(const char*, size_t)` without copying.
  ([#321](https://github.com/FREAK-lang-dev/Freak-lang/pull/321))
- Declarations of V4 runtime helpers carry `nounwind`, and the word and
  array queries that allocate nothing carry `readonly`, so LLVM can optimize
  around them. ([#289](https://github.com/FREAK-lang-dev/Freak-lang/pull/289))

### Runtime

- `std::http_server` serves every connection from one event loop per
  process (epoll on Linux, kqueue on macOS, WSAPoll on Windows), so a slow
  client only holds its own connection. HTTP/1.1 keep-alive and pipelining
  are on by default (`http_set_keep_alive`). `http_set_workers` and
  `FREAK_HTTP_WORKERS` fork worker processes that share the listener and are
  restarted if they crash; `http_set_max_connections` caps connections per
  worker. ([#298](https://github.com/FREAK-lang-dev/Freak-lang/pull/298))
- Green tasks: `oni::summon("task", arg)` starts a stackful green task on
  the current OS thread, and inside one `tcp::socket_*` and `time::sleep`
  park the task instead of blocking. This is the hook behind the hyakki
  async runtime package. Guide: `docs/oni.md`.
  ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))
- The LLVM array pool grows on demand instead of stopping at 1024 live
  arrays. ([#307](https://github.com/FREAK-lang-dev/Freak-lang/pull/307))
- TCP sockets set `TCP_NODELAY`. ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))
- The runtime API marker is `freak-v3-runtime-api-7`, and `freak doctor`
  expects 18 std modules and 49 runtime files.
  ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303), [#315](https://github.com/FREAK-lang-dev/Freak-lang/pull/315))

### Standard library

- `std::tls`: native TLS 1.2/1.3 client and server over TCP sockets, on
  vendored, unmodified Mbed TLS 3.6.8 LTS, linked only into programs that
  use it. Verification on by default with hostname/IP checks, custom CA
  files, client certificates, SNI, ALPN, non-blocking sessions and the
  RFC 5929 `tls-server-end-point` channel binding.
  ([#315](https://github.com/FREAK-lang-dev/Freak-lang/pull/315))
- `std::crypto`: SHA-256, HMAC-SHA-256 and PBKDF2-HMAC-SHA-256.
  ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))
- `std::random`: integers, unbiased ranges, hex strings and byte fills from
  the operating system's secure generator.
  ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))
- `std::ffi`: C type aliases plus helpers for C strings and raw memory.
  ([#282](https://github.com/FREAK-lang-dev/Freak-lang/pull/282))
- `std::json` escapes strings when it stringifies, stringifies numbers
  exactly, reports parse errors as state (`json_ok`, `json_last_error`,
  `json_error_pos`), parses iteratively with no container cap, allocates its
  pool only when used, and adds builders and `json_stringify_pretty`.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::algorithm` sorts arrays with a stable O(n log n) merge sort and adds
  `list_sort_int` / `list_sort_word`.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::string` adds UTF-8 aware `reverse`, `trim_left` / `trim_right`,
  `last_index_of`, `index_of_from`, `strip_prefix` / `strip_suffix`,
  `center` and `char_count`.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::convert` adds `base_to_int`, `hex_to_int`, `bin_to_int` and
  `oct_to_int`, and handles the smallest `int` exactly.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::version` orders SemVer pre-releases by the spec
  (`alpha.2 < alpha.10 < beta`). ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::http` decodes chunked bodies and adds `http_resp_header`,
  `http_patch`, `http_request` and a response size cap.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))

### New and stabilized APIs

- Words and lists: `word.split(sep)` returns a `List` of words,
  `list.join(sep)` joins `int`, `num`, `bool` and `word` lists, and
  `list.contains(x)` works on the same element types, on LLVM and C.
  ([#286](https://github.com/FREAK-lang-dev/Freak-lang/pull/286))
- `std::http_server`: `http_set_keep_alive`, `http_set_workers`,
  `http_worker_index`, `http_set_max_connections`.
  ([#298](https://github.com/FREAK-lang-dev/Freak-lang/pull/298))
- `oni::summon`. ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))

### Compilation targets and platform support

- Linux and macOS binaries carry LLVM statically and still need only libc.
  On Windows, `freak.exe` loads `runtime/LLVM-C.dll` from the install and
  falls back to textual IR without it.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- Every release archive carries a prebuilt V4 preview under `freak/v4/`
  (launcher, engine, hash-pinned runtime, provenance report), built from the
  release's own sources and smoke-tested per target before the archive is
  sealed. Scoop and WinGet get it; the Homebrew formula does not yet.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))

### Hangar

- The standard library can update without a compiler release. The CLI loads
  std from a `std/std.toml` manifest and can switch to a newer signed bundle
  in `~/.hangar/std`, managed with `hangar std status | update | list |
  install | use | rollback | pin | unpin | prune`. A damaged selected bundle
  falls back to the bundled std with a notice; a damaged bundle pinned by a
  project's `std.lock` stops the build. `FREAK_STD=bundled` forces the
  bundled copy. ([#301](https://github.com/FREAK-lang-dev/Freak-lang/pull/301))
- `hangar publish` reads `CHANGELOG.md` (or `[project] changelog`) and
  refuses to publish without a heading for the version with text under it.
  The entry is shown on the package's Changelog tab on the registry.
  ([#305](https://github.com/FREAK-lang-dev/Freak-lang/pull/305))
- In-tree `packages/cockpit`: 0.2.0 gets the changelog `hangar publish`
  needs and ASCII markers instead of mojibake on Windows
  ([#322](https://github.com/FREAK-lang-dev/Freak-lang/pull/322)); 0.3.0
  "zero-shiki" adds the `Cockpit` shape, a black box that records each frame
  as draw commands, and a windowless flight sim for tests
  ([#330](https://github.com/FREAK-lang-dev/Freak-lang/pull/330)).

### CLI and developer tooling

- Builds show live phase rows with millisecond timers and a summary card in
  a terminal; pipes, CI and `FREAK_PLAIN=1` keep plain output. Every
  build-shaped command reports its time, and `--timings`,
  `--timings=json` and `--timings=off` control the report.
  ([#284](https://github.com/FREAK-lang-dev/Freak-lang/pull/284))
- `freak v4 --version | check | emit | build` runs the bundled V4 preview,
  and `freak bootstrap-v4` builds one from a source checkout.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- `freak doctor` reports the LLVM backend
  (`in-process IRBuilder, LLVM 22.1.8`), and `freak doctor --json` has
  `checks.irbuilder`. ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- `--lib-dir=DIR` and `--link=NAME` add library search paths and libraries
  for FFI builds, binaries get an rpath for their own folder on Linux and
  macOS, and `freak run` rebuilds when a linked library changes.
  ([#282](https://github.com/FREAK-lang-dev/Freak-lang/pull/282))

### Performance

- In-process IRBuilder: a large image-decoding test suite's native compile
  step went from 7.5 s to 4.4 s. ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- `std::http_server` with 4 workers on the akuma experiment app went from
  8.9k to 59k requests/s, with p99 latency from 386 ms to 4.8 ms. Measured:
  `benchmarks/v35/http_server_load.md`.
  ([#298](https://github.com/FREAK-lang-dev/Freak-lang/pull/298))
- `std::algorithm` array sorts are about 400x faster at 20k items.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- Request-heavy programs spend less time on strings and arrays: owned-word
  slots are reused and looked up once, `word_from_int` skips `snprintf`,
  UTF-8 validation has an ASCII fast path, word `==` checks the first byte
  first, and `contains` / `replace` use `memchr`.
  ([#307](https://github.com/FREAK-lang-dev/Freak-lang/pull/307))
- Faster `ByteBuffer` integer reads and writes and container checks.
  ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))

### Security

- `std::tls` verifies certificates by default, rejects oversized
  certificate chains, unknown verify modes and ALPN names with NUL bytes,
  and tells a real `close_notify` apart from a truncated stream
  (`tls_closed_cleanly`). ([#315](https://github.com/FREAK-lang-dev/Freak-lang/pull/315))
- `std::random` has no weaker fallback: if the OS source fails, it fails.
  ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))
- Std bundles are checked with a built-in Ed25519 verifier, must match the
  compiler's API levels, and are re-hashed before every build.
  ([#301](https://github.com/FREAK-lang-dev/Freak-lang/pull/301))
- V4: raw-pointer operations inside closure bodies now go through the
  `trust me` gate. ([#243](https://github.com/FREAK-lang-dev/Freak-lang/pull/243), [#246](https://github.com/FREAK-lang-dev/Freak-lang/issues/246))
- The bundled V4 launcher re-hashes its engine and every runtime file on
  each run. ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))

### Bug fixes

- Hangar works in project folders that other accounts can also write, such
  as Windows projects on a second drive (`D:\Projects\app`, which inherits
  "Authenticated Users: Modify") and `umask 002` folders on Linux and macOS.
  `freak build`, `hangar add` and `hangar init` used to refuse them; Hangar
  now only requires that you own the project folder, and its private state
  under `.freak` keeps the strict rules.
  ([#278](https://github.com/FREAK-lang-dev/Freak-lang/pull/278))
- `oni`: cancelling one green task that waits on a shared listener or
  stream no longer fails every other task on that socket; only the socket's
  own timeout marks the socket.
  ([#335](https://github.com/FREAK-lang-dev/Freak-lang/pull/335))
- `std::json` no longer crashes on large documents.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- Servers no longer break under load when more than 1024 arrays are live
  (LLVM builds). ([#307](https://github.com/FREAK-lang-dev/Freak-lang/pull/307))
- V4: tuple and fixed-array literal elements short-circuit `and` / `or` and
  wire `?` correctly. ([#269](https://github.com/FREAK-lang-dev/Freak-lang/pull/269), [#271](https://github.com/FREAK-lang-dev/Freak-lang/issues/271))
- V4: modules whose only word owners are aggregates declare the word
  runtime, instead of failing in LLVM.
  ([#259](https://github.com/FREAK-lang-dev/Freak-lang/pull/259))
- `freak bootstrap-v4` (unlocked) builds the current V4 crate order,
  including `freak_mir_transform`.
  ([#337](https://github.com/FREAK-lang-dev/Freak-lang/pull/337))

### Compatibility and migration

- `std::http_server` answers asynchronously: `send_text` / `send_bytes`
  return 1 once the response is queued, releasing a request without
  answering closes its connection, and state in memory is per worker (open
  sockets and database connections after the first `next_request`).
  ([#298](https://github.com/FREAK-lang-dev/Freak-lang/pull/298))
- `hangar publish` needs a `## <version>` entry in `CHANGELOG.md`.
  ([#305](https://github.com/FREAK-lang-dev/Freak-lang/pull/305))
- `std::json` parse errors are reported through `json_ok` /
  `json_last_error` / `json_error_pos` instead of printed text.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `oni` is reserved; a user namespace with that name must be renamed.
  ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))
- Packagers: the runtime API marker moved from `-3` to `-7`, and archives
  add `freak/v4/` and, on Windows, `freak/runtime/LLVM-C.dll`.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292), [#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))

### Known limitations

- `oni` runs on one OS thread; a stack overflow in an oni crashes like one
  in `main`; file, process, HTTP client and `http_server` calls still block.
  ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))
- Hosted std bundles come after 0.16.0; for now `hangar std install <file>`
  is the way in. `runtime`, `ui` and `http_server` always come from the
  compiler. ([#301](https://github.com/FREAK-lang-dev/Freak-lang/pull/301))
- Lists of shapes have no `contains` yet.
  ([#286](https://github.com/FREAK-lang-dev/Freak-lang/pull/286))
- The V4 preview builds for the host target only, needs Clang 15+ at build
  time, takes absolute paths, and only writes into folders you own.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- V4 refuses `copy_nonoverlapping`, `lend *p` and `direct_order` by name,
  and some closure effect-summary cases are still refused.
  ([#318](https://github.com/FREAK-lang-dev/Freak-lang/pull/318), [#320](https://github.com/FREAK-lang-dev/Freak-lang/pull/320))

## 0.15.2

The full changelog was not reconstructed for this release. See the
announcement: [docs/releases/v0.15.2.md](docs/releases/v0.15.2.md).

## 0.15.1

See the announcement: [docs/releases/v0.15.1.md](docs/releases/v0.15.1.md).

## 0.15.0 "Maverick"

See the announcement: [docs/releases/v0.15.0.md](docs/releases/v0.15.0.md).
