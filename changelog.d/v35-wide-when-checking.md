category: perf
---
V3.5 checks wide `when` blocks without repeatedly decoding their earlier arms. Integer, word and boolean duplicate checks use indexed equality where possible. Mixed numeric comparison rules and diagnostic order are unchanged.
