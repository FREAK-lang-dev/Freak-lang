category: fixes
---
`freak bootstrap-v4` in Git Bash on Windows can read the Git checkout again.
Before, `--locked` skipped its check against the Git commit without saying so,
and an unlocked bundle couldn't name the commit it was built from.
