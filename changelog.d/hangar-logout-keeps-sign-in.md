category: hangar
issues: 199
---
`hangar auth logout` only forgets the local sign-in once the registry
confirms the session is revoked (or already gone). If the registry can't be
reached, the sign-in is kept so you can retry, and the command exits 1.
`hangar auth logout --local` forgets it without asking the registry.
