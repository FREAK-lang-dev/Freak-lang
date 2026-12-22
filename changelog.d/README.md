# Changelog fragments

Every pull request that changes something a FREAK user can see adds a
fragment here: one small file per change. At release time
`tools/changelog.py build` turns them into the `## X.Y.Z` section of the root
[`CHANGELOG.md`](../CHANGELOG.md) and deletes them. The short announcement in
`docs/releases/vX.Y.Z.md` is still written by hand.

## Writing one

Name it after the change, e.g. `changelog.d/bitwise-operators.md`:

```
category: language
issues: 193
compat: `|` between two expressions is now bitwise or; closures `|x|` and `|>` are unchanged.
---
Bitwise operators `& | ^ ~ << >>` (and `&=` `|=` `^=` `<<=` `>>=`) on `int`,
with Rust's precedence. V3.5 only; V4 follows in a later release.
```

Header keys (everything above `---`):

| Key | Required | Meaning |
|---|---|---|
| `category` | yes | Section of the changelog, see below |
| `pr` | no | PR number. Usually left out: the tool finds the PR that added the file |
| `issues` | no | Issues it fixes or closes: `193, 211`, or `freak-editors#4` for another repo |
| `refs` | no | Other PRs that are part of the same change, same format |
| `compat` | no | One line on what users must change or watch for. Also listed under *Compatibility and migration* |
| `perf` | no | The measured effect, with a link to the evidence (bench file, CI run, PR comment). No link, no claim |

Under `---`: one to three user-facing sentences in Markdown. Say what users
get, not how the code changed. Name the compiler when it matters: *V3.5*
for `freak build`, *V4* for `freak v4` and the V4 compiler.

## Categories

| Key | Section |
|---|---|
| `language` | Language and syntax |
| `v35` | V3.5 compiler |
| `v4` | V4 / Project 00-Unit |
| `runtime` | Runtime |
| `std` | Standard library |
| `apis` | New and stabilized APIs |
| `targets` | Compilation targets and platform support |
| `hangar` | Hangar |
| `tooling` | CLI and developer tooling |
| `editors` | Editor integration |
| `perf` | Performance |
| `security` | Security |
| `fixes` | Bug fixes |
| `limitations` | Known limitations |

*Compatibility and migration* is filled from the `compat:` lines. A PR that
makes several unrelated changes adds several fragments.

## Compatibility markers and protocol versions

Every introduction of or change to a compiler/runtime/stdlib API or ABI marker,
package-lock format, cache schema, compiler snapshot schema, or other named
inter-component protocol version requires a changelog fragment, even if the
change is internal and has no language-level breaking change. Record the
old and new identities (or the first identity when introducing a contract),
the capability or format change that required the revision, and compatibility
consequences such as required upgrades, regeneration, cache invalidation or
supported legacy readers. Use `compat:` for applicable migration steps; do
not call a payload mismatch a language-level breaking change. A dependency
version pin or isolated test fixture is not itself an inter-component protocol.

This requirement takes precedence over the docs/refactor exemption below;
`no-changelog` is not a substitute for recording a contract revision.

## When no fragment is needed

CI, tests, benchmarks, refactors nobody can observe, planning files and
docs-only changes. If such a PR touches `src/`, `freakc/`, `std/` or
`packaging/`, the `CI scope` job prints a warning; label the PR
`no-changelog` to say it was on purpose. The warning never blocks a merge.

## Next release

`next.toml` lists what is planned but not merged yet (*in progress*,
*proposed*, *deferred*). `python -u tools/changelog.py status --open` shows the
whole picture: merged fragments, open PRs that carry fragments, and that
plan. Only merged fragments ever reach `CHANGELOG.md`.

## Release prep

```
python -u tools/changelog.py audit v0.16.0 origin/main   # merged PRs with no fragment or label
python -u tools/changelog.py build 0.16.1 --codename "..." --dry-run
python -u tools/changelog.py build 0.16.1 --codename "..."
```

Then end the announcement with a link to the new section.
