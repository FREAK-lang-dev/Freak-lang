category: tooling
---
`freak doc file.fk --test` builds and runs the ```freak examples in your doc
comments, like `cargo test --doc`. Each example is a program that imports
the module it documents; it passes when it builds and exits 0. Mark a fence
`ignore`, `no_run`, `compile_fail` or `should_panic` to change that, and
start a line with `# ` to hide setup code from the page but keep it in the
test.
