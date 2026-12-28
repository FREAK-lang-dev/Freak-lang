category: perf
---
V4 now checks each newline once for an implied opening brace in the final
lexer pass over files with `done` blocks. It also reads indentation once
per line when matching those blocks.
