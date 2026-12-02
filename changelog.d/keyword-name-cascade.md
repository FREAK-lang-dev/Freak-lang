category: v35
---
Rejecting a reserved word as a name (`pilot result = 1`) is now one error: later
uses of that name, including inside `{...}` interpolation, are no longer reported
again, and errors inside an interpolation quote the real source line.
