category: perf
perf: Parsing 65x to 416x faster on string-heavy documents and 3.2x on numbers, with peak memory down from 155-934 MB to 16 MB ([benchmarks/v35/stack_push.md](https://github.com/FREAK-lang-dev/Freak-lang/blob/main/benchmarks/v35/stack_push.md)).
---
JSON documents parse, walk and serialize much faster and use far less memory.
Results, errors and limits are unchanged.
