# Contributing to FREAK

What are you doing here reading this .md, bro? Just open a PR already.

Nobody cares about the paperwork. I'll have Claude check it out. If it's good, it goes in. If it ain't, well, I'ma leave a comment.

*— TeRiRi*

---

Still here? Okay, here's the short version.

## What to do

1. **Small thing?** Fix it and open a PR. Typos, bugs, better error messages, docs, tests: you don't need to ask.
2. **Big thing?** New syntax, a new std module or a new command: open an issue first and show us some example code. It's sad to say no to a week of work.
3. **Found a bug but don't want to fix it?** An issue with a small `.fk` file that breaks is already a contribution.
4. **Found a security hole?** Not in an issue, please. See [SECURITY.md](SECURITY.md).

## What makes a PR good

- It does **one thing**.
- It has a **test** that fails without your change.
- The checks are **green**. Your PR runs on Linux; macOS and Windows get their turn right before it merges. A cancelled Mac job is not your fault.
- If users will notice it, it has a [changelog note](changelog.d/README.md).

Used AI? Fine, so do we. Wrote every letter by hand? Also fine. Either way it's your PR, so you should be able to explain what it does.

## What happens next

Claude reads it first and may leave comments. TeRiRi has the last word. If nobody answers for a week, poke us. We forgot, we're not mad.

## The one unforgivable sin

Renaming `pilot` to `var`, `task` to `fn`, or anything else that takes the anime out of FREAK. The PR gets closed instantly and you're banned from contributing forever.

You were warned. It's even in the [Code of Conduct](CODE_OF_CONDUCT.md).

## Building FREAK

You want to know how to build it? Yeah, good question. We don't know either, it changes every day.

A short history of the correct answer:

- First you needed Python, because the compiler was written in Python.
- Then the compiler was written in FREAK, so you needed FREAK to build FREAK. To get FREAK, you needed Python.
- Then FREAK could build itself, and we were very proud. Then we started V4.
- So V3.5 built V4. V4 was going to replace V3.5, which was a bit awkward for V3.5.
- Now the last V4 can build the next V4. Where did the first V4 come from? Please don't ask it that, it gets emotional.

### What can be built, and how

Good news: most of it doesn't need the compiler built from source. [Install FREAK](README.md), run `freak doctor`, and you're set.

| I want to work on | What I need | How |
|---|---|---|
| Docs, typos, this file | A browser | The pencil button on GitHub. Really. |
| A FREAK program or example | An installed FREAK | `freak run hello.fk`, or `freak build hello.fk` |
| A package | An installed FREAK | `freak test` in the package folder, then `freak test --c` for the other backend |
| Sortie, the IDE | An installed FREAK | See `BUILD.md` in the sortie repository |
| The standard library | A source checkout, Clang and Python | [Build the `freak` command](#the-freak-command) once, then [test your change](#the-standard-library) |
| The `freak` command | A source checkout and Clang | [One script, about two minutes](#the-freak-command) |
| The compiler | A source checkout, Clang, Python and snacks | [Two commands](#the-compiler) |

### Building from source

You need Git, [Clang](https://releases.llvm.org/) 15 or newer on your PATH, and Python 3.10 or newer for the test scripts. Every command here runs from the root of the checkout. On Windows, use PowerShell, and type `python` for `python3` and `./build/freak.exe` for `./build/freak`.

```sh
git clone https://github.com/FREAK-lang-dev/Freak-lang.git
cd Freak-lang
```

#### The `freak` command

On Windows:

```powershell
.\build_cli.bat
```

On Linux and macOS, paste this into Bash. It's the same thing CI does:

```bash
(
set -e
tmp=$(mktemp -d)
flags="-O2 -w -Ifreakc/runtime freakc/runtime/freak_runtime.c -lm"

# V3.5: first from the C file we keep around, then twice more by itself
cat $(grep '^src/compiler/v3/' packaging/cli-sources.manifest) src/compiler/v3/main.fk > "$tmp/compiler.fk"
clang build/freakc_v3.fk.c $flags -o "$tmp/seed"
"$tmp/seed" "$tmp/compiler.fk" --c
clang "$tmp/compiler.fk.c" $flags -o "$tmp/first"
"$tmp/first" "$tmp/compiler.fk" --c
clang "$tmp/compiler.fk.c" $flags -o build/freakc_v3_stage2

# The freak command, built by the compiler you just built
cat $(cat packaging/cli-sources.manifest) > "$tmp/freak.fk"
build/freakc_v3_stage2 "$tmp/freak.fk" --c
clang "$tmp/freak.fk.c" $flags -o build/freak
cp build/freak build/hangar
)
```

Then see if it's alive:

```sh
./build/freak doctor
./build/freak run tests/hello.fk
```

This `freak` uses the `std/` and the C runtime from your checkout, so you can edit those without building it again. It doesn't have V4 inside, because only the release files do. For V4, see [the compiler](#the-compiler).

The Windows script also rewrites two files in `build/` that Git keeps track of. Leave them out of your PR: `git restore build` puts them back.

#### The standard library

1. Edit or add a module in `std/`. Pure FREAK if you can. C is only for things the system has to do: files, time, processes, the network.
2. Write a small program that uses your change and run it with both compilers:

   ```sh
   ./build/freak run my_test.fk
   python3 src/compiler/v4/tools/build_v4.py my_test.fk -o build/my_test
   ./build/my_test
   ```

3. Run the standard library tests:

   ```sh
   python3 -u tests/v3_std_library.py --freak ./build/freak
   ```

A new module also needs a line in `std/std.toml` and a place in the [bible](freak-full-bible.md).

#### The compiler

There are two. **V4** lives in `src/compiler/v4/`, and that's where new work goes. **V3.5** lives in `src/compiler/v3/` and only gets fixes.

For V4, one command builds the compiler and uses it on a program. The first time takes about a minute, and you don't need to build `freak` first:

```sh
python3 src/compiler/v4/tools/build_v4.py src/compiler/v4/examples/hello_world.fk -o build/hello-v4
./build/hello-v4
```

Then run the quick check:

```sh
python3 src/compiler/v4/tools/check_v4.py --fast
```

Bring the snacks for the full tests. The [V4 map](src/compiler/v4/README.md) shows what lives where, and the [V4 contributing page](src/compiler/v4/docs/CONTRIBUTING.md) has the rules and says which test proves what.

For V3.5, [build the `freak` command](#the-freak-command) again after every change, then run:

```sh
python3 -u tests/v3_legacy_golden.py ./build/freak
```

### When it doesn't go according to plan

Go down the list and stop when it works:

1. **Pull and try again.** Somebody merged something eleven minutes ago.
2. **Run `freak doctor`.** It checks Clang, the linker and everything FREAK ships with. `freak doctor --fix` repairs what it can.
3. **It can't find Clang?** Point `FREAK_CLANG` at the program itself, not at its folder.
4. **It says "ABI mismatch"?** Your `freak` and the files next to it are from different days. Install or build both again.
5. **It fails one way?** Try another: `--c` uses the C backend and `--v4` uses V4. If only one works, you've found a real bug. Congratulations!
6. **It only fails on Windows?** Yeah.
7. **Still broken?** [Open an issue](https://github.com/FREAK-lang-dev/Freak-lang/issues) with the output of `freak doctor --json`, the command you ran and the whole error, and check that there's nothing private in it. Also tell us what day it is, so we know which FREAK you mean.

It's not you. It's almost never you.

## Scope creep: know the signs

Scope creep is when you sit down to fix a typo and stand up with a new package manager.

**How it starts.** Always with one of these sentences:

- "While I'm here..."
- "It's basically the same code."
- "How hard can it be?"
- "We have our own at home."

**Why it's dangerous.** The typo is still there. The PR has 94 files and nobody can review it. One part breaks, so none of it can go in. And the thing you wanted to finish today is now waiting for a thing you invented at 3 AM.

**Why it's contagious.** You tell one person your idea. They say "ooh, and then it could also...". Now two people have it. There's no vaccine, and showing each other screenshots makes it spread faster.

**A documented case.** We wanted a programming language. A language needs packages, so we made a registry. Packages need a web framework, so we made one, and a UI framework for it, and another one for the desktop, and another one for everything else. Then the language needed an IDE. There are now plans for a database and a game engine. The patient is happy and can't be saved.

**How to live with it:**

1. Accept it. You have it, we have it. Everybody here is equal.
2. Write the new idea in an issue, so it doesn't get lost and other people can catch it too.
3. Give every idea its own PR. Ten ideas are ten PRs, and we're happy about all ten.
4. Finish the typo. Please. Somebody has to.

Creep as far as you want. Just creep one PR at a time.

> **Liberty for all, merge authority for one.**

## The long rules

You don't have to learn these. They're here for when you need one, or when a comment on your PR links to one.

- [The bible wins](#the-bible-wins)
- [New language features](#new-language-features)
- [Hardcoded values](#hardcoded-values)
- [Commits](#commits)
- [Branches](#branches)
- [Pull requests](#pull-requests)
- [Labels](#labels)
- [Fast local gate](#fast-local-gate)
- [For maintainers](#for-maintainers)

### The bible wins

[`freak-full-bible.md`](freak-full-bible.md) says what FREAK is. If the code disagrees with it, the code is wrong. If you think the bible is wrong, open an issue and we'll change the bible first. [Section 0.2](freak-full-bible.md) says what already works and what doesn't yet.

### New language features

Open an issue with the `type/language-design` label and tell us:

1. What it looks like. Show FREAK code.
2. What it solves that you can't do today.
3. What it does to the type checker, ownership and both backends.

These get a no, however good the code is:

- Anything that needs a garbage collector. FREAK uses ownership. [FreakScript](https://github.com/FREAK-lang-dev/freakscript) is the sibling with the garbage collector.
- Syntax that would fit just as well in any other language, without a very good reason. The weirdness is the design.

Something that's in the bible but not built yet isn't a new feature. Open an issue and say you want to build it.

### Hardcoded values

Hardcoding is not forbidden. Unexplained hardcoding is. For every new change:

- **Derive from the authoritative source.** Read counts, versions, package lists and platform capabilities from where they are defined (the root `VERSION` file through `tools/release_version.py`, the files in `std/`, the release workflow matrix) instead of writing them down again.
- **Centralize shared constants.** If two components need the same value, define it once and have both read it.
- **Name intentional constants.** `LAUNCHER_BUILD_TIMEOUT_SECONDS = 300.0`, not a bare `300` at the call site.
- **Explain the value.** Next to it, say why it exists, what invariant it represents and when it must change. `src/compiler/v4/llvm.lock` is a good model.
- **Keep deliberate pins pinned.** Security requirements (checksums, minimum versions, permissions), ABI values (layouts, sizes, wire and snapshot formats) and deterministic test expectations stay literal on purpose. Never compute a test's expected result from the code being tested.
- **Audit consumers when an invariant changes.** Find every consumer, mirror, document and CI check that depends on the value and update them in the same PR, or say in the PR why one is left.
- **Record compatibility revisions in the changelog.** A new or changed named API, ABI, cache, snapshot, lockfile or protocol version needs a [changelog fragment](changelog.d/README.md#compatibility-markers-and-protocol-versions) with the old and new identity, the reason and the consequences, even when the format is internal.

This is not a call to clean up the whole repository. Apply it to what you add or change, and fix old cases when you're already there.

### Commits

Commit often. We've lost work before by not doing it, and an extra commit costs nothing.

- One fix, test or doc change per commit.
- Start with a short summary that says what the commit does, then bullets if you need them:

  ```
  Add string_repeat to std::string

  - Repeats a word N times
  - Pure FREAK, no runtime changes
  ```

- Stage the files you mean. `git add -A` also picks up the things you forgot about.
- Never commit `.env` files, passwords, keys or compiled programs.

### Branches

Everything goes into `main` through a PR. Nobody can push to it directly, not even TeRiRi.

From outside? Fork the repository and open the PR from your fork. With push access, make a branch here:

| Prefix | For |
|---|---|
| `feat/<slug>` | New features |
| `fix/<slug>` | Bug fixes |
| `docs/<slug>` | Documentation |
| `chore/<slug>` | Build, CI, tools, dependencies |
| `refactor/<slug>` | Cleanup that changes no behavior |
| `release/v0.X.Y` | Preparing a release |

Some branches start with `claude/` or `teriri/`. Those are made by our agents.

Keep branches short-lived. If yours conflicts with `main`, rebase it.

### Pull requests

1. **One thing per PR.** A fix and a feature are two PRs.
2. **Include a test**, or say why there isn't one.
3. **Start the title with the area:** `[cli] Add freak check --strict`, `[std::fs] Add read_lines`, `[docs] Fix a typo`.
4. **Add a changelog fragment** if users will notice: one small file, described in [`changelog.d/README.md`](changelog.d/README.md). If they won't, the PR gets the `no-changelog` label.
5. **Keep the diff readable.** Don't reformat files you aren't changing.
6. **Leave `CLAUDE.md` alone.** It's for the agents and is kept up separately.
7. **Changing the C runtime?** It has to compile on Linux, macOS and Windows, and needs a FREAK program that tests it.

When your PR is ready, it goes into the merge queue. The queue tests it on all three systems and then rebases it onto `main`, so your commits land as you wrote them.

### Labels

Issues and PRs use the labels in [`.github/labels.yml`](.github/labels.yml): `area/*` for the part of FREAK, `type/*` for the kind of work and `status/*` for where it stands. They don't change what CI does, so pick the closest one and move on. Looking for something small? Try `type/good-first-issue`.

### Fast local gate

This takes seconds, builds nothing and doesn't need the internet:

```sh
python3 -u tools/check_contributor.py
```

It checks that the Python files parse and that nobody deleted the important documents. If you touched the compiler, the runtime, the CLI or the standard library, also run:

```sh
python3 -u -m freakc audit-conformance
```

Both green doesn't mean CI will be. It means CI won't fail for a silly reason.

### For maintainers

**Releases** are tagged on `main` after their files have been built and checked. See [docs/releasing.md](docs/releasing.md), and [docs/dev-releases.md](docs/dev-releases.md) for the one exception.

These live in the GitHub settings, not in the repository, so here's the list in case they ever need to be set again:

- `main` needs a pull request, passing checks and linear history, and merges go through the merge queue with rebase. There is no admin bypass.
- Release tags (`v*`) can't be deleted or rewritten.
- Secret scanning with push protection is on.
- Workflows can only read the repository unless they ask for more.
- Dependabot opens PRs for GitHub Actions updates ([`.github/dependabot.yml`](.github/dependabot.yml)).

---

*"The mission doesn't end just because you closed the PR."*
