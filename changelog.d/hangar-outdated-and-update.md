category: hangar
issues: 201, 202, 203
---
`hangar outdated` reads `hangar.lock` directly, so it works on a fresh clone
before anything is installed. It only offers updates your constraints allow
and lists newer releases outside them separately. `hangar update <name>`
fails when no dependency has that name instead of reporting success.
