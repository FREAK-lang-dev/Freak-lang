category: targets
---
V4 wasm32 modules can read files: `fs::read` resolves paths against the
directories the WASI host grants (`wasmtime --dir`, or `--dir` on
`run_wasi.mjs`) and behaves as it does natively inside them. The wasm runtime
also reads the WASI environment, clocks and random source, ready for the V4
std surfaces that will use them.
