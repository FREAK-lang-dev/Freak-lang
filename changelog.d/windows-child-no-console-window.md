category: runtime
---
On Windows, a GUI program (one with no console of its own) that starts a
console program with `process::command_spawn`/`command_run` no longer opens
a console window for the child. Programs that have a console behave as before.
