"""Install isolated compiler hooks on a disposable source copy; never edit a checkout."""
import sys
from pathlib import Path
src=Path(sys.argv[1])/'src/cli'
here=Path(__file__).resolve().parent
def replace(file,old,new):
 p=src/file;s=p.read_text()
 assert s.count(old)==1,(file,old,s.count(old))
 p.write_text(s.replace(old,new))
replace('main.fk','    -- Subcommands that require a file argument\n','''    if process::env("FREAK_EXPERIMENTAL_ELF") != "" {
        if process::env("FREAK_EXPERIMENTAL_ELF") != "phase2" or (subcmd != "build" and subcmd != "run") {
            say "Phase 2 ELF: only the explicit phase2 build and run routes are supported"
            process::exit(1)
        }
        cli_elf2 = true
    }

    -- Subcommands that require a file argument
''')
replace('main.fk','''        if src_file == "" {
            src_file = cli_project_entry(cli_requested_manifest)
''','''        if cli_elf2 {
            if not cli_elf2_admit(src_file, target, profile, opt, lto, runtime_policy, runtime_stats, cross) { process::exit(1) }
            cli_requested_output = cli_strip_fk(src_file) + ".phase2"
        }
        if src_file == "" {
            src_file = cli_project_entry(cli_requested_manifest)
''')
replace('irbuilder.fk','pilot mut cli_ib_mode = "auto"\n','pilot mut cli_ib_mode = "auto"\n'+(here/'phase2-cli.fk.inc').read_text())
replace('irbuilder.fk','''    pilot clang_executable = cli_find_clang_executable()
''','''    if cli_elf2 {
        pilot object = cli_user_object_path(src_file) + ".ib.o"
        if not cli_delete_derived_artifact(object) { give back }
        cli_ib_target_spec = CLI_ELF2_SPEC
        cli_ib_opt = word_to_int(opt)
        cli_ib_request_path = object
        cli_ib_request = true
        give back
    }
    pilot clang_executable = cli_find_clang_executable()
''')
replace('build.fk','''    pilot source_ticket = fs::read_source_ticket(src_file)
''','''    if cli_elf2 {
        cli_elf2_before_build = cli_elf2_digest(src_file)
        if cli_elf2_before_build == "" { give back "" }
    }
    pilot source_ticket = fs::read_source_ticket(src_file)
''')
replace('build.fk','''    pilot binary: word = cli_build_binary(transpiled, src_file, target, opt, lto, cross)
''','''    pilot binary: word = ""
    if cli_elf2 {
        binary = cli_elf2_link(src_file, transpiled)
    } else {
        binary = cli_build_binary(transpiled, src_file, target, opt, lto, cross)
    }
''')
# Current main requires the legacy Clang preflight at both entry points.
# Only the separately selected/admitted ELF route uses qualified embedded
# toolchain and pack evidence instead. Preserve ordinary build/run/doctor.
if "task cli_clang_preflight() -> word {" in (src/"build.fk").read_text():
    replace("build.fk", '    if cli_clang_preflight() == "" {\n',
            '    if not cli_elf2 and cli_clang_preflight() == "" {\n')
    replace("run.fk", '    if cli_clang_preflight() == "" { give back 1 }\n',
            '    if not cli_elf2 and cli_clang_preflight() == "" { give back 1 }\n')
replace('run.fk','''    -- Every decision admits live inputs again, including locked/frozen modes.
''','''    if cli_elf2 {
        cli_run_fingerprint_failure = "phase 2 qualified inputs"
        give back cli_elf2_digest(src_file)
    }
    -- Every decision admits live inputs again, including locked/frozen modes.
''')
replace('run.fk','''    pilot cache_file = binary + ".freak-run-cache"
''','''    pilot cache_file = binary + ".freak-run-cache"
    if cli_elf2 { cache_file = binary + ".freak-phase2-receipt" }
''')
replace('run.fk','''        pilot expected_record = cli_run_cache_record(fingerprint, binary)
        if expected_record != "" and fs::read(cache_file) == expected_record { cache_hit = true }
''','''        if cli_elf2 {
            cache_hit = cli_elf2_receipt(src_file, binary, fingerprint, "receipt-check")
        } else {
            pilot expected_record = cli_run_cache_record(fingerprint, binary)
            if expected_record != "" and fs::read(cache_file) == expected_record { cache_hit = true }
        }
''')
replace('run.fk','''        pilot confirmed_record = cli_run_cache_record(confirmed, binary)
        if confirmed_record == "" {
''','''        pilot confirmed_record = ""
        if cli_elf2 { confirmed_record = cli_elf2_artifact_record(src_file, binary, confirmed) }
        else { confirmed_record = cli_run_cache_record(confirmed, binary) }
        if confirmed_record == "" {
''')
replace('run.fk','''        fs::write(cache_file, confirmed_record)
''','''        if cli_elf2 {
            if not cli_elf2_receipt(src_file, binary, confirmed, "receipt-write") { give back 1 }
        } else { fs::write(cache_file, confirmed_record) }
''')
replace('run.fk','''    pilot launch_record = cli_run_cache_record(launch_fingerprint, binary)
    if launch_fingerprint == "" or launch_record == "" or launch_fingerprint != fingerprint or not fs::exists(cache_file) or fs::read(cache_file) != launch_record {
''','''    pilot launch_ok = false
    if cli_elf2 {
        launch_ok = launch_fingerprint != "" and launch_fingerprint == fingerprint and cli_elf2_receipt(src_file, binary, launch_fingerprint, "receipt-check")
    } else {
        pilot launch_record = cli_run_cache_record(launch_fingerprint, binary)
        launch_ok = launch_fingerprint != "" and launch_record != "" and launch_fingerprint == fingerprint and fs::exists(cache_file) and fs::read(cache_file) == launch_record
    }
    if not launch_ok {
''')
