category: v4
---
*V4*'s checker refuses a list or map whose elements hold loans, such as `List<(lend mut Ship, int)>`, and says so at the declaration. `freak check` and the editor used to accept it, and only the build stopped.
