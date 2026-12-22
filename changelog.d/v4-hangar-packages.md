category: v4
compat: V4 no longer reads packages from `hangar_modules/`; run `freak hangar install` or `freak hangar update`, or let `freak build --v4` fetch them.
---
`freak build --v4` (and `run`, `check`, `test`) builds projects with Git and registry packages: it resolves, fetches and verifies them as `freak build` does, with the same `hangar.lock`, store, `--locked`, `--offline` and `--frozen`, and it refuses a source file `hangar.toml` does not declare.
