category: hangar
issues: 645
---
On Windows, `freak` and `hangar` work in a project that was made in an Administrator terminal. Windows makes the Administrators group the owner of such a folder, and *FREAK* refused to write `hangar.toml` and `hangar.lock` there.
