category: v4
compat: V4 used to apply the `?` in `a + f()?` to the whole sum.
---
V4: `?` belongs to the call right before it, so `a + f()?` adds the unwrapped value.
