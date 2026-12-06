category: hangar
---
A Hangar project's own sources (its entry and modules) can now declare
`extern [C, ...]` blocks, so an app built with `freak build` in a project can
call C libraries. Dependencies still can't: two packages could bind the same
C symbol.
