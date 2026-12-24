category: v4
---
*V4* refuses to read a variable that has no value yet. `pilot a: int` declares it, and every path has to store a value before the first read, lend or capture; the error points at the read. Declaring now and storing later also builds, where it used to stop with "native rvalue not yet supported: Unknown".
