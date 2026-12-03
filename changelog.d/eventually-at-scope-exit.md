category: fixes
compat: An `eventually` body used to run inline where it was written; it now runs when its scope exits. Code that relied on the inline order needs the statements moved out of the block. `give back`, `break` and `continue` that would leave an `eventually` body are now rejected.
---
V3.5 now runs `eventually` blocks when their scope exits, on both the C and
LLVM backends: at the end of the block, on `give back` (after the return
value is computed), and on `break`/`continue`, newest first. Before this they
ran inline where they were written, so cleanup could happen before a
resource's last use. They do not run on `process::exit` or a panic.
