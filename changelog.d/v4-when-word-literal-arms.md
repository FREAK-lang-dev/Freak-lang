category: v4
---
V4 builds a `when` over a `word` with string literal arms
(`when name { "Takeru" -> ... }`), which V3.5 already accepted; it used to
stop with "native word operators require compiler-owned intrinsic
identities".
