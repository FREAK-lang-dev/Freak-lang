category: std
---
`say_err` prints a line to stderr, and `io::write` / `io::write_err` print
without a newline (stdout is flushed), for prompts and progress output. V3.5.
