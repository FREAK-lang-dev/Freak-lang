category: v4
---
`freak build file.fk --v4 --shared` builds a shared library: a DLL on Windows, a `.so` on Linux. Every `launch task` marked `@extern_callback("C")` can be called by its own name from C, C# or a Unity script. macOS `.dylib` files are not covered yet. See `docs/shared-libraries.md`.
