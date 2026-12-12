#!/usr/bin/env python3
"""Prepare actual-task FREAK controls for pass-local runtime hash resolution.

Default mode runs Python preparation/source-boundary controls only. The lead
compiles and runs --emit-harness output separately; this script never launches
a compiler, hash utility, native program, or platform loader.
"""
from __future__ import annotations

import argparse
import re
import unittest
from pathlib import Path

from v3_v35_runtime_cache import task_source

ROOT = Path(__file__).resolve().parents[1]
CACHE_TASKS = (
    "cli_runtime_cache_field", "cli_runtime_cache_find", "cli_runtime_cache_digest",
    "cli_runtime_cache_environment", "cli_runtime_cache_dyld_plain",
    "cli_runtime_cache_absolute_hash_tool",
    "cli_runtime_cache_memo_get", "cli_runtime_cache_stamp_settled",
    "cli_runtime_cache_stamp_settled_at",
    "cli_runtime_cache_memo_put", "cli_runtime_cache_hash_file",
    "cli_runtime_cache_hash_file_fresh", "cli_runtime_cache_support_pin",
    "cli_runtime_cache_hash_batch_pins", "cli_runtime_cache_parse_batch",
    "cli_runtime_cache_batch_paths", "cli_runtime_cache_batch_command",
    "cli_runtime_cache_batch_key", "cli_runtime_cache_hash_in_time", "cli_runtime_cache_cancel_hash",
    "cli_runtime_cache_start_hash", "cli_runtime_cache_linux_batch",
    "cli_runtime_cache_linux_paths", "cli_runtime_cache_linux_support",
    "cli_runtime_cache_macos_support",
    "cli_driver_identity_fields", "cli_runtime_cache_tool_identity", "cli_runtime_cache_trace_cc1",
    "cli_runtime_cache_prepare",
)
BOUNDARIES = {
    "process::command_spawn(": "control_command_spawn(",
    "process::command_poll(": "control_command_poll(",
    "process::platform_name(": "control_platform_name(",
    "process::command_new(": "control_command_new(",
    "process::command_arg(": "control_command_arg(",
    "process::command_exit_code(": "control_command_exit_code(",
    "process::command_stdout_bytes(": "control_command_stdout_bytes(",
    "process::command_release(": "control_command_release(",
    "cli_view_run_command(": "control_view_run_command(",
    "process::env(": "control_env(",
    "fs::result_word(": "control_stage_path(",
}


def controlled_task(source: str, name: str) -> str:
    body = task_source(source, name)
    for original, stub in BOUNDARIES.items():
        body = body.replace(original, stub)
    return body


def harness() -> str:
    cache = (ROOT / "src/cli/runtime_cache.fk").read_text()
    run = (ROOT / "src/cli/run.fk").read_text()
    lexer = (ROOT / "src/compiler/v3/lexer.fk").read_text()
    build = (ROOT / "src/cli/build.fk").read_text()
    chunks = [CONTROL_STUBS]
    for name in ("is_numeric", "is_hex_digit"):
        chunks.append(task_source(lexer, name))
    for name in ("cli_run_valid_sha256", "cli_run_sha256_from_output"):
        chunks.append(task_source(run, name))
    chunks.append(task_source(build, "cli_trace_executable_token"))
    chunks.extend(controlled_task(cache, name) for name in CACHE_TASKS)
    chunks.append(CONTROL_MAIN)
    return "\n".join(chunks)


CONTROL_STUBS = r'''
pilot CLI_RUNTIME_CACHE_SCHEMA = "freak-runtime-object-v1"
pilot CLI_RUNTIME_CACHE_META_LIMIT = 1048576
pilot CLI_RUNTIME_CACHE_HASH_BATCH_LIMIT = 65536
pilot CLI_RUNTIME_CACHE_HASH_TIMEOUT_MS = 10000
pilot CLI_RUNTIME_CACHE_HASH_STDERR_LIMIT = 65536
pilot mut cli_pending_hash_command = 0
pilot mut cli_pending_hash_key = ""
pilot mut cli_pending_hash_start_ns = 0
pilot mut control_stamp = ""
pilot mut control_polls = 0
pilot mut control_releases = 0
pilot FREAK_V3_ABI = "control-abi"
pilot FREAK_V3_RUNTIME_API = "control-api"
pilot CLI_VERSION = "control-cli"
pilot FREAKC_VERSION = "control-compiler"
pilot cli_runtime_cache_profile = "o2"
pilot cli_runtime_cache_policy = "default"
pilot cli_runtime_cache_stats = "off"
pilot cli_size_sections = false
pilot mut cli_no_clang_debug = false
pilot mut cli_runtime_cache_tool_complete = false
pilot mut cli_tool_capture_problem = ""
pilot mut control_windows = false
pilot mut control_macos = false
pilot mut control_sha_mode = 0
pilot mut control_generation = 0
pilot mut control_hash_failure = 0
pilot mut control_driver_changed = false
pilot mut control_library_changed = false
pilot mut control_lookup_count = 0
pilot mut control_batch_calls = 0
pilot mut control_batch_mode = 0
pilot mut control_ldd_calls = 0
pilot mut control_windows_hash_count = 0
pilot mut control_hash_paths = 0
pilot mut control_hash_tools = 0
pilot mut control_program = ""
pilot mut control_arguments = 0
pilot mut cli_runtime_cache_memo_paths: List<word> = []
pilot mut cli_runtime_cache_memo_stamps: List<word> = []
pilot mut cli_runtime_cache_memo_digests: List<word> = []
fixed pilot CLI_RUNTIME_CACHE_SETTLE_MS = 2000
pilot mut cli_run_tools_tracking = false
pilot mut cli_run_tools_incomplete = false

task require(value: bool, label: word) -> void {
    if not value { say "FAILED: " + label process::exit(1) }
}
task cli_is_windows() -> bool { give back control_windows }
-- The control paths are not real files: no stamp, so the in-process digest
-- memo never stands in for bytes and every pass hashes afresh.
task cli_runtime_cache_stamp(path: word) -> word { give back control_stamp }
task control_platform_name() -> word { give back "linux" }
task control_command_spawn(command: int, timeout: int, stdout_limit: int, stderr_limit: int) -> int {
    require(timeout == 10000 and stdout_limit == 65536 and stderr_limit == 65536, "early batch bounds")
    give back 1
}
task control_command_poll(command: int) -> int { control_polls += 1 give back 2 }
task cli_run_tools_note(path: word) -> void {}
-- Nothing is read in process; the controlled hash utilities do the work.
task cli_run_file_sha256_in_process(path: word) -> word { give back "" }
task sw_begin(name: word) -> int { give back 0 }
task sw_end(index: int) -> int { give back 0 }
task cli_is_macos() -> bool { give back control_macos }
task control_env(name: word) -> word { give back "" }
task cli_run_resolve_program(name: word) -> word {
    if name == "clang" { give back "/clang" }
    if name == "sha256sum" {
        control_lookup_count += 1
        if control_sha_mode == 1 or control_sha_mode == 2 { give back "" }
        if control_sha_mode == 3 { give back "./unresolvable-sha256sum" }
        if control_sha_mode == 4 { give back "./busybox-bin/sha256sum" }
        if control_generation == 0 { give back "./first path/'sha256sum" }
        give back "./second path/sha256sum"
    }
    if name == "shasum" {
        control_lookup_count += 1
        if control_sha_mode == 2 { give back "" }
        give back "./fallback path/shasum"
    }
    if name == "ldd" { give back "/ldd" }
    if name == "otool" { give back "/otool" }
    give back ""
}
task cli_runtime_cache_canonical(path: word) -> word {
    if path == "" or path == "/cwd/./unresolvable-sha256sum" { give back "" }
    if path == "/cwd/./busybox-bin/sha256sum" { give back "/bin/busybox" }
    if path.starts_with("./") { give back "/" + path.substring(2, path.length() - 2) }
    give back path
}
task cli_current_dir() -> word { give back "/cwd" }
pilot cli_parallel_probes = false
pilot control_version_calls = 0
task cli_driver_parallel_fields(executable: word, resolved: word) -> word {
    require(false, "serial controls must not spawn parallel children")
    give back ""
}
task cli_run_tool_version(path: word, allow_nonzero: bool) -> word { control_version_calls += 1 give back "clang version 19" }
task control_digest(path: word) -> word {
    if path == "/clang" {
        if control_driver_changed { give back "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd" }
        give back "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }
    if path == "/libs/one" {
        if control_library_changed { give back "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee" }
        give back "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    }
    if path == "/libs/two" { give back "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc" }
    give back ""
}
task cli_run_windows_file_sha256(path: word) -> word {
    control_windows_hash_count += 1
    give back control_digest(path)
}
task control_command_new(program: word) -> int {
    control_program = program
    if control_arguments != 0 { array_release(control_arguments) }
    control_arguments = array_new()
    give back 1
}
task control_command_arg(command: int, argument: word) -> void { array_push(control_arguments, argument) }

task control_view_run_command(command: int, label: word, timeout_ms: int, stdout_limit: int, stderr_limit: int) -> int {
    require(control_program.contains("sha256sum"), "batch uses resolved SHA provider")
    require(label == "toolchain probe" and timeout_ms == 10000 and stdout_limit == 65536, "bounded batch probe")
    require(array_len(control_arguments) == 5, "one batch for two support images")
    require(array_get(control_arguments, 0) == "--binary" and array_get(control_arguments, 1) == "--zero" and array_get(control_arguments, 2) == "--", "binary record argv")
    control_batch_calls += 1
    give back 2
}
task control_command_exit_code(command: int) -> int {
    if control_program.contains("busybox-bin") { give back 1 }
    give back 0
}
task control_write_record(output: ByteBuffer, path: word, digest: word) -> void {
    output.write_word(digest + " *" + path)
    output.write_byte(0)
}
task control_command_stdout_bytes(command: int) -> ByteBuffer {
    pilot output: ByteBuffer = ByteBuffer::new()
    pilot offset = 3
    repeat until offset >= array_len(control_arguments) {
        pilot file = array_get(control_arguments, offset)
        array_push(control_hash_paths, file)
        array_push(control_hash_tools, control_program)
        pilot record_path = file
        if control_batch_mode == 1 and offset == 4 { record_path = "/libs/unexpected" }
        control_write_record(output, record_path, control_digest(file))
        offset += 1
    }
    output.seek(0)
    give back output
}
task control_command_release(command: int) -> void { control_releases += 1 }
task control_batch_parser(first_path: word, second_path: word) -> void {
    pilot paths = array_new()
    array_push(paths, first_path)
    array_push(paths, second_path)
    pilot stamps = array_new()
    array_push(stamps, "")
    array_push(stamps, "")
    pilot first_digest = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    pilot second_digest = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    pilot expected = cli_runtime_cache_field(first_path) + cli_runtime_cache_field(first_digest.to_lower()) + cli_runtime_cache_field(second_path) + cli_runtime_cache_field(second_digest)

    pilot valid: ByteBuffer = ByteBuffer::new()
    control_write_record(valid, first_path, first_digest)
    control_write_record(valid, second_path, second_digest)
    valid.seek(0)
    require(cli_runtime_cache_hash_batch_pins(valid, paths, stamps) == expected, "proof matches serial binary framing, including UTF-8 filenames")
    valid.release()

    pilot short_batch: ByteBuffer = ByteBuffer::new()
    control_write_record(short_batch, first_path, first_digest)
    short_batch.write_word(second_digest + " *" + second_path)
    short_batch.seek(0)
    require(cli_runtime_cache_hash_batch_pins(short_batch, paths, stamps) == "", "partial record refused")
    short_batch.release()

    pilot reordered: ByteBuffer = ByteBuffer::new()
    control_write_record(reordered, second_path, second_digest)
    control_write_record(reordered, first_path, first_digest)
    reordered.seek(0)
    require(cli_runtime_cache_hash_batch_pins(reordered, paths, stamps) == "", "reordered records refused")
    reordered.release()

    pilot extra: ByteBuffer = ByteBuffer::new()
    control_write_record(extra, first_path, first_digest)
    control_write_record(extra, second_path, second_digest)
    extra.write_byte(0)
    extra.seek(0)
    array_set(stamps, 0, "1:1:1")
    require(cli_runtime_cache_hash_batch_pins(extra, paths, stamps) == "", "extra records refused")
    require(cli_runtime_cache_memo_get(first_path, "1:1:1") == "", "invalid suffix published a digest")
    extra.release()
    array_release(stamps)
    array_release(paths)
}
task cli_tool_capture(command: int, include_stderr: bool) -> word {
    cli_tool_capture_problem = ""
    if control_program.contains("sha256sum") or control_program.contains("shasum") {
        pilot expected_count = 2
        if control_program.contains("/shasum") {
            expected_count = 4
            require(array_get(control_arguments, 0) == "-a" and array_get(control_arguments, 1) == "256", "shasum format arguments")
        }
        require(array_len(control_arguments) == expected_count, "one file per hash command")
        require(array_get(control_arguments, expected_count - 2) == "--", "hash argv separator")
        pilot path = array_get(control_arguments, expected_count - 1)
        array_push(control_hash_paths, path)
        array_push(control_hash_tools, control_program)
        if control_hash_failure == 1 { cli_tool_capture_problem = "nonzero hash utility" give back "" }
        if control_hash_failure == 2 { give back "malformed digest" }
        give back control_digest(path) + "  " + path + "\n"
    }
    if control_program == "/ldd" {
        control_ldd_calls += 1
        give back "linux-vdso.so.1 (0x100)\nlibone.so => /libs/one (0x200)\n/libs/two (0x300)\n"
    }
    if control_program == "/otool" {
        pilot path = array_get(control_arguments, 1)
        if path == "/clang" {
            give back "/clang:\n/libs/one (compatibility version 1.0.0, current version 1.0.0)\n/libs/two (compatibility version 1.0.0, current version 1.0.0)\n"
        }
        give back path + ":\n"
    }
    require(control_hash_failure == 0, "failed pin must skip remaining driver probes")
    if array_get(control_arguments, 0) == "-print-resource-dir" { give back "/sdk/clang/19\n" }
    if array_get(control_arguments, 0) == "-dumpmachine" { give back "x86_64-control-linux\n" }
    if array_get(control_arguments, 0) == "-###" { give back "clang version 19\n \"/clang\" \"-cc1\"\n" }
    require(false, "unexpected external command")
    give back ""
}
task cli_first_line(text: word) -> word {
    pilot position = 0
    repeat until position >= text.length() {
        if text.char_at(position) == "\n" { give back text.substring(0, position) }
        position += 1
    }
    give back text
}
task cli_runtime_cache_raw_pin(path: word, retain: bool) -> word { give back "fixed-source-pin:" + path }
task cli_runtime_cache_preprocess(executable: word, source: word, stage: int, stem: word, runtime_dir: word, opt: word, lto: word, cross: word, ui: bool) -> bool { give back true }
-- No run proof watches these controls (cli_run_tools_tracking is false).
task cli_runtime_cache_search_probe(executable: word, source: word, stage: int, stem: word, runtime_dir: word, opt: word, lto: word, cross: word, ui: bool) -> bool { give back false }
task cli_runtime_cache_snapshot_hash(stage: int, stem: word) -> word { give back "fixed-snapshot" }
task cli_runtime_cache_dependencies(text: word, retain: bool) -> word { give back "fixed-dependency-pins" }
task cli_runtime_cache_read_text(stage: int, name: word) -> word { give back "fixed-depfile" }
task control_stage_path(stage: int) -> word { give back "/stage" }
task cli_host_path_join(parent: word, leaf: word) -> word { give back parent + "/" + leaf }
task cli_runtime_cache_compile_args(command: int, input: word, output: word, runtime_dir: word, opt: word, lto: word, cross: word, ui: bool, snapshot: bool) -> void {}
task reset_pass() -> void {
    control_lookup_count = 0
    control_windows_hash_count = 0
    control_batch_calls = 0
    control_ldd_calls = 0
    if control_hash_paths != 0 { array_release(control_hash_paths) }
    if control_hash_tools != 0 { array_release(control_hash_tools) }
    control_hash_paths = array_new()
    control_hash_tools = array_new()
}
task require_hashes(tool: word) -> void {
    require(array_len(control_hash_paths) == 3, "driver and both support images freshly hashed")
    require(array_get(control_hash_paths, 0) == "/clang", "fresh driver bytes")
    require(array_get(control_hash_paths, 1) == "/libs/one", "fresh first support bytes")
    require(array_get(control_hash_paths, 2) == "/libs/two", "fresh second support bytes")
    pilot position = 0
    repeat until position >= array_len(control_hash_tools) {
        require(array_get(control_hash_tools, position) == tool, "pass-local absolute utility for every image")
        position += 1
    }
}
task object_key(identity: word) -> word {
    give back cli_runtime_cache_prepare("clang", identity, "freak_runtime.c", 1, "common", "/runtime", "2", "off", "", false)
}
'''

CONTROL_MAIN = r'''
task main() -> int {
    control_batch_parser("/fixture/back\\slash name", "/fixture/ș with tab	")
    reset_pass()
    pilot first_identity = cli_runtime_cache_tool_identity("clang")
    require(first_identity != "" and cli_runtime_cache_tool_complete, "initial Linux identity")
    require(control_lookup_count == 1 and control_batch_calls == 1 and control_ldd_calls == 1, "one SHA batch per fresh Linux closure")
    require_hashes("/cwd/./first path/'sha256sum")
    pilot first_key = object_key(first_identity)
    require(cli_run_valid_sha256(first_key), "actual initial object key")
    cli_no_clang_debug = true
    pilot compact_key = object_key(first_identity)
    require(cli_run_valid_sha256(compact_key) and compact_key != first_key, "separate Clang debug policy")
    cli_no_clang_debug = false
    require(object_key(first_identity) == first_key, "restore default cache key")

    reset_pass()
    control_generation = 1
    pilot second_identity = cli_runtime_cache_tool_identity("clang")
    require(second_identity != "" and cli_runtime_cache_tool_complete, "next pass remains admitted")
    require(control_lookup_count == 1, "next pass selects utility again")
    require_hashes("/cwd/./second path/sha256sum")
    require(second_identity == first_identity and object_key(second_identity) == first_key, "utility plumbing leaves content identity/key unchanged")

    reset_pass()
    control_driver_changed = true
    pilot driver_identity = cli_runtime_cache_tool_identity("clang")
    require(driver_identity != "" and cli_runtime_cache_tool_complete, "changed driver remains admitted")
    require_hashes("/cwd/./second path/sha256sum")
    pilot driver_key = object_key(driver_identity)
    require(cli_run_valid_sha256(driver_key), "actual changed-driver object key")
    require(driver_identity != first_identity and driver_key != first_key, "same-path driver bytes cannot hit the old key")
    control_driver_changed = false

    reset_pass()
    control_library_changed = true
    pilot library_identity = cli_runtime_cache_tool_identity("clang")
    require(library_identity != "" and cli_runtime_cache_tool_complete, "changed support remains admitted")
    require_hashes("/cwd/./second path/sha256sum")
    pilot library_key = object_key(library_identity)
    require(cli_run_valid_sha256(library_key), "actual changed-support object key")
    require(library_identity != first_identity and library_key != first_key, "same-path support bytes cannot hit the old key")
    control_library_changed = false

    reset_pass()
    control_sha_mode = 1
    pilot fallback_identity = cli_runtime_cache_tool_identity("clang")
    require(fallback_identity != "" and cli_runtime_cache_tool_complete, "fallback utility remains admitted")
    require(control_lookup_count == 2 and control_batch_calls == 0, "shasum stays on the original serial proof")
    require_hashes("/cwd/./fallback path/shasum")
    require(fallback_identity == first_identity and object_key(fallback_identity) == first_key, "SHA-format fallback preserves identity and key")

    reset_pass()
    control_sha_mode = 4
    pilot multicall_identity = cli_runtime_cache_tool_identity("clang")
    require(control_lookup_count == 1 and cli_runtime_cache_tool_complete and control_ldd_calls == 2, "unsupported multicall flags restart discovery")
    require_hashes("/cwd/./busybox-bin/sha256sum")
    require(multicall_identity == first_identity and object_key(multicall_identity) == first_key, "multicall basename preserves identity and key")

    reset_pass()
    control_sha_mode = 0
    control_batch_mode = 1
    pilot rejected = cli_runtime_cache_tool_identity("clang")
    require(rejected == first_identity and cli_runtime_cache_tool_complete, "invalid batch uses complete unchanged serial identity")
    require(control_ldd_calls == 2 and control_batch_calls == 1 and array_len(control_hash_paths) == 5, "invalid batch discarded; all support rows rediscovered and rehashed")
    control_batch_mode = 0

    reset_pass()
    control_sha_mode = 2
    require(cli_runtime_cache_tool_identity("clang") == "" and not cli_runtime_cache_tool_complete, "missing utilities refuse cache admission")
    require(control_lookup_count == 2 and array_len(control_hash_paths) == 0, "no image hashing with a missing utility")

    reset_pass()
    control_sha_mode = 3
    require(cli_runtime_cache_tool_identity("clang") == "" and not cli_runtime_cache_tool_complete, "unresolvable selected utility refuses admission")
    require(control_lookup_count == 1 and array_len(control_hash_paths) == 0, "failed selected utility does not silently choose a fallback")
    control_sha_mode = 0

    reset_pass()
    control_version_calls = 0
    control_hash_failure = 1
    require(cli_runtime_cache_tool_identity("clang") == "" and not cli_runtime_cache_tool_complete, "failed hash utility refuses admission")
    require(control_lookup_count == 1 and array_len(control_hash_paths) == 1, "failed hash does not skip to support images")

    reset_pass()
    require(control_version_calls == 1, "failed pin keeps the serial version query")
    cli_parallel_probes = true
    control_hash_failure = 2
    require(cli_runtime_cache_tool_identity("clang") == "" and not cli_runtime_cache_tool_complete, "malformed digest refuses admission")
    require(control_lookup_count == 1 and array_len(control_hash_paths) == 1, "malformed hash does not skip to support images")
    require(control_version_calls == 1, "failed pin skips the parallel query group")
    cli_parallel_probes = false
    control_hash_failure = 0

    reset_pass()
    control_macos = true
    pilot macos_identity = cli_runtime_cache_tool_identity("clang")
    require(macos_identity != "" and cli_runtime_cache_tool_complete, "resolved macOS closure")
    require(control_lookup_count == 1, "one SHA selection across macOS closure")
    require_hashes("/cwd/./second path/sha256sum")
    control_macos = false

    reset_pass()
    control_windows = true
    pilot windows_identity = cli_runtime_cache_tool_identity("clang")
    require(windows_identity != "" and not cli_runtime_cache_tool_complete, "Windows remains unproved closure")
    require(control_lookup_count == 0 and control_windows_hash_count == 1, "Windows retains native SHA utility path")
    require(array_len(control_hash_paths) == 0, "no POSIX utility hashing on Windows")

    control_windows = false
    control_generation = 0
    control_sha_mode = 0
    reset_pass()
    cli_runtime_cache_start_hash("clang")
    require(cli_pending_hash_command == 0, "no early reuse without stable stamps")
    control_stamp = "1:1:1"
    pilot logical = array_new()
    array_push(logical, "/libs/one")
    array_push(logical, "/libs/two")
    pilot canonical = array_new()
    pilot utility = "/cwd/./first path/'sha256sum"
    cli_runtime_cache_start_hash("clang")
    require(cli_pending_hash_command != 0, "early batch started")
    pilot early = cli_runtime_cache_linux_batch(logical, canonical, utility)
    require(early != "" and control_polls == 1 and cli_pending_hash_command == 0, "matching batch consumed once")
    array_release(canonical)
    canonical = array_new()
    cli_runtime_cache_start_hash("clang")
    control_stamp = "2:2:2"
    pilot before = control_batch_calls
    pilot current = cli_runtime_cache_linux_batch(logical, canonical, utility)
    require(current == early and control_polls == 1 and control_batch_calls == before + 1, "changed stamp uses live batch")
    require(cli_pending_hash_command == 0, "discard stale child")
    array_release(canonical)
    canonical = array_new()
    control_stamp = "3:3:3"
    cli_runtime_cache_start_hash("clang")
    cli_pending_hash_start_ns -= CLI_RUNTIME_CACHE_HASH_TIMEOUT_MS * 1000000
    before = control_batch_calls
    pilot expired = cli_runtime_cache_linux_batch(logical, canonical, utility)
    require(expired == early and control_polls == 1 and control_batch_calls == before + 1, "expired batch uses live probe")
    cli_runtime_cache_start_hash("clang")
    pilot releases = control_releases
    cli_runtime_cache_cancel_hash()
    cli_runtime_cache_cancel_hash()
    require(control_releases == releases + 1, "cancel owns one command")
    array_release(canonical)
    array_release(logical)
    array_release(control_hash_paths)
    array_release(control_hash_tools)
    if control_arguments != 0 { array_release(control_arguments) }
    say "runtime hash resolution controls passed (17 cases)"
    give back 0
}
'''


class PreparationControls(unittest.TestCase):
    def test_actual_tasks_change_only_named_external_boundaries(self) -> None:
        source = (ROOT / "src/cli/runtime_cache.fk").read_text()
        generated = harness()
        for name in CACHE_TASKS:
            controlled = controlled_task(source, name)
            self.assertIn(controlled, generated)
            for original, stub in BOUNDARIES.items():
                controlled = controlled.replace(stub, original)
            self.assertEqual(controlled, task_source(source, name))

    def test_production_key_and_admission_tasks_are_in_the_control(self) -> None:
        generated = harness()
        self.assertIn('driver_key != first_key', generated)
        self.assertIn('library_key != first_key', generated)
        self.assertIn('driver_identity != "" and cli_runtime_cache_tool_complete', generated)
        self.assertIn('library_identity != "" and cli_runtime_cache_tool_complete', generated)
        self.assertIn('array_len(control_hash_paths) == 3', generated)
        self.assertIn('control_lookup_count == 2', generated)
        self.assertIn('control_windows_hash_count == 1', generated)

    def test_freak_declarations_use_actual_lexer_vocabulary(self) -> None:
        lexer = task_source((ROOT / "src/compiler/v3/lexer.fk").read_text(), "lex_ident_token_type_lower")
        reserved = set(re.findall(r'lower == "([a-z_]+)"', lexer))
        self.assertTrue(reserved)
        code = re.sub(r'"(?:\\.|[^"\\])*"|--[^\n]*', " ", harness())
        names = re.findall(r"\bpilot\s+(?:mut\s+)?([A-Za-z_][A-Za-z_0-9]*)", code)
        names += re.findall(r"\b([A-Za-z_][A-Za-z_0-9]*)\s*:\s*(?:int|bool|word|ByteBuffer)\b", code)
        self.assertFalse(sorted({name for name in names if name.lower() in reserved}))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emit-harness", type=Path, help="write a new FREAK fixture for the lead's separate native verification")
    args = parser.parse_args()
    if args.emit_harness is not None:
        with args.emit_harness.open("x", encoding="utf-8") as stream:
            stream.write(harness())
        return 0
    outcome = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PreparationControls))
    return 0 if outcome.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
