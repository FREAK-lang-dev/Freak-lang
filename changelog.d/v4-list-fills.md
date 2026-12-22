category: v4
compat: `[v; N]` over a shape whose program supplies its own `Cloneable` impl is now refused. V4 used to copy the first value into every slot without calling your `clone`.
---
V4 can fill a fixed array with words or lists: `[[]; 3]`, `["" ; 8]` or `[row; 4]` gives every slot its own copy. Task values can also take and give back lists.
