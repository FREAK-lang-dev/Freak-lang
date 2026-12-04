extern task freak_ib2_emit_text_object(input: word, output: word, target_spec: word, optimization: int) -> int

pilot mut cli_elf2 = false
pilot mut cli_elf2_opt = ""
pilot mut cli_elf2_before_build = ""
pilot mut cli_elf2_graph_snapshot = ""
pilot mut cli_elf2_compiled_package = ""
pilot CLI_ELF2_SPEC = "x86_64-unknown-linux-gnu;x86-64;;pic"

task cli_elf2_worker(action: word, src: word) -> int {
    pilot command = process::command_new(cli_executable_home() + "/phase2/freak-phase2-worker")
    process::command_arg(command, action)
    process::command_arg(command, src)
    process::command_arg(command, cli_elf2_opt)
    pilot mode = "native"
    if cli_ib_mode == "off" { mode = "text" }
    process::command_arg(command, mode)
    pilot checked = "default-borrow"
    if strict_borrow { checked = "strict-borrow" }
    process::command_arg(command, checked)
    if cli_elf2_graph_snapshot != "" { process::command_arg(command, "--frozen-local=" + cli_elf2_graph_snapshot) }
    give back command
}

task cli_elf2_capture(command: int, want: word) -> word {
    if cli_elf2_graph_snapshot != "" {
        pilot state = cli_view_run_command(command, "Phase 2 immutable package proof", 120000, 65536, 65536)
        pilot status = process::command_exit_code(command)
        if state != 2 or status != 0 {
            say "Phase 2 ELF: qualified worker refused " + want + ": " + process::command_stderr(command).trim()
            process::command_release(command)
            give back ""
        }
        pilot answer = process::command_stdout(command).trim()
        process::command_release(command)
        give back answer
    }
    pilot text = cli_tool_capture(command, false).trim()
    if cli_tool_capture_problem != "" {
        say "Phase 2 ELF: qualified worker refused " + want + ": " + cli_tool_capture_problem
        give back ""
    }
    give back text
}

-- This lane has one explicit portable shape: project root + declared entry
-- basename + existing in-project hash-named Hangar graph, with bundled std.
task cli_elf2_valid_snapshot(snapshot: word) -> bool {
    pilot prefix = ".freak/graphs/"
    if not snapshot.starts_with(prefix) or not snapshot.ends_with(".lock") or snapshot.length() != prefix.length() + 69 { give back false }
    give back cli_run_valid_sha256(snapshot.substring(prefix.length(), 64))
}

task cli_elf2_package_file_sha(root: int, relative: word) -> word {
    pilot read = fs::read_relative_bytes_limit_ticket(root, relative, 67108864)
    if not fs::result_ok(read) { fs::result_release(read) give back "" }
    pilot bytes: ByteBuffer = fs::result_bytes(read)
    fs::result_release(read)
    pilot digest = fs::sha256_bytes(bytes)
    bytes.release()
    give back digest
}

task cli_elf2_package_facts(src: word, source: word, snapshot: word) -> word {
    if not package_graph_ready or hangar_graph_count < 1 or source == "" or cli_link_tls or
        cli_std_active_dir != cli_executable_home() + "/std" { give back "" }
    if package_graph_manifest_path != cli_current_dir() + "/hangar.toml" or
        package_graph_snapshot_path != cli_current_dir() + "/" + snapshot or
        hangar_graph_fact(0, "project.entry") != src { give back "" }
    pilot canonical_graph = package_lock_render()
    if canonical_graph == "" { give back "" }
    pilot graph_sha = cli_run_word_sha256(canonical_graph)
    if not cli_run_valid_sha256(graph_sha) or snapshot != ".freak/graphs/" + graph_sha + ".lock" { give back "" }
    -- Freeze the exact bytes of both files. The ordinary live lock is not
    -- implicitly revalidated by an explicit snapshot load, and the snapshot
    -- parser can accept different formatting of the same lock facts.
    pilot root = word_to_int(array_get(package_source_original_tickets, 0))
    if cli_elf2_package_file_sha(root, "hangar.lock") != graph_sha or
        cli_elf2_package_file_sha(root, snapshot) != graph_sha { give back "" }
    pilot bound_sha = cli_run_word_sha256(source)
    if not cli_run_valid_sha256(bound_sha) { give back "" }
    give back cli_run_word_sha256("phase2-frozen-local-v1:" + graph_sha + ":" + bound_sha)
}

task cli_elf2_package_probe(src: word, snapshot: word) -> bool {
    if process::env("FREAK_EXPERIMENTAL_ELF") != "phase2" or process::env("FREAK_STD") != "bundled" or
        not cli_elf2_valid_snapshot(snapshot) or not src.ends_with(".fk") or src.contains("/") or src.contains("\\") { give back false }
    package_uncoupling_local_root = cli_current_dir()
    if package_uncoupling_local_root == "" { give back false }
    package_configure_source_options("./hangar.toml", snapshot, true, true, true)
    pilot source = cli_prepare_source(src, "llvm")
    pilot digest = cli_elf2_package_facts(src, source, snapshot)
    cli_project_binding_release()
    package_sources_release()
    if not cli_run_valid_sha256(digest) { give back false }
    say digest
    give back true
}

task cli_elf2_package_tokens_allowed() -> bool {
    if cli_elf2_graph_snapshot == "" { give back true }
    pilot i = 0
    repeat until i >= tokens_count {
        pilot kind = pb_kind(i)
        pilot value = pb_value(i)
        if (kind == TOK_KW or kind == TOK_IDENT) and (value == "extern" or value == "ffi" or value == "tls" or value.starts_with("ffi::") or value.starts_with("tls::")) {
            if pb_path_unit(array_get(tok_origin_files, i)) >= 0 {
                say "Phase 2 ELF: native FFI and TLS are outside frozen package admission"
                give back false
            }
        }
        i += 1
    }
    give back true
}

task cli_elf2_admit(src: word, target: word, profile: word, opt: word, lto: word, policy: word, stats: word, cross: word) -> bool {
    if src == "" or target != "llvm" or (opt != "0" and opt != "2" and opt != "3") or lto != "off" or cross != "" or policy != "default" or stats != "off" or profile == "plus03" {
        say "Phase 2 ELF: explicit standalone LLVM O0/O2/O3, LTO off and default runtime settings required"
        give back false
    }
    if cli_requested_output != "" or cli_requested_link_libs != "" or cli_requested_lib_dirs != "" or cli_requested_manifest != "" {
        say "Phase 2 ELF: custom output, libraries and alternate project roots are not yet qualified"
        give back false
    }
    if cli_requested_graph_snapshot != "" or cli_requested_locked or cli_requested_offline or cli_requested_frozen {
        if not cli_requested_frozen or not cli_elf2_valid_snapshot(cli_requested_graph_snapshot) {
            say "Phase 2 ELF: local packages need --frozen and a .freak/graphs/<sha256>.lock snapshot"
            give back false
        }
        cli_elf2_graph_snapshot = cli_requested_graph_snapshot
        package_uncoupling_local_root = cli_current_dir()
        if package_uncoupling_local_root == "" { give back false }
    }
    if (cli_ib_mode != "off" and not cli_ib_enabled()) or not cli_ib_linked() or cli_ib_llvm_version() != "22.1.8" {
        say "Phase 2 ELF: qualified LLVM 22.1.8 required"
        give back false
    }
    cli_elf2_opt = opt
    give back cli_elf2_capture(cli_elf2_worker("admit", src), "inputs") == "ok"
}

task cli_elf2_link(src: word, transpiled: word) -> word {
    if ffi_link_libs != "" or cli_link_tls or (cli_elf2_graph_snapshot != "" and ffi_uses_load) {
        say "Phase 2 ELF: TLS or linked native libraries are not yet qualified for CLI integration"
        give back ""
    }
    pilot object = cli_ib_object
    if cli_ib_mode == "off" {
        object = cli_user_object_path(src) + ".p2text.o"
        if not cli_delete_derived_artifact(object) { give back "" }
        if freak_ib2_emit_text_object(transpiled, object, CLI_ELF2_SPEC, word_to_int(cli_elf2_opt)) != 1 {
            say "Phase 2 ELF: text object emission failed: " + freak_ib2_error()
            give back ""
        }
    }
    if object == "" {
        say "Phase 2 ELF: no supported native object; no Clang fallback"
        give back ""
    }
    pilot command = cli_elf2_worker("link", src)
    process::command_arg(command, object)
    process::command_arg(command, cli_binary_path(src))
    process::command_arg(command, cli_elf2_before_build)
    if cli_elf2_graph_snapshot != "" { process::command_arg(command, cli_elf2_compiled_package) }
    if not cli_build_command(command, "Phase 2 authenticated-pack link") { give back "" }
    give back cli_binary_path(src)
}

task cli_elf2_digest(src: word) -> word {
    pilot digest = cli_elf2_capture(cli_elf2_worker("fingerprint", src), "fingerprint")
    if not cli_run_valid_sha256(digest) { give back "" }
    give back "phase2-elf-v1:" + digest
}

task cli_elf2_artifact_record(src: word, binary: word, fingerprint: word) -> word {
    pilot command = cli_elf2_worker("artifact", src)
    process::command_arg(command, binary)
    process::command_arg(command, fingerprint)
    pilot digest = cli_elf2_capture(command, "artifact")
    if not cli_run_valid_sha256(digest) { give back "" }
    give back fingerprint + "|artifact=" + digest
}

task cli_elf2_receipt(src: word, binary: word, fingerprint: word, action: word) -> bool {
    pilot command = cli_elf2_worker(action, src)
    process::command_arg(command, binary)
    process::command_arg(command, fingerprint)
    give back cli_elf2_capture(command, "receipt") == "ok"
}
