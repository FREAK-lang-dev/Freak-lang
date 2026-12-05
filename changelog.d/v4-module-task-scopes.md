category: v4
---
V4 gives tasks module scopes: each module of a multi-file build may have its
own private `helper`, a local may reuse another module's private task name,
and two modules may launch the same name (import one under another name with
`as`). Such tasks get module-qualified symbols (`ops::alpha::helper`). Types,
constants and globals still share one namespace across modules.
