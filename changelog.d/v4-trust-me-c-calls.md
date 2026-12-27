category: v4
compat: Calling a task declared in an `extern` block, or a C function pointer, outside `trust me` is now a compile error in V4. Put the call in `trust me "why it is safe" { ... }`. V3.5 and packages written for it are unchanged.
---
*V4* asks for `trust me` around every call into C, as the bible says: C code is outside the ownership checker, so the program has to say why the call is safe. Any honor level will do, and declaring or naming a C task still needs nothing. `freak audit-trust` now lists the C calls inside each block, any C calls outside one, and the blocks of V4 files it used to skip.
