category: perf
---
V4 now computes short MIR column digests without a temporary array, so
borrow-check validation keeps reading these columns even when no scratch
array handles remain.
V4 includes dynamic dispatch facts directly in the same digest and rejects
incomplete digests when a larger column runs out of scratch handles.
