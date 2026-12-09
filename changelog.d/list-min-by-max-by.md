category: language
compat: V3.5 requires the matching runtime with API marker `freak-v3-runtime-api-10`.
---
V3.5 adds `list.min_by("field")` and `list.max_by("field")` for lists of
shapes. Select by an `int` or `num` field and get the whole shape back. Ties
keep the first element, and calling either method on an empty list panics.
