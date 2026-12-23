category: fixes
---
`freak run` no longer stops with a raw "cannot read complete file" when another build replaces its run proof mid-read; it refuses to launch and explains the shared output, as it does for any other replacement.
