category: perf
---
*V3.5* runtime word and list hot paths are faster across both the C and LLVM backends: small-word slab allocations use a lock-free per-thread freelist cache, small LLVM and C words allocate from the slab with O(1) direct-indexed LLVM ownership metadata, integer formatting uses a two-digit lookup table across `word_from_int`, `WordBuilder::append_int`, and `print_int`, `llvm_word_eq` and `llvm_word_to_int` take fast paths, ASCII case/trim avoid libc locale calls, and `List<int>`/`List<num>` joins format directly into a stack buffer.
