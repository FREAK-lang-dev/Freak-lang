#!/usr/bin/env python3
"""Strict-borrow builtin handle contracts on an exact native CLI, C and LLVM."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import v3_byte_buffer_foundation as byte_foundation
import v3_word_foundation as foundation


BUILDER = '''task main() {
    repeat 8 times {
        pilot builder = word_builder::new()
        pilot text = "x"
        word_builder::reserve(builder, 32)
        if word_builder::capacity(builder) < 32 { process::exit(2) }
        word_builder::append(builder, text)
        word_builder::append(builder, text)
        word_builder::append_char(builder, 121)
        word_builder::append_int(builder, 7)
        if word_builder::length(builder) != 4 { process::exit(3) }
        word_builder::clear(builder)
        word_builder::append(builder, text)
        pilot finished = word_builder::finish(builder)
        if finished != "x" or text != "x" { process::exit(4) }
        pilot spare: int = word_builder::with_capacity(1)
        word_builder::append(spare, text)
        word_builder::discard(spare)
    }
    say "builder-ok"
}
'''

SOCKET = '''task main() {
    repeat 4 times {
        pilot listener = tcp::socket_listen("127.0.0.1", 0, 1)
        if tcp::socket_status(listener) != 0 { process::exit(2) }
        tcp::socket_set_timeout(listener, 1000, 1000)
        pilot client: int = tcp::socket_connect("127.0.0.1", tcp::socket_local_port(listener))
        if tcp::socket_status(client) != 0 { process::exit(3) }
        tcp::socket_set_timeout(client, 1000, 1000)
        pilot peer = tcp::socket_accept(listener)
        if tcp::socket_status(peer) != 0 { process::exit(4) }
        tcp::socket_set_timeout(peer, 1000, 1000)
        pilot payload: ByteBuffer = ByteBuffer::new()
        pilot text = "ping"
        payload.reserve(32)
        payload.write_word(text)
        if text != "ping" { process::exit(5) }
        if tcp::socket_send(client, payload, 0, 0) != 0 { process::exit(6) }
        if tcp::socket_send_all(client, payload, 0, payload.length()) != 4 { process::exit(7) }
        if payload.status() != 0 { process::exit(8) }
        payload.release()
        tcp::socket_close(client)
        pilot received = ByteBuffer::with_capacity(4)
        repeat until received.length() >= 4 {
            if tcp::socket_receive(peer, received, 4 - received.length()) <= 0 { process::exit(9) }
        }
        if received.to_word() != "ping" { process::exit(10) }
        received.release()
        if tcp::socket_status(peer) != 0 { process::exit(11) }
        tcp::socket_close(peer)
        tcp::socket_close(listener)
    }
    say "socket-ok"
}
'''

NESTED = '''task main() {
    pilot outer = word_builder::new()
    pilot inner = word_builder::new()
    word_builder::append(inner, "i")
    word_builder::append(outer, word_builder::finish(inner))
    word_builder::reserve(outer, word_builder::capacity(outer) + word_builder::length(outer))
    pilot text = "x"
    word_builder::append(outer, word_concat(text, text))
    if text != "x" { process::exit(2) }
    if word_builder::finish(outer) != "ixx" { process::exit(3) }
    pilot buffer = ByteBuffer::new()
    buffer.write_word("a")
    buffer.write_word(buffer.to_word())
    pilot other: int = word_builder::new()
    word_builder::append(other, "b")
    buffer.write_word(word_builder::finish(other))
    if buffer.to_word() != "aab" { process::exit(4) }
    buffer.release()
    say "nested-ok"
}
'''

NEGATIVE = {
    "builder_finish_twice": 'pilot b = word_builder::new()\nword_builder::finish(b)\nword_builder::finish(b)',
    "builder_after_discard": 'pilot b = word_builder::new()\nword_builder::discard(b)\nword_builder::length(b)',
    "builder_typed_finish": 'pilot b: int = word_builder::new()\nword_builder::finish(b)\nword_builder::discard(b)',
    "socket_after_close": 'pilot s = tcp::socket_listen("127.0.0.1", 0, 1)\ntcp::socket_close(s)\ntcp::socket_status(s)',
    "socket_typed_double_close": 'pilot s: int = tcp::socket_listen("127.0.0.1", 0, 1)\ntcp::socket_close(s)\ntcp::socket_close(s)',
    "buffer_after_release": 'pilot b = ByteBuffer::new()\nb.release()\nb.length()',
    "released_send_payload": 'pilot s: int = 0\npilot b = ByteBuffer::new()\nb.release()\ntcp::socket_send_all(s, b, 0, 0)',
    "array_double_release": 'pilot a: int = array_new()\narray_release(a)\narray_release(a)',
    "array_after_join": 'pilot a: int = array_new()\narray_push(a, "x")\npilot joined = word_join(a)\narray_release(a)',
    "unknown_user_call_moves": 'pilot b = word_builder::new()\nconsume_handle(b)\nword_builder::length(b)',
    "nested_finish_consumes": 'pilot outer = word_builder::new()\npilot inner = word_builder::new()\nword_builder::append(outer, word_builder::finish(inner))\nword_builder::discard(inner)',
    "nested_finish_same": 'pilot b = word_builder::new()\nword_builder::append(b, word_builder::finish(b))',
    "nested_finish_same_typed": 'pilot b: int = word_builder::new()\nword_builder::append(b, word_builder::finish(b))',
    "nested_join_same": 'pilot a = array_new()\narray_push(a, word_join(a))',
    "nested_release_receiver": 'pilot b = ByteBuffer::new()\nb.write_word(drain_buffer(b))',
    "typed_legacy_close": 'pilot socket: int = 0\ntcp::close(socket)\ntcp::close(socket)',
    "typed_window_destroy": 'pilot window: int = 0\nui::destroy_window(window)\nui::get_width(window)',
}


HANDLE_MOVE_NEGATIVE = {
    "capacity_user_call_moves": 'pilot b = word_builder::with_capacity(4)\nconsume_handle(b)\nword_builder::length(b)',
    "builder_alias_moves_source": 'pilot b = word_builder::new()\npilot alias = b\nword_builder::length(b)',
    "builder_alias_user_call_moves": 'pilot b = word_builder::new()\npilot alias = b\nconsume_handle(alias)\nword_builder::length(alias)',
    "builder_alias_chain_user_call_moves": 'pilot b = word_builder::new()\npilot alias = b\npilot last = alias\nconsume_handle(last)\nword_builder::length(last)',
    "array_user_call_moves": 'pilot a = array_new()\nconsume_handle(a)\narray_len(a)',
    "array_alias_user_call_moves": 'pilot a = array_new()\npilot alias = a\nconsume_handle(alias)\narray_len(alias)',
    "socket_connect_user_call_moves": 'pilot s = tcp::socket_connect("127.0.0.1", 1)\nconsume_handle(s)\ntcp::socket_status(s)',
    "socket_listen_user_call_moves": 'pilot s = tcp::socket_listen("127.0.0.1", 0, 1)\nconsume_handle(s)\ntcp::socket_status(s)',
    "socket_accept_user_call_moves": 'pilot s = tcp::socket_accept(0)\nconsume_handle(s)\ntcp::socket_status(s)',
    "socket_alias_user_call_moves": 'pilot s = tcp::socket_listen("127.0.0.1", 0, 1)\npilot alias = s\nconsume_handle(alias)\ntcp::socket_status(alias)',
    "legacy_socket_user_call_moves": 'pilot s = tcp::connect("127.0.0.1", 1)\nconsume_handle(s)\ntcp::close(s)',
    "legacy_socket_alias_user_call_moves": 'pilot s = tcp_connect("127.0.0.1", 1)\npilot alias = s\nconsume_handle(alias)\ntcp_close(alias)',
    "window_user_call_moves": 'pilot w = ui::create_window("x", 1, 1, 0)\nconsume_handle(w)\nui::get_width(w)',
}

COPY_AND_BORROW_PROGRAM = '''task consume_handle(handle: int) -> void {}
task scalar() -> int { give back 4 }
task main() {
    pilot primitive = 4
    pilot primitive_alias = primitive
    consume_handle(primitive_alias)
    say primitive
    say primitive_alias
    pilot returned = scalar()
    consume_handle(returned)
    say returned
    pilot calculated = primitive + returned
    consume_handle(calculated)
    say calculated
    pilot builder = word_builder::new()
    pilot owner = builder
    word_builder::length(owner)
    word_builder::capacity(owner)
    pilot length = word_builder::length(owner)
    consume_handle(length)
    say length
    word_builder::discard(owner)
    pilot array = array_new()
    pilot count = array_len(array)
    consume_handle(count)
    say count
    array_release(array)
    pilot explicit: int = word_builder::new()
    consume_handle(explicit)
    word_builder::length(explicit)
    word_builder::discard(explicit)
}
'''


def invoke(command: list[str], repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=repo, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", nargs="?", type=Path,
                        help="exact-source CLI; omit for checked-in-seed/stage1/stage2/full-CLI bootstrap")
    parser.add_argument("--runtime-root", type=Path)
    parser.add_argument("--clang", default=os.environ.get("FREAK_CLANG") or shutil.which("clang"))
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    runtime = (args.runtime_root or repo / "freakc/runtime").resolve()
    assert args.clang, "Clang is required"
    with tempfile.TemporaryDirectory(prefix="freak-strict-handles-") as directory:
        root = Path(directory)
        if args.cli is None:
            print("Bootstrapping checked-in seed -> stage1 -> stage2 -> full CLI", flush=True)
            cli = str(foundation.build_fresh_cli(clang=args.clang, repo=repo,
                                                root=root, runtime_root=runtime))
            print("PASS checked-in-seed bootstrap", flush=True)
        else:
            cli = str(args.cli.resolve(strict=True))
        for name, program, expected in (("builder", BUILDER, "builder-ok"), ("socket", SOCKET, "socket-ok"),
                                        ("nested", NESTED, "nested-ok")):
            source = root / f"{name}.fk"
            source.write_text(program, encoding="utf-8")
            checked = invoke([cli, "check", str(source), "--strict-borrow"], repo)
            assert checked.returncode == 0, (name, checked.stdout, checked.stderr)
            for backend in ("c", "llvm"):
                emitted = invoke([cli, "transpile", str(source), f"--{backend}", "--strict-borrow"], repo)
                assert emitted.returncode == 0, (name, backend, emitted.stdout, emitted.stderr)
                generated = Path(str(source) + (".c" if backend == "c" else ".ll"))
                binary = root / f"{name}_{backend}{'.exe' if sys.platform == 'win32' else ''}"
                byte_foundation.compile_generated(args.clang, repo, runtime, generated, binary, backend)
                executed = invoke([str(binary)], root)
                assert executed.returncode == 0, (name, backend, executed.stdout, executed.stderr)
                assert executed.stdout.strip() == expected, (name, backend, executed.stdout)
                assert "ownership audit found" not in executed.stderr, executed.stderr
                counters = foundation.parse_runtime_stats(executed.stderr)["counters"]
                if name == "builder":
                    assert counters["word_builder_creations"] == 16, counters
                    assert counters["word_builder_finishes"] == counters["word_builder_discards"] == 8, counters
                elif name == "socket":
                    assert counters["byte_buffer_creations"] == counters["byte_buffer_releases"] == 8, counters
                else:
                    assert counters["word_builder_creations"] == counters["word_builder_finishes"] == 3, counters
                    assert counters["byte_buffer_creations"] == counters["byte_buffer_releases"] == 1, counters
                print(f"PASS strict {name} {backend}", flush=True)
        for name, body in (*NEGATIVE.items(), *HANDLE_MOVE_NEGATIVE.items()):
            source = root / f"{name}.fk"
            source.write_text("task consume_handle(handle: int) -> void {}\n"
                              "task drain_buffer(value: ByteBuffer) -> word { value.release() give back \"x\" }\n"
                              "task main() {\n" + body + "\n}\n", encoding="utf-8")
            for backend in ("c", "llvm"):
                checked = invoke([cli, "transpile", str(source), f"--{backend}", "--strict-borrow"], repo)
                assert checked.returncode != 0 and "Shirogane. You gave this away" in checked.stdout + checked.stderr, (name, backend, checked.stdout, checked.stderr)
                assert not Path(str(source) + (".c" if backend == "c" else ".ll")).exists(), (name, backend)
                if name in ("builder_after_discard", "buffer_after_release", "nested_finish_same",
                            "nested_finish_same_typed", "nested_join_same", "nested_release_receiver"):
                    assert (checked.stdout + checked.stderr).count("Shirogane. You gave this away") == 1, (name, backend, checked.stdout, checked.stderr)
        source = root / "copy_and_borrow_provenance.fk"
        source.write_text(COPY_AND_BORROW_PROGRAM, encoding="utf-8")
        for backend in ("c", "llvm"):
            checked = invoke([cli, "transpile", str(source), f"--{backend}", "--strict-borrow"], repo)
            assert checked.returncode == 0, (backend, checked.stdout, checked.stderr)
            assert Path(str(source) + (".c" if backend == "c" else ".ll")).is_file(), backend
        for name, should_pass in (("borrow_word_move", False), ("borrow_move_basic", False),
                                  ("borrow_immut_reassign", False), ("borrow_mut_reassign", True),
                                  ("borrow_copy_primitive", True)):
            checked = invoke([cli, "check", str(repo / "tests" / (name + ".fk")), "--strict-borrow"], repo)
            assert (checked.returncode == 0) == should_pass, (name, checked.stdout, checked.stderr)
            if not should_pass:
                # Reassigning a `fixed pilot` is reported by the type checker, not borrowck.
                marker = "fixed pilot cannot be modified" if name == "borrow_immut_reassign" else "borrowck"
                assert marker in checked.stdout + checked.stderr, (name, checked.stdout, checked.stderr)
    print("PASS strict handle borrowing, consuming calls, and existing ownership corpus")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
