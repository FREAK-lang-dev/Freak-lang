---
category: v4
---
V4 builds programs that call V3.5's `fs::make_dir`, `fs::list_dir`,
`process::exec`, `process::exec_capture`, `process::set_env`,
`process::input`, `process::executable_path`, `process::stdout_is_terminal`
and `process::platform_is_windows`, with V3.5's results. Output a program
printed before a shell command now always appears before the command's own.
