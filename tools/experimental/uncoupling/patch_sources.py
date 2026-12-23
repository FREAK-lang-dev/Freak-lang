"""Install isolated compiler hooks on a disposable source copy; never edit a checkout."""
import sys
from pathlib import Path
src=Path(sys.argv[1])/'src/cli'
here=Path(__file__).resolve().parent
def replace(file,old,new):
 p=src/file;s=p.read_text()
 assert s.count(old)==1,(file,old,s.count(old))
 p.write_text(s.replace(old,new))
replace('main.fk','    -- Subcommands that require a file argument\n','''    if subcmd == "__uncoupling-package-proof" {
        if args_cnt != 4 or not cli_elf2_package_probe(process::arg(2), process::arg(3)) {
            say "Phase 2 ELF: immutable local package proof was refused"
            process::exit(1)
        }
        give back
    }

    if process::env("FREAK_EXPERIMENTAL_ELF") != "" {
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
build_source = (src / "build.fk").read_text()
if "task cli_clang_preflight() -> word {" in build_source:
    if "pilot hash_driver = cli_clang_preflight()" in build_source:
        # Keep the driver empty on the embedded route so code generation
        # cannot start a speculative Clang library hash either.
        replace("build.fk", '    pilot hash_driver = cli_clang_preflight()\n    if hash_driver == "" {\n',
                '    pilot hash_driver = ""\n'
                '    if not cli_elf2 { hash_driver = cli_clang_preflight() }\n'
                '    if not cli_elf2 and hash_driver == "" {\n')
    else:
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
        if expected_record != "" and cli_run_proof_matches(cache_file, expected_record) { cache_hit = true }
''','''        if cli_elf2 {
            cache_hit = cli_elf2_receipt(src_file, binary, fingerprint, "receipt-check")
        } else {
            pilot expected_record = cli_run_cache_record(fingerprint, binary)
            if expected_record != "" and cli_run_proof_matches(cache_file, expected_record) { cache_hit = true }
        }
''')
replace('run.fk','''        pilot confirmed_record = cli_run_cache_record(confirmed, binary)
        if confirmed_record == "" {
''','''        pilot confirmed_record = ""
        if cli_elf2 { confirmed_record = cli_elf2_artifact_record(src_file, binary, confirmed) }
        else { confirmed_record = cli_run_cache_record(confirmed, binary) }
        if confirmed_record == "" {
''')
replace('run.fk','''        cli_run_proof_write(cache_file, confirmed_record)
''','''        if cli_elf2 {
            if not cli_elf2_receipt(src_file, binary, confirmed, "receipt-write") { give back 1 }
        } else { cli_run_proof_write(cache_file, confirmed_record) }
''')
replace('run.fk','''    pilot launch_record = cli_run_cache_record(launch_fingerprint, binary)
    if launch_fingerprint == "" or launch_record == "" or launch_fingerprint != fingerprint or not fs::exists(cache_file) or not cli_run_proof_matches(cache_file, launch_record) {
''','''    pilot launch_ok = false
    if cli_elf2 {
        launch_ok = launch_fingerprint != "" and launch_fingerprint == fingerprint and cli_elf2_receipt(src_file, binary, launch_fingerprint, "receipt-check")
    } else {
        pilot launch_record = cli_run_cache_record(launch_fingerprint, binary)
        launch_ok = launch_fingerprint != "" and launch_record != "" and launch_fingerprint == fingerprint and fs::exists(cache_file) and cli_run_proof_matches(cache_file, launch_record)
    }
    if not launch_ok {
''')

replace("package_sources.fk", 'pilot package_snapshot_override = ""\n',
'''pilot package_snapshot_override = ""
-- Empty for every ordinary Hangar operation, including registry/Git.
pilot mut package_uncoupling_local_root = ""
''')
replace("package_sources.fk", '        pilot edge_kind = array_get(hangar_graph_edge_kinds, edge)\n',
'''        pilot edge_kind = array_get(hangar_graph_edge_kinds, edge)
        if package_uncoupling_local_root != "" and edge_kind != "path" {
            hangar_graph_fail("Phase 2 ELF requires local-path-only package dependencies")
            give back false
        }
''')
replace("package_sources.fk", '                target = package_admit_local(path, "hangar.toml", request)\n',
'''                if package_uncoupling_local_root != "" and not path.starts_with(package_uncoupling_local_root + "/") {
                    hangar_graph_fail("Phase 2 ELF local package dependencies must remain under the project root")
                    give back false
                }
                target = package_admit_local(path, "hangar.toml", request)
''')
replace("build.fk", '    adjust_token_lines(source_line_offset)\n    if not cli_project_bind_tokens() {\n',
'''    adjust_token_lines(source_line_offset)
    if not cli_elf2_package_tokens_allowed() or not cli_project_bind_tokens() {
''')
replace("build.fk", '    cli_view_step_end(sources_lap, "Sources & packages")\n    cli_std_say_build_line()\n',
'''    if cli_elf2_graph_snapshot != "" {
        cli_elf2_compiled_package = cli_elf2_package_facts(src_file, source, cli_elf2_graph_snapshot)
        if not cli_run_valid_sha256(cli_elf2_compiled_package) {
            say "Phase 2 ELF: exact compiler inputs did not match a frozen local package"
            cli_project_binding_release()
            cli_view_step_fail(sources_lap, "Sources & packages")
            cli_build_report_failure(owns_clock)
            give back ""
        }
    }
    cli_view_step_end(sources_lap, "Sources & packages")
    cli_std_say_build_line()
''')
