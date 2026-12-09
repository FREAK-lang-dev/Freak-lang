category: language
issues: 466
---
`0x` and `0b` literals now take all 64 bits as `int`'s two's-complement bit
pattern, so `0x8000_0000_0000_808A` or `0xFFFF_FFFF_FFFF_FFFF` (`-1`) can be
copied straight from a spec. Decimal literals keep the signed range. V3.5 and V4.
