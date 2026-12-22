category: apis
---
`process::command_pty(job, columns, rows)` runs a command on a terminal
(a pseudo-terminal on Linux and macOS, ConPTY on Windows 10 1809+), so shells
and interactive programs behave as they do in a terminal window: colors,
prompts, line editing and Ctrl+C. `process::command_resize` changes its size
while it runs, and `process::command_take_stdout_bytes` /
`command_take_stderr_bytes` hand over output as it arrives so long sessions
never reach the capture limit. V3.5 only.
