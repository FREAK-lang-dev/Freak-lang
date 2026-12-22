category: v4
---
V4 now runs `Shared<T>` and `Weak<T>` handles inside shapes, tuples, arrays, routes, lists, map values, generic types and other handles. `Shared<dyn D>` works too, and `Shared::new(v)` works out its type by itself. A borrow view or a `SharedMut` guard can be passed on, called on, looped over and, for a guard, replaced as a whole. A `maybe` or `result` value can live in a box too.
