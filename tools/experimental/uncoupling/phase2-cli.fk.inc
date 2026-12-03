extern task freak_ib2_emit_text_object(input: word, output: word, target_spec: word, optimization: int) -> int

pilot mut cli_elf2 = false
pilot mut cli_elf2_opt = ""
pilot mut cli_elf2_before_build = ""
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
    give back command
}

task cli_elf2_capture(command: int, want: word) -> word {
    pilot text = cli_tool_capture(command, false).trim()
    if cli_tool_capture_problem != "" {
        say "Phase 2 ELF: qualified worker refused " + want + ": " + cli_tool_capture_problem
        give back ""
    }
    give back text
}

task cli_elf2_admit(src: word, target: word, profile: word, opt: word, lto: word, policy: word, stats: word, cross: word) -> bool {
    if src == "" or target != "llvm" or (opt != "0" and opt != "2" and opt != "3") or lto != "off" or cross != "" or policy != "default" or stats != "off" or profile == "plus03" {
        say "Phase 2 ELF: explicit standalone LLVM O0/O2/O3, LTO off and default runtime settings required"
        give back false
    }
    if cli_requested_output != "" or cli_requested_link_libs != "" or cli_requested_lib_dirs != "" or cli_requested_graph_snapshot != "" or cli_requested_manifest != "" or cli_requested_locked or cli_requested_offline or cli_requested_frozen {
        say "Phase 2 ELF: custom output, libraries and package graphs are not yet qualified"
        give back false
    }
    if (cli_ib_mode != "off" and not cli_ib_enabled()) or not cli_ib_linked() or cli_ib_llvm_version() != "22.1.8" {
        say "Phase 2 ELF: qualified LLVM 22.1.8 required"
        give back false
    }
    cli_elf2_opt = opt
    give back cli_elf2_capture(cli_elf2_worker("admit", src), "inputs") == "ok"
}

task cli_elf2_link(src: word, transpiled: word) -> word {
    if ffi_link_libs != "" or cli_link_tls {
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
