category: tooling
---
`freak build`, `run`, `check` and `test` take `--v3.5`, the counterpart of `--v4`. V3.5 stays the default. `FREAK_DEFAULT_COMPILER=v4` tries the coming switch: single files and projects whose packages all say `edition = "alternative-4"` build with *V4*, and every other project keeps *V3.5* with a one-line note that says why.
