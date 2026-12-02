category: security
issues: 287
---
Hangar recovery re-checks that a retained transaction history directory is
still private (owner-only on POSIX, owner-only DACL on Windows) before it
creates recovery files there, and refuses to recover otherwise. New runtime
builtin `fs::private_dir_checked(dir)` backs the check.
