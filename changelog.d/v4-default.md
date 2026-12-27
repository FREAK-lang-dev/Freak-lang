category: v4
compat: `freak build`, `run`, `check` and `test` use *V4* for single files and for projects whose packages all say `edition = "alternative-4"`. A V3.5 script with statements outside `task main()` needs `--v3.5`, or a `task main()`. `FREAK_DEFAULT_COMPILER=v3.5` keeps V3.5 for a whole shell or CI job. See the [migration guide](docs/v4-migration.md).
---
*V4* is the default compiler. Projects that aren't marked for it, or that use a package that isn't, still build with *V3.5*, and a one-line note says why. `--v3.5` and `--v4` choose for one command. `freak init` and `hangar init` start new projects on V4, V4 builds show the same live build view as V3.5, and `--timings` works with both.
