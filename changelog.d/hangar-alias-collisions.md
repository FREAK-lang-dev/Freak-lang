category: hangar
issues: 198
---
A manifest that declares both `foo-bar` and `foo_bar` is refused when the
graph is built, since both would import as `foo_bar`. Before, the first
build picked one and wrote a lock the next run rejected.
