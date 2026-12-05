# Operation Uncoupling: experimental Linux x86-64 lane

The ELF link planner accepts explicit, privately staged native objects,
ordinary archives and same-directory shared objects. It keeps caller order
and has a fixed Linux x86-64 GNU/PIE runtime role contract. It does not
discover libraries or qualify a host, and it is not an untrusted-ELF
sandbox. Nothing in this directory is installed or enabled by default.

Run the standalone checks on Linux x86-64:
```sh
python3 -B tools/experimental/uncoupling/test_elf_planner.py -v
```
