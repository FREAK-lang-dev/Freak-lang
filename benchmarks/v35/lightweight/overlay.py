"""Generate one disposable CLI translation unit. Never edit compiler sources."""
from pathlib import Path
import sys


def replace_one(source, needle, replacement):
    if source.count(needle) != 1:
        raise ValueError(f"unexpected CLI source layout around {needle!r}")
    return source.replace(needle, replacement)


def overlay(source):
    # #479 can start a hash during emission. No runtime cache is consulted
    # when the link is delegated to the signed pack consumer.
    early = 'if hash_driver != "" { cli_runtime_cache_start_hash(hash_driver) }'
    if early in source:
        source = replace_one(source, early, early.replace(' != ""', ' != "" and not lab_pack'))
    hook = '    pilot native_lap = cli_view_step_begin("Native binary", false)'
    source = replace_one(source, hook, '''    if lab_pack {
        if src_file != "bench.fk" or target != "llvm" or cross != "" or lto != "off" or
            cli_size_sections or cli_link_tls or ffi_link_libs != "" or cli_requested_link_libs != "" or
            cli_requested_lib_dirs != "" or cli_requested_output != "" or cli_ib_object == "" {
            say "Lightweight benchmark requires a standalone native IRBuilder fixture"
            give back ""
        }
        say "LW object ready"
        sw_finish(true)
        give back cli_ib_object
    }
''' + hook)
    trigger = "            pilot binary: word = cli_build_profile("
    return 'pilot lab_pack = false\n' + replace_one(
        source, trigger, '            lab_pack = process::env("LW_BENCH_PACK") == "1"\n' + trigger)


if __name__ == "__main__":
    files = Path("packaging/cli-sources.manifest").read_text().splitlines()
    Path(sys.argv[1]).write_text(overlay("".join(Path(f).read_text() for f in files)))
