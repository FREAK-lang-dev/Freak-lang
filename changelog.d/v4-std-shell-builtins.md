---
category: v4
---
V4 builds programs that call V3.5's `fs::make_dir`, `fs::list_dir`,
`process::exec`, `process::exec_capture`, `process::set_env`,
`process::input`, `process::executable_path`, `process::stdout_is_terminal`
and `process::platform_is_windows`, and V3.5's `process::command_*`
tickets (configure, spawn or run, feed stdin, capture or inherit output)
and the checked file system calls (`fs::*_checked`, `fs::*_ticket`,
`fs::result_*`, `fs::canonical_path`, `fs::sha256_bytes`,
`fs::read_checked`) and the TCP calls (`tcp::socket_*` and the legacy
`tcp::connect` / `send` / `recv`), with V3.5's results. V4 flushes what the program printed before it runs a
shell command, so the command's output always comes after it.
`fs::read_checked` needs the built-in `fs::read`: a file that declares or
imports its own `fs::read` gets a named error and must rename it.
