category: runtime
compat: V3.5 now requires the runtime with API marker `freak-v3-runtime-api-12` (was `freak-v3-runtime-api-11`). Upgrade the whole install; `freak doctor` flags a mismatch.
---
The V3.5 runtime API moves from `freak-v3-runtime-api-11` to
`freak-v3-runtime-api-12`: compiled programs call new helpers for lists of
numbers and booleans. FREAK source and the ABI (`freak-v3-abi-1`) don't change, and
standard library bundles that ask for level 11 still work.
