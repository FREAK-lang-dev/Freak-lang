<div align="center">

![Banner](Banner.png)

**A programming language written by someone who has watched too much anime**
and not enough sleep, but somehow it compiles.

[![License: MIT](https://img.shields.io/badge/license-MIT-pink?style=flat-square)](LICENSE)
[![Version](https://img.shields.io/badge/v0.16.2-Afterburner--red?style=flat-square)](https://github.com/FREAK-lang-dev/Freak-lang/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/FREAK-lang-dev/Freak-lang/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/FREAK-lang-dev/Freak-lang/actions)
[![Status](https://img.shields.io/badge/status-self--hosting-brightgreen?style=flat-square)](#)
[![Vibes](https://img.shields.io/badge/vibes-MONO__NO__AWARE-blueviolet?style=flat-square)](#)

</div>

---

## What is FREAK?

FREAK is a compiled, statically-typed, memory-safe systems language with a syntax inspired by visual novels, anime, and the kind of programming that only makes sense at 3am.

It compiles to native binaries via LLVM (or C — your choice). The compiler is written in FREAK and compiles itself. V4 is the default: ownership and borrow checks on every build, variants, generics, `dyn` and `Shared<T>`. V3.5 still builds projects and packages written for it (`--v3.5`). Hangar is the package manager. Every variable is called `pilot` because you are always on a mission.

```rust
task greet(name: word, power: int) -> void {
    say "Hello, {name}! Your power level is {power}."
}

task main() {
    greet("Takeru", 9001)
}
```

That's it. That's the whole vibe.

**Jump to:** [Quickstart](#quickstart) · [Features](#features) · [Install details](#getting-started) · [Hangar](#hangar--the-package-manager) · [Status](#project-status)

## Quickstart

**Linux / macOS:**
```bash
curl -fsSL https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/install.sh | bash
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/install.ps1 | iex
```

The default installer reports a missing Clang without changing system packages. Re-run with `--with-deps` on Linux/macOS, or set `FREAK_INSTALL_DEPS=1` on Windows, to install a supported toolchain. Checksums, `freak doctor`, and upgrades are in [Getting Started](#getting-started).

Create `hello.fk`:

```rust
task main() {
    pilot name = "world"
    say "Hello, {name}!"
    say "Your mission has begun."
}
```

```bash
freak run hello.fk
```

Output:
```
Hello, world!
Your mission has begun.
```

Release **0.16.2 "Afterburner"**: read the [release notes](docs/releases/v0.16.2.md) and the [changelog](CHANGELOG.md#0162-afterburner). Upgrading? Read [Before you upgrade](docs/releases/v0.16.2.md#before-you-upgrade). Coming from 0.14.2? Read the [0.15.0 breaking changes](docs/releases/v0.15.0.md#breaking-changes) first.

### FREAK™ Product Certifications

- **SuperSimple™** — Architectural complexity.
- **SuperSpecial™** — Compiler architecture.
- **SuperFast™** — Pending aggressive benchmaxxing.
- **Soon™** — Release schedule.
- **Now™** — The release actually happened.
  *Valid exclusively for the duration of the release celebrations, after which the project returns to its natural state of Soon™.*

*All certifications are self-issued. No CI runners were consulted.*

## Features

### The Language

- **`pilot`** — variables. You are assigning a pilot to a mission.
- **`task`** — functions. Everything is a task.
- **`give back`** — return. Because `return` is cowardly.
- **`say`** — print. Always available. No imports.
- **`when`** — pattern matching over literal values.
- **`fixed pilot`** — immutable binding. The pilot cannot be reassigned.
- **`trust me`** — unsafe blocks. V4; V3.5 rejects them. You asked for this.
- **`training arc`** — bounded loop with a session cap. Compiles to a counted while.
- **`eventually`** — block that runs when the current scope exits: at the end of the block, on `give back`, `break` or `continue`. Several run newest first. They do not run on `process::exit` or a panic (V3.5).
- **`isekai`** — nested scope with explicit `bringing back { ... }` exports. V4; V3.5 rejects them.

Native `extern task` names beginning with `__freak_` are reserved for compiler
output, and source tasks cannot redeclare compiler builtin call names. V3
rejects both cases before C or LLVM emission so user symbols cannot collide
with the packaged runtime ABI.

### The Type System

| Type | What it is |
|---|---|
| `num` | 64-bit float. The default. Context-narrows to `int`. |
| `int` | 64-bit signed integer. |
| `word` | UTF-8 string. Fat pointer. Knows its own length. |
| `bool` | Booleans. `true`/`false`/`yes`/`no`/`hai`/`iie` are all valid literals. |
| `List<T>` | Typed lists: `new` / `with_capacity` / `filled`, `push` / `pop` / `clear` / `reserve`, `capacity` / `length`, indexing, `for each`. |

V4 additionally understands `maybe<T>`, `result<T, E>`, and `Map<K,V>`.
V3.5 does not.

> The bible promises a wider type universe — `mood`, `prob[lo..hi]`, `power<N>`, `tiny`, `uint`, `char`, `big`, `float32`, fixed `[T;N]`, tuples, raw pointers. V4 has `tiny`, `uint`, `char`, `float32`, fixed arrays, tuples and raw pointers; the rest is planned. See [freak-conformance-audit.md](freak-conformance-audit.md) for the v0.13.x → V4 mapping.

### The Anime Layer

FREAK records the narrative weight of your code via the audit suite. What the audit suite tracks today (Python bootstrap, source checkouts):

- **`foreshadow / payoff`** — Foreshadow a variable, payoff the promise. `freak foreshadow-audit` reports any unpaid debts and exits nonzero.
- **`for science,`** — Used at call sites for `@experiment` tasks. `freak audit-science` lists every site.
- **`trust me "reason" on my honor as .level { ... }`** — Escape-hatch blocks (Python bootstrap). `freak audit-trust` lists every block with its declared honor level and the C tasks it calls. V4 requires one around every call into C.
- **`deus_ex_machina "monologue" { ... }`** — Requires a monologue of at least 20 words (compile error if shorter). `freak audit-miracles` lists every block; warns past 3, errors past 10.

```rust
foreshadow pilot victory = false
-- ... narrative happens ...
payoff victory   -- promise kept
```

> Strict semantic enforcement of `@nakige` caller prefixes (`knowing this will hurt,` / `sadly`), death-flag tier analysis on `@side_character`, route-locked scopes, and the full `mood` / `prob` / `power` / `causality` system are V4 work. The auditor commands cover the observable surface today.

---

## Editor support

VS Code, Zed, Lite XL and Vim/Neovim plugins are maintained in
[FREAK-lang-dev/freak-editors](https://github.com/FREAK-lang-dev/freak-editors).
[Its releases](https://github.com/FREAK-lang-dev/freak-editors/releases/latest)
have the VS Code `.vsix` and the Zed, Lite XL and Vim/Neovim archives, with
highlighting and snippet completions. Follow the
[editor installation guide](https://github.com/FREAK-lang-dev/freak-editors#readme).
VS Code also includes the editors repository's lightweight Python language
server; compiler-backed type and borrow analysis are not included.

## The Audit System

FREAK isn't just about compiling; it's about accountability. The audit suite inspects narrative integrity and v0.13.x conformance against the bible:

```bash
freak audit-conformance   # Verify v0.13.x baseline against the bible
freak audit-trust         # List every 'trust me' block and its honor level
freak audit-science       # List every 'for science,' call site
freak audit-miracles      # Find every 'deus_ex_machina' (warns if > 3)
freak foreshadow-audit    # Find any narrative promises you haven't kept
```

`freak audit-conformance` is the gate for v0.13.x: it cross-checks lexer keywords, audit dispatch, stdlib presence, the `--strict-borrow` flag, and the `deus_ex_machina` 20-word rule. It exits zero only when the v0.13.x scope is intact.

These audit subcommands are source-checkout development tools: the native CLI
dispatches them to `python -m freakc`, so they require the Python bootstrap
package and repository audit inputs. They are not embedded in standalone
release archives.

---

### Memory Safety

FREAK is memory-safe: code built with V4, outside `trust me` blocks and outside C, cannot use a value after it is freed, free it twice, read out of bounds or read a variable that has no value. V4 checks ownership, loans and lifetimes on every build, and bounds and integer overflow at run time. The [safety review](docs/v4-memory-safety-review.md) says what backs this up. It is testing and review, not a proof, so a hole is a bug: please report it.

```rust
shape Ship { name: word }

pilot mut a = Ship { name: "Takeru" }   -- mutable binding
a = Ship { name: "Sumika" }              -- ok

pilot b = a                              -- moves a → b
-- a is no longer valid: "Shirogane. You gave this away."
```

Primitives (`int`, `num`, `bool`) are Copy and don't move. `word`, `List<...>`, and user shapes are Move. `trust me "reason" on my honor as .cadet { ... }` is the escape hatch for raw pointers and calls into C (and `freak audit-trust` will remember).

Programs built with `--v3.5` do not get this. V3.5 leaks instead of checking, `--strict-borrow` adds only mutability and single-owner moves, and it does not parse `trust me`.

**Spectral foundation.** Let $\mathcal{E} = \{\text{fk}, \text{c}, \text{py}, \text{md}, \text{h}, \text{y}, \text{sh}, \text{tm}, \text{bt}, \text{ps}\}$ be the extension alphabet and define the line-count operator $\hat{\mathbf{L}} = \sum_{i \in \mathcal{E}} n_i\,|e_i\rangle\langle e_i|$ on $\mathcal{H}_{\text{FREAK}} = \bigoplus_i \mathbb{C}|e_i\rangle$. The codebase satisfies the spectral action

$$\mathcal{S}_{\text{FREAK}} = \frac{1}{2\pi i}\oint_{|\lambda|=R}\lambda\,\text{tr}\bigl[(\lambda\mathbb{I}-\hat{\mathbf{L}})^{-1}\bigr]\,d\lambda = \sum_{i\in\mathcal{E}} n_i = 274{,}234$$

with characteristic polynomial $\chi_{\hat{\mathbf{L}}}(\lambda) = \prod_{i\in\mathcal{E}}(\lambda - n_i)$ and Frobenius norm $\|\hat{\mathbf{L}}\|_F \approx 147{,}335.8$. The concentration invariant $\|\hat{\mathbf{L}}\|_F / \text{tr}\,\hat{\mathbf{L}} \approx 0.537$ is invariant under move semantics. This is unrelated to the borrow checker but appears here for completeness.

> Full borrow rules — `lend p: T`, `lend mut p: T`, lifetime parameters (`'a`), `Shared<T>` / `Weak<T>`, the full honor-level system, `direct_order [arch] { asm }` inline assembly — are V4: `freak build file.fk` checks them, except inline assembly.

---

## Getting Started

The short path is in [Quickstart](#quickstart). This section is the full installer, checksum, doctor, and upgrade contract.

### Install (one command)

**Linux / macOS:**
```bash
curl -fsSL https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/install.sh | bash

# Also install a supported Clang/LLD/native build toolchain when missing:
curl -fsSL https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/install.sh | bash -s -- --with-deps
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/install.ps1 | iex

# Also install a self-contained LLVM-MinGW toolchain when missing:
$env:FREAK_INSTALL_DEPS = "1"
irm https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/install.ps1 | iex
```

To try what is on `main` before the next release, install a [dev release](docs/dev-releases.md) by setting `FREAK_RELEASE_TAG`. The installers never pick one on their own.

Downloaded release archives and every standalone fallback payload file must match their exact filename entry in the release's `SHA256SUMS` before extraction or staging. A missing, malformed, duplicate, or mismatched checksum aborts before the installed payload is touched. The immutable v0.14.0 archives predate archive entries in `SHA256SUMS`; the installers recognize only those four release filenames, verify pinned full-archive SHA-256 values, and generate the manifest that release omitted. No later tag receives this compatibility exception.

For maintainers, `VERSION` is authoritative. Run `python -u tools/release_version.py set <major.minor.patch>` once to synchronize compiler/CLI display versions and package metadata, then `python -u tools/release_version.py check`; tagged releases also fail before building unless the Git tag is exactly `v<major.minor.patch>`.

This downloads the latest `freak` and `hangar` binaries to `~/.freak` (or `%APPDATA%\freak` on Windows). Installers serialize updates per destination so two concurrent installs cannot consume each other's backups or expose interleaved payloads. A canonical distribution manifest stages and validates every runtime source, platform UI file, recursive stdlib module—including `std/ui/window.fk`—and the required `freak-v3-abi-1` runtime/stdlib markers before installer-managed files are swapped into place. `freak build` and `freak doctor` reject missing or mismatched markers as an ABI mismatch instead of compiling a mixed installation. Release archives carry a precompiled runtime object bundle for Linux, macOS, and Windows. Ordinary native builds link those objects when the selected Clang target matches the packaged set; musl and other unmatched toolchains compile the packaged runtime sources. Windows builds also retry from those sources when a complete bundle is incompatible. Failed downloads and apply failures restore the previous installed payload. On POSIX, an interrupted transaction is rolled back on exit; if restoration itself cannot complete, the recoverable `.freak-backup-*` directory is retained and the next installer run reconciles it before applying anything new.

The default installer reports a missing compiler without changing system packages. Opt into dependency installation with `--with-deps` or `FREAK_INSTALL_DEPS=1`. Linux package-manager support covers apt, dnf/yum, pacman, zypper, and apk; macOS uses Homebrew LLVM or Apple Command Line Tools; Windows prefers self-contained LLVM-MinGW so headers and link libraries are present as well as `clang.exe`.

Check version and compatibility metadata (no native compilation probe):

```bash
freak --version
freak --version --verbose
```

The verbose report shows the V3.5 compiler build identity, expected and installed
runtime/stdlib markers, resolved stdlib bundle, cache schemas and Hangar lock
contract. Matching markers do not replace toolchain or integrity verification.
The separately installed V4 preview reports its own compiled snapshot and wire
identities via `freak v4 --version --verbose` on newer previews. See the
[version contract inventory and history](docs/version-contracts.md).

Verify the install:

```bash
freak doctor
freak doctor --json   # passive machine-readable report for editors and scripts
freak doctor --fix    # install/repair dependencies and the distribution payload
```

`freak doctor` verifies that Clang can parse the platform's standard C headers, link a native executable, and run it; a working `clang --version` alone is rejected. It also checks optional LLD, all required runtime/UI files, all 18 shipped stdlib modules, and a complete FREAK compile-link-execute probe. It exits nonzero when required checks fail and removes its probe artifacts. `--json` keeps the additive `freak.doctor.v1` schema, uses a unique system-temporary toolchain probe, and reports exact missing files without installing or repairing anything.

For compiler/runtime API mismatches, see the [runtime API compatibility and version history](docs/runtime-api.md).

The LLVM profile requires upstream Clang 15 or later, or Apple Clang 15 or
later, plus a working native SDK and linker. Doctor reports the selected
executable, recognized vendor/version, minimum, and the real probe result.
`FREAK_CLANG` selects one executable path; a missing explicit selection fails
instead of substituting a different compiler.

`freak upgrade` remains the supported upgrade command. Current clients route it through the staged tagged installer. Windows keeps `.next` binaries plus a durable `.freak-upgrade-pending` marker, waits for the invoking installer process to exit, then hash-verifies and swaps both binaries as one rollback-capable transaction; Doctor reports the pending state and builds refuse to mix the old compiler with the newly staged payload. A failed attempt retains recovery state for retry. The immutable v0.14.0 updater predates recursive payloads and deferred self-replacement: on Linux/macOS, run `freak upgrade` once for the retained standalone-binary hop and again with the new client to install the complete payload; on Windows, bootstrap once with the PowerShell installer above, then use `freak upgrade` normally. Package-manager installs should likewise refresh through their manager or the installer so `FREAK_HOME` stays aligned.

### Uninstall (one command)

```bash
freak uninstall            # lists what goes, then asks
freak uninstall --dry-run  # only lists it
```

This removes the compiler, Hangar, the runtime and stdlib, FREAK's build cache, your Hangar sign-in, and the PATH line (on Windows also `FREAK_CLANG`) that the installer added. A copy from Homebrew, Scoop or WinGet is removed by that package manager. Your projects stay, even one saved inside `~/.freak`: only files FREAK created are deleted, and anything else found there is listed. Clang/LLVM stays too, since other tools may use it. `--yes` skips the question.

FREAK 0.16.2 and older have no `freak uninstall`. For those, or when `freak` no longer starts, run the same script directly:

```bash
curl -fsSL https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/uninstall.sh | sh
```

```powershell
irm https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/uninstall.ps1 | iex
```

### Your First Program

Create `hello.fk`:

```rust
task main() {
    pilot name = "world"
    say "Hello, {name}!"
    say "Your mission has begun."
}
```

Compile and run:

```bash
freak run hello.fk
```

Pass program arguments after `--`, with compiler options before it:

```bash
freak run hello.fk --opt=3 -- "Ada Lovelace" ""
```

Arguments remain literal, including spaces, empty values, Unicode and shell
metacharacters. The program inherits terminal input and output; its exit status
is returned by `freak run`.

`freak run` reuses the adjacent `.freak-run-cache` sidecar only when the
bound source and loaded standard library, complete declared package graph,
admitted lock/snapshot, resolved compiler executable/toolchain, backend flags,
runtime inputs, and output-binary fingerprint still match. It validates graph
options before consulting the cache and revalidates live inputs after a build
and immediately before launch. Ordinary graph admission may normalize lock
formatting; locked mode preserves and hashes the selected lock bytes.
Concurrent commands targeting
the same output are not serialized; use distinct outputs or avoid overlapping
runs when another process may replace the binary after that final check.

Plain V3 `word` replacement now evaluates the new value before releasing the
superseded owned buffer on both C and LLVM backends, including safe
self-assignment and `name = name + suffix`. The CI regression runs the repeated
replacement case under AddressSanitizer on POSIX and LeakSanitizer on Linux. Concatenation still
copies the growing prefix each time, so repeated append remains O(n^2); this
ownership fix does not claim to solve that separate performance cost.

Or build separately:

```bash
freak build hello.fk
./hello
```

Output:
```
Hello, world!
Your mission has begun.
```

For standalone Linux x86-64 objects and static libraries, see
[`freak runtime compile`](docs/runtime-library.md). This opt-in command does not
change normal application builds.

### Something real: typed lists

```rust
task dot(a: List<num>, b: List<num>) -> num {
    if a.length() != b.length() {
        say "dot needs equal-length lists"
        give back 0.0
    }

    pilot mut total: num = 0.0
    pilot mut i: int = 0

    repeat a.length() times {
        total += a[i] * b[i]
        i += 1
    }

    give back total
}

task main() {
    pilot a = List::filled(2.0, 1000000)
    pilot b = List::filled(4.0, 1000000)

    say dot(a, b).to_fixed(0)
}
```

```bash
freak run dot.fk
```

Output:
```
8000000
```

### New in v0.16.2

- Release archives ship FREAK's C runtime already compiled. Ordinary native builds link those objects when they match the selected toolchain; musl, cross, LTO, and `--size-sections` builds compile the runtime from source.
- `std::http_server` parses requests in one pass and answers pipelined requests in batches.
- `freak` and `hangar` animate while they work; `--reduced-motion` and `--no-animation` keep the plain output.
- The bundled V4 compiler is built from the release commit. `freak build --v4` uses the same `hangar.lock` and package store as `freak build`.
- Hangar is its own command: run `hangar` instead of `freak hangar`.

Full notes: [docs/releases/v0.16.2.md](docs/releases/v0.16.2.md). Older highlights remain in the [changelog](CHANGELOG.md).

---

## Hangar — The Package Manager

Hangar is FREAK's package manager. Projects have a `hangar.toml`. Dependencies come from Git. It's simple.

```bash
# Initialize a new project
hangar init my-project
cd my-project

# Add a dependency
hangar add package-name https://example.com/owner/package.git

# Install all dependencies
hangar install

# Remove a package
hangar remove package-name
```

`hangar.toml` looks like this:

```toml
[project]
name = "my-project"
version = "0.1.0"

[dependencies]
package-name = { git = "https://example.com/owner/package.git", version = "latest" }
```

`hangar add` and `hangar install` keep each package's sources in the project's
`.freak/store/`, by content hash, and pin the whole dependency graph in
`hangar.lock` (schema 2). Commit the lock, not the store. `hangar_modules/`
belongs to projects whose `hangar.lock` is still the older format; those keep
working.

---

## COCKPIT — V3 Procedural UI

[`packages/cockpit/`](packages/cockpit/README.md) provides a procedural
immediate-mode UI on the existing V3 compiler: layout, widgets, themes and
ordered input handling. It uses explicit-lifetime array/ByteBuffer handles and
indexed `ui::event_*` accessors, not `Squad` or a fictional `Window.poll()` API.
Calculator, settings and showcase examples run until close; a separate bounded
smoke and injected-event tests cover repeatable checks. Follow the package's
source-assembly instructions; immutable Hangar graph delivery remains pending.

The thin `std::ui` mechanism supplies the Win32/GDI window, indexed event queue,
integer drawing calls and rectangular clipping. The procedural COCKPIT path
has C and LLVM native Windows lifecycle coverage. It does not claim a native
macOS/Linux window backend, an owned event-list ABI, or C-backend shape storage;
the shape-based `Window`/`Canvas` convenience floor remains LLVM-only for
native execution. Widget order, bounded event queues and explicit cleanup
remain part of the package contract. No new compiler ownership or UI semantics
are introduced.

---

## More Syntax Highlights

### Pattern Matching (literal)

```rust
when status {
    1  -> say "soldier"
    2  -> say "destroyer"
    99 -> say "BRAIN"
    _  -> say "unknown"
}
```

> Variant types (`variant Contact { Soldier { … } }`) and the destructuring form (`when contact { Soldier { position } -> … }`) work in V4. V3.5 matches on literal values; use `shape` plus a tag field there.

**Freakium.** As of 2026-05-16, the project resolves to the empirical formula

$$\text{Fk}_{105585}\text{C}_{102553}\text{Py}_{21380}\text{Md}_{15748}\text{H}_{2193}\text{Y}_{1664}\text{Sh}_{614}\text{Tm}_{590}\text{Bt}_{435}\text{Ps}_{294}$$

Molar mass **274,234 g/mol**. The Fk:C ratio of ≈ 1.03:1 confirms the self-hosting threshold has been crossed — there is now more FREAK in FREAK than C in FREAK. Do not inhale. There is no good reason for this section to be between Pattern Matching and Error Handling.

### Error Handling (Python bootstrap and V4)

The general `result<T, E>` / `ok()` / `err()` surface with postfix `?` lives
in the Python bootstrap and V4. V3.5 does not
parse `result<T, E>` as a type. It does support `fs::read_checked(path)` with
`check result`, so a missing file is distinct from an empty one. New V3.5
code should prefer the strict checked-parsing methods (`word.parse_int()` /
`word.parse_num()` with `parse_status()`) for external input.

```rust
-- Propagate errors with ?
task load_config(path: word) -> result<Config, word> {
    pilot data = fs::read(path)?
    pilot cfg  = Config::parse(data)?
    give back ok(cfg)
}

-- Handle inline
check result load_config("settings.toml") {
    ok(cfg) -> use_config(cfg)
    err(e)  -> say "Config failed: {e}"
}
```

### The Training Arc

```rust
-- A bounded loop with a hard session cap
training arc until power >= 9000 max 1000 sessions {
    practice()
    receive_trauma()
    power = power + 1
}
```

### Doctrines (Traits, Python bootstrap and V4)

```rust
doctrine Displayable {
    task display(self) -> word
}

impl Displayable for Point {
    task display(self) -> word {
        give back "({self.x}, {self.y})"
    }
}
```

> Operator overloading via doctrines works in the Python compiler for `Add`, `Sub`, `Mul`, `Div`, `Rem`, `Neg`, `Eq`, `Ord`, and `Index`. V3.5 does not parse `doctrine`. V4 has doctrines, `IndexMut`, `dyn`-dispatch, and trait bounds.

---

## The Standard Library

| Name | What it gives you |
|---|---|
| `std::fs` | File I/O |
| `std::http` | HTTP/1.1 client over TCP sockets |
| `std::http_server` | Bounded HTTP/1 server: event loop, keep-alive, worker processes, binary bodies and strict framing; [deployment profile](docs/v35-http-floor.md) |
| `std::json` | Parse and serialize JSON |
| `std::json_document` | Handle-based JSON documents |
| `math::` builtins | `sqrt`, `pow`, `sin`, `cos`, `tan`, `floor`, `ceil` |
| `std::math` | Integer helpers such as `std_abs`, `std_pow`, `std_min`, `std_max` |
| `std::math3d` | 3D vector / matrix math |
| `std::string` / `std::convert` | String and conversion utilities |
| `std::algorithm` | Sort, search, aggregate |
| `std::time` | Dates, time zones, durations, stopwatches, formatting and parsing, after C#'s `DateTime` and `TimeSpan`; [guide with a C# phrasebook](docs/std-time.md) |
| `std::process` | Process arguments, environment access, and command execution (partial in V3) |
| `std::bytes` | `ByteBuffer` for binary I/O |
| `std::random` | OS secure random integers, ranges, and hex (`random_secure_*`); seeded `Rng` remains V4 |
| `std::crypto` | SHA-256, HMAC-SHA256, PBKDF2-SHA256 over `ByteBuffer` |
| `std::tls` | TLS 1.2/1.3 client and server sessions on TCP sockets |
| `std::ui` | Partial V3 Windows/LLVM Win32-GDI window, indexed events, and raw canvas |
| `std::test` | Assertion helpers for native project tests |
| `std::version` | Semver parsing, comparison, bumping, constraints |
| `std::zip` | ZIP archive read/write |

### `std::ramen` — Maverick Recipe (For When Tests Are Running)

Not actually a module. The official FREAK-developer snack. Serves one compiler. Total weight ≈ 274g (1 line ≈ 1 milligram; see §Freakium above for the formula).

| Ingredient | Amount | Role |
|---|---:|---|
| Fresh wheat noodles | 105.6g | The protagonist — chewy, alkaline, load-bearing |
| Pork chashu, sliced | 102.6g | The veteran — slow-braised, runtime-tested |
| Ajitsuke tamago, halved | 21.4g | Bootstrap egg — marinated 6h in shoyu-mirin |
| Nori, julienned | 15.7g | Documentation seaweed |
| Roasted garlic oil | 2.2g | Drizzle last |
| Shoyu tare | 1.7g | Built in advance, reheated |
| Sesame oil | 0.6g | Aromatics |
| White miso | 0.6g | Depth |
| Chili crisp | 0.4g | Windows of heat |
| Shichimi togarashi | 0.3g | The final dust |

**Method.** Render fat from chashu, deglaze, simmer 1.5L stock until a tare film holds. Cook noodles separately — they are self-hosting, 90s, no more. Assemble: tare → broth → noodles → chashu → tamago → nori. Finish: garlic oil → sesame oil → miso swirl → chili crisp → shichimi. Do not stir until the diner has seen the bowl.

**Vibes rating:** `MUV_LUV` — heavy, balanced, slightly dangerous.

> This is not a real module. It compiles in your mouth, not the compiler. Do not `use std::ramen;`.

> The bible also describes `std::thread`, `std::anime`, `std::narrative`, `std::ffi`, `std::os`, `std::panic`, `std::regex`, `Shared<T>` / `Weak<T>` / `size_of<T>()`, and a few more. Those ship with V4 — see [freak-conformance-audit.md](freak-conformance-audit.md) §7 for the per-module status. The ordinary `std::test` assertion helpers are available to native project tests; richer test blocks and annotations remain V4 work.

---

## Testing

The installed native CLI builds and runs each source file declared in the
project's `[tests]` table as a separate native program. Tests use the same
immutable package graph and selected backend as project builds.

```bash
freak test --locked --offline
freak test --c --locked --offline
freak test --json --jobs=2 --timeout-ms=30000
```

Declare test names and relative source paths in `hangar.toml`:

```toml
[tests]
arithmetic = "tests/arithmetic_test.fk"
```

Each test file supplies an ordinary `task main()` and can use assertions such
as `std::test::test_assert_int`. Build errors, failed assertions, spawn errors,
signals and timeouts produce failed test results and a nonzero command status.
Reports retain test-name order; `--json` selects structured results.

The source checkout also has a separate Python regression harness:
`python -u tests/suite/run_tests.py`. It is a development tool and is not
required by installed native project tests. The richer test-block and
annotation framework described in the bible remains development V4 work.

---

## Compiler Pipeline

FREAK is **self-hosting** — the compiler is written in FREAK itself.

```
.fk source
    │
    ▼
  Lexer          → tokens
    │
    ▼
  Parser         → AST
    │
    ▼
  Type Checker   → typed AST
    │
    ├──── LLVM backend (default) ──→ .ll (LLVM IR) ──→ native binary
    │
    └──── C backend (--c flag) ────→ .fk.c ──────────→ native binary
```

Both backends produce native binaries via Clang. Build and run accept
`--O0`, `--O1`, `--O2`, and `--O3` for optimization, `--flto` for full LTO,
and `--tlto` for thin LTO. The existing `--opt=0..3` and `--lto=off/thin/full`
flags remain supported. The LLVM IR path supports cross-compilation
(`--target=`); cross builds require `--lto=off`.

On native Linux, `freak build --size-sections` and `freak run --size-sections`
request function and data sections from Clang and let the ELF linker discard
unreferenced sections. The option works with C, textual LLVM, and IRBuilder.
IRBuilder objects retain their native section layout. Runtime objects built for
this profile have a distinct cache identity. The profile keeps debug information
and requires LTO to be off.

Release archives carry FREAK's C runtime already compiled, in
`runtime/prebuilt/`, so ordinary native builds only compile your program and
link. `freak` accepts exactly the objects it was built with, and only while
the runtime sources beside them are unchanged; anything else compiles the
runtime from source as before. Cross, LTO, `--size-sections` and non-default
runtime builds always use the sources. The packaged objects have no debug
information: to step into the C runtime itself, build with
`FREAK_RUNTIME_BUNDLE=off`.

Source builds can reuse verified runtime object files across programs while
compiling user code and linking afresh. Reuse requires a complete compiler,
support-library, runtime, and header context, and a private cache directory.
Unavailable, unsafe, busy, or unsupported caches fall back to source builds.
Set `FREAK_RUNTIME_CACHE=off` to disable runtime-object reuse.

The existing complete-program `run` cache remains available. With a proven
runtime context, it also detects SDK and included-header changes. Unsupported
tool contexts retain the previous source, package, compiler, linker, and binary
freshness checks; this fallback does not add guarantees for SDK changes or
hidden wrapper dependencies. Windows DLL closures and macOS shared-cache
libraries remain conservative boundaries for runtime-object reuse.

What the compiler, linker and runtime-context probes prove is kept between
runs in the same cache, keyed by the tool environment, the working folder and
the resolved `clang`. A later `run` re-checks the type, size, modified time and
change time (ctime) of every file the proof read, the folders holding them, the
`PATH` folders it searched, the `LD_LIBRARY_PATH` folders and loader cache,
every header search folder (and each subfolder on the way to a header it used,
so a header that appears later is seen), and the paths in earlier search
folders where a header it used could have been found instead. A folder or file
reached through a link is checked at both ends. It proves everything again on any change, after a day, or
when a file's modified or change time is less than 2 seconds old. A rewrite
that restores the old modified time still moves the change time, so it is
seen; facts aren't kept on platforms that can't report a change time. Set
`FREAK_RUN_TOOL_FACTS=off` to prove the toolchain on every run.

---

## Project Status

FREAK's shipping compiler is the **self-hosted V3** — FREAK compiles itself
and emits native binaries. V3 is **actively hardened, not stable**: it ships
and compiles real programs, but its diagnostics, edge-case semantics, and
platform parity are still being tightened, and breaking fixes can land in any
release. Pin a version and read `freak-conformance-audit.md` before depending
on sharp edges.

| Milestone | Status |
|---|---|
| Self-hosting compiler (V3) | ⚠️ Shipping self-hosted — actively hardened, not stable |
| LLVM IR backend (default) | ✅ Complete |
| C backend (`--c`) | ⚠️ Portability target — scalar/control/word, typed lists, and owned shapes execute on C and LLVM; native UI parity remains separate |
| Native CLI (`freak build`/`run`/`check`/`transpile`/`test`) | ✅ Native project tests use the selected backend and immutable package graph |
| Hangar package manager | ✅ Complete |
| Cross-compilation (`--target=`) | ✅ Complete |
| Optimization levels (`--opt=0..3`) | ✅ Complete |
| One-command install (Linux/macOS/Windows) | ✅ Complete |
| CI/CD with 4-platform releases | ✅ Complete |
| Phase-1 borrow checker (`--strict-borrow`) | ✅ Complete |
| Audit suite (`audit-conformance` / `audit-trust` / `audit-science` / `audit-miracles` / `foreshadow-audit`) | 🧰 Source-checkout Python tools; not embedded in release archives |
| `std::fs`, `std::time`, `std::bytes`, `std::http`, `std::json` | ✅ Complete |
| `std::process` | ⚠️ Partial — V3 exposes `args_count()` / `arg(index)`, environment access, and command execution; `args() -> List<word>` remains unimplemented |
| COCKPIT UI framework | 📐 Maverick source preview (`packages/cockpit/` source-only facade over V3 primitives); widgets/themes are not shipped V3 surfaces |
| LLVM DWARF debug info | ✅ Minimal line tables; JIT deferred to V4 |
| V4 self-hosting compiler | ⚠️ The default compiler: compiles itself, with variants, full borrow checking, generics, `dyn` and `Shared<T>`. Mood/prob/power, squadron concurrency and error voices are planned |
| HFML (markup language) | 📐 Planned |

The language specification is in [`freak-full-bible.md`](freak-full-bible.md). The bible-vs-implementation audit — and the roadmap from v0.13.x to V4 to 1.0.0 — lives in [`freak-conformance-audit.md`](freak-conformance-audit.md). Development checklist: [`freak-todo.md`](freak-todo.md).

---

## Contributing

For compact symbol and call-site lookups over MCP, see the [local code graph](tools/code_graph/README.md).

Read the bible first (`freak-full-bible.md`). It is the authoritative source. If something in the code disagrees with the bible, the bible wins.

Then fork, write a test and open a PR. How to build everything, and the rules nobody reads, are in [CONTRIBUTING.md](CONTRIBUTING.md).

---

## License

MIT. Do whatever you want. Just know the `std::narrative` death flag system is watching.

---

<div align="center">

*"It was always going to end this way."*  
*— COCKPIT mono_no_aware theme, on program exit*

</div>
