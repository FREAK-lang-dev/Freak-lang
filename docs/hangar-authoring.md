# Hangar Package-Authoring Guide

How to write, version, depend on, and publish a Hangar package. Covers the
shipping Hangar commands (`init`, `add`, `remove`, `install`, `update`,
`outdated`, `version`, `audit`, `publish`); the registry web UI and search
remain in progress per `hangar-expansion-plan.md`.

Initialization preserves existing entries and publishes a new project without
replacement. Initializing an existing project currently requires destination
directories owned by the caller with no group/other write permission on POSIX,
or a private write ACL on Windows. Support for ordinary writable destinations
is tracked in [#164](https://github.com/FREAK-lang-dev/Freak-lang/issues/164).

Legacy mutating commands hold the project graph lock and refuse unsupported
locks or retained transaction journals. Keep the project directory in place
while they run: their command bodies still use its pathname, so replacing the
directory externally can redirect their effects. Carrying the held directory
identity through every legacy effect is tracked in
[#165](https://github.com/FREAK-lang-dev/Freak-lang/issues/165).

## 1. Layout of a package

A package is a directory with a `hangar.toml` manifest at its root. The
convention (see `packages/cockpit/hangar.toml` and
`packages/muvluv/hangar.toml`) is:

```toml
[project]
name = "greeter"
version = "0.1.0"
author = "Your Name"
description = "A tiny greeting library for FREAK."

[dependencies]
```

- `[project] name` / `version` are required. `author` and `description` are
  optional but recommended — `hangar publish` surfaces them.
- `[dependencies]` starts empty. Each entry maps a package name to a Git
  source plus a version constraint (section 3).
- `[native]` (optional) lists the native C libraries your `extern [C]`
  blocks bind, each with its mode: `sqlite3 = "link"` or `greet = "load"`.
  A dependency's extern block whose library isn't listed here fails to
  build. See [native-ffi.md](native-ffi.md#in-a-hangar-project).
- Consumers of your package get your source tree in their project's
  `.freak/store/`, under its content hash. Keep the root tidy: source files at the top
  level (or `src/`), one entry-point `<name>.fk` matching the package name.

## 2. Worked example — `greeter` 0.1.0

Create and scaffold the project:

```bash
freak hangar init greeter
cd greeter
```

`init` writes `hangar.toml`, a `src/main.fk` hello stub, and an empty
`hangar_modules/` directory (used only by projects with an older lock). Replace the stub with the library:

```fk
-- greeter.fk -- a tiny greeting library
task greet(name: word) -> word {
    give back "Hello, {name}! Your mission has begun."
}
```

Set the manifest fields and check the version command:

```bash
freak hangar version        # shows: greeter v0.1.0
freak hangar version minor  # bumps to 0.2.0 (major | minor | patch | <explicit>)
```

Depend on it from an application using the Git form:

```bash
freak hangar add greeter https://github.com/example/greeter.git 0.1.0
```

which records in the application's `hangar.toml`:

```toml
[dependencies]
greeter = { git = "https://github.com/example/greeter.git", version = "0.1.0" }
```

then installs and pins:

```bash
freak hangar install   # fills .freak/store/, writes hangar.lock
freak hangar audit     # verifies installed trees against hangar.lock
```

`hangar.lock` pins each package (`[[package]]` with `name`, `version`,
`source`, `sha256`) — commit it so every checkout resolves identically.
The first time Hangar fetches a registry version it checks the archive
against the sha256 the registry published for it, and refuses one that
doesn't match. Registries are reached over https only; plain http works for
a registry on this machine (`localhost`, `127.0.0.1`, `[::1]`) or with
`HANGAR_ALLOW_HTTP=1`, which is meant for test registries.
`hangar update [name]` re-resolves to the newest matching version;
`hangar outdated` reports drift without changing anything.

## 3. Version constraints

For registry packages (no `git` key), depend with a SemVer constraint:

```toml
[dependencies]
muvluv = "^1.2.0"   # compatible with 1.x.x, >= 1.2.0
```

Supported operators: `^` (compatible), `~` (patch-compatible), `=` (exact),
`>=`, `<`, `>`, `<=`, and bare versions (treated as `^`). `latest` tracks the
newest release. Prefer `^` ranges in libraries and exact pins in applications.

## 4. Publishing checklist

1. `hangar.toml` has name, version, author, description.
2. `CHANGELOG.md` has an entry for the version: a heading that names it
   (`## 0.2.0`, `## [0.2.0] - 2026-11-24` or `## v0.2.0`) with at least one
   line under it. The registry refuses a version without one, and
   `hangar publish` checks it before packing. Point `[project] changelog` at
   another file if yours lives elsewhere; a declared changelog also ships in
   the archive. With a hangar older than 0.16, list it under `[assets]`
   (`changelog = "CHANGELOG.md"`) so the registry finds it in the archive.
3. `freak hangar publish --dry-run` is clean.
4. `freak hangar publish` uploads; `hangar.lock` consumers re-resolve on
   their next `hangar update`. The registry runs its archive checks first
   and refuses an archive that breaks them (links, paths that climb out of
   the package, oversized or malformed archives), listing every problem.
   A registry that reviews new versions answers "submitted for review" with
   the archive's sha256 and a status link; the version appears once the
   review passes. `--ai-review` allows AI-assisted review of the package,
   and `--no-ai-review` declines it (a person reviews it instead).
5. Tag the release in Git so `git`-form consumers can pin it.

Login once with `freak hangar login` before publishing. Transitive
dependencies are resolved from each dependency's own `hangar.toml` at install
time — keep yours accurate.
