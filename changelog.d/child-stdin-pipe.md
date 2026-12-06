category: apis
---
Programs can now talk to a child process's standard input: `process::command_stdin_pipe(job)`
before spawning, then `process::command_write(job, text)` (0 queued, -1 no pipe,
-2 stdin closed, -3 over 64 MiB waiting), `process::command_stdin_pending(job)` and
`process::command_close_stdin(job)`. Writes never block and a child that stops
reading can't kill the program with SIGPIPE, so language servers and REPLs can run
under `command_spawn` + `command_poll`. V3.5, C and LLVM backends, Windows and POSIX.
