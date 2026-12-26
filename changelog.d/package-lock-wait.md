category: hangar
---
Two freak commands in the same project no longer collide: `freak run` right
after an editor started a background check used to stop with "graph
preparation is active or private cache lock is unavailable". The second
command now waits its turn, up to 15 seconds.
