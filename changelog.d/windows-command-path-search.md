category: runtime
issues: 622
---
On Windows, `process::command_new("name")` searches `PATH` for `name.exe`, as it does on Linux and macOS. `freak` now finds a Clang that is only on `PATH`. Relative `PATH` entries and batch files are not searched. A name with `.exe` that no entry has still means the current folder, as before.
