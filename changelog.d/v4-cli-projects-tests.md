category: v4
---
`freak build --v4`, `freak run --v4` and `freak check --v4` without a file build the entry a
`hangar.toml` project declares (`--manifest-path=PATH` picks the manifest), and `freak test --v4`
builds and runs each project test with the V4 compiler. Projects with package dependencies are
refused by name until V4 loads Hangar packages.
