category: v4
issues: 250
compat: Overflow, division by zero, failed conversions and bad text requests exit 101 (they used 1 or 134), and so does every panic of a program from `freak build --v4` (it used 134).
---
Every *V4* panic ends the program with status 101, whatever went wrong, so a script or service manager can tell a FREAK panic from an ordinary failure. `build_v4.py --panic abort` still aborts instead.
