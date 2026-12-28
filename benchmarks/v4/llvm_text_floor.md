# LLVM text compatibility check

The check scrubs LLVM comments, quoted names and strings once. It then
searches for syntax that exceeds the supported LLVM floor. On most modules
none of the 14 patterns matches. Checking for a required literal first saves
full regex searches while keeping the exact regex and diagnostic order.
This still takes linear time for fixed rules. A module full of near misses
can incur the literal searches as well as all of the regex work.

## Measurement

Median milliseconds per call including scrubbing, six alternating pairs
on one Linux x86-64 CPU, Python 3.12.14. Baseline `8fc90262`, candidate
`75e9f110`. Each call had to return the same ordered list. No compiler,
linker, file reads or Python startup are included.

| Input | Bytes | Diagnostics | Wall before | Wall after | CPU before | CPU after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 30,000 simple functions | 1,308,890 | 0 | 246.37 | 28.00 | 246.10 | 28.00 |
| V4 loops 64 | 159,390 | 0 | 27.51 | 3.04 | 27.50 | 2.95 |
| Repeated rejected syntax | 420,000 | 15 | 4.93 | 4.39 | 4.93 | 4.39 |

The dense case puts each match near the beginning. It exercises the exact
matchers and does not bound the cost of near misses.

## Reproduce

Use two trusted checkouts. Set `OLD` to the baseline root and `IR` to a
saved module. For the measured module, run
`python3 -u v4_scale_bench.py --build-timeout 540 --work /tmp/llvm-loops --shapes loops --sizes 64 --check`
at `53e6d2a0` with Clang 19.1.7 and use the resulting
`loops_64_*/module.ll`. Run from the candidate root on an available CPU.

```sh
taskset -c 1 python3 -u - "$OLD" "$IR" <<'PY'
from pathlib import Path
from runpy import run_path
from statistics import median
import sys
import time

tool = "src/compiler/v4/tools/llvm_text_floor.py"
checks = [run_path(str(Path(root) / tool))["text_floor_problems"]
          for root in (sys.argv[1], ".")]
bad = ("memory(none) nofpclass(nan) zext nneg or disjoint writable dead_on_unwind "
       "uitofp nneg trunc nsw trunc nuw getelementptr nuw getelementptr inbounds nusw "
       "range( initializes( splat ( icmp samesign captures( ptr *\n")
for text in (
    "".join(f"define i64 @f{i}(i64 %v) {{\n  ret i64 %v\n}}\n" for i in range(30000)),
    Path(sys.argv[2]).read_text(),
    bad * 2000,
):
    expected = checks[0](text)
    assert checks[1](text) == expected
    samples = [[], []]
    for k in range(6):
        for i in (k % 2, 1 - k % 2):
            start, cpu = time.perf_counter(), time.process_time()
            result = checks[i](text)
            samples[i].append((time.perf_counter() - start, time.process_time() - cpu))
            assert result == expected
    print(len(text.encode()), len(expected),
          [[round(median(col) * 1000, 3) for col in zip(*side)] for side in samples])
PY
```
