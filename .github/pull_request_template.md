## Summary

<!-- One or two sentences. What does this PR change and why? -->

## Area

<!-- Match the PR title prefix, e.g. compiler / std::fs / cli / runtime / ci / docs -->

## Scope

- [ ] V3
- [ ] V4
- [ ] Both
- [ ] Neither (tooling/docs/CI only)

## Semantic impact

- Language semantics changed?
- Runtime ABI changed?
- C backend impact?
- LLVM backend impact?
- Ownership/drop behavior impact?

## Changelog

<!-- One changelog.d/<slug>.md fragment per user-visible change (see changelog.d/README.md), or the `no-changelog` label. CI only warns. -->

- [ ] Fragment(s) added, or the PR is labeled `no-changelog`

## Checklist

- [ ] One concern per PR (no mixing a fix with a feature)
- [ ] A test was added or updated (or N/A explained below)
- [ ] `freak-todo.md` updated if this completes or progresses a milestone
- [ ] `freak-full-bible.md` updated if this changes language semantics
- [ ] CI is green on Linux, macOS, and Windows
- [ ] Branch is short-lived and rebased on current `main`
- [ ] No unrelated files in the diff
- [ ] New hardcoded values are named, documented (why, invariant, when to change), and derived from their authority where possible; consumers of any changed shared invariant were audited
- [ ] `git diff --check` clean

## Notes for reviewers

<!-- Anything reviewers should know: tradeoffs considered, follow-up work, areas of uncertainty. -->
