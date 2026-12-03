category: perf
---
Hangar now checks for duplicate manifest facts without repeatedly searching
earlier records in a lock. Projects with large dependency locks spend less
time validating them, including on verified V3.5 run-cache hits.
