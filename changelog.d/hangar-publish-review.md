category: hangar
compat: Registries must use https. Plain http still works for loopback hosts, or anywhere with `HANGAR_ALLOW_HTTP=1`.
---
The first time Hangar fetches a registry version, it checks the archive against the sha256 the registry published for it, before the lock pins that hash. `hangar publish` takes `--ai-review` or `--no-ai-review` and prints the archive's sha256. When a version is held for review, it says so and gives a status link. When the registry refuses an archive, it lists every problem.
