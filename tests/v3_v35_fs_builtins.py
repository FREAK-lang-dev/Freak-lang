#!/usr/bin/env python3
"""Check native compiler signatures and actual calls for filesystem result tickets.

Runtime behavior, OS errors and publication atomicity have separate execution
gates. This gate verifies the public compiler boundary and owner consumption.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import tempfile

from v3_checked_parsing import build_stage2
from v3_v35_language import require_ok, run


PROGRAM = '''task main() {
    pilot text: int = fs::read_ticket("path")
    pilot binary: int = fs::read_bytes_ticket("path")
    pilot source: int = fs::read_source_ticket("path")
    pilot bytes: ByteBuffer = ByteBuffer::new()
    pilot held = fs::open_dir_ticket("parent")
    pilot limited = fs::read_bytes_limit_ticket("path", 1024)
    pilot relative = fs::read_relative_ticket(held, "path")
    pilot relative_source = fs::read_source_relative_ticket(held, "path")
    pilot relative_bytes = fs::read_relative_bytes_ticket(held, "path")
    pilot relative_limited = fs::read_relative_bytes_limit_ticket(held, "path", 1024)
    pilot relative_write = fs::write_relative_bytes_checked(held, "path", bytes)
    pilot cleanup = fs::remove_temp_dir_checked(held)
    pilot retained_publish = fs::publish_temp_dir_checked(held, held, "stage")
    pilot completed: bool = fs::result_completed(held)
    pilot locked = fs::lock_dir_ticket(held, "simple")
    pilot held_private = fs::private_dir_checked(held)
    pilot fresh_locked = fs::lock_dir_new_ticket(held, "fresh")
    pilot fresh_aborted = fs::abort_new_lock_checked(fresh_locked)
    pilot anchored_temporary = fs::temp_dir_ticket(held, "prefix")
    pilot relative_remove = fs::remove_relative_file_checked(held, "path")
    pilot relative_mkdir = fs::mkdir_relative_checked(held, "child")
    pilot child_dir = fs::open_relative_dir_ticket(held, "child")
    pilot held_entries = fs::list_dir_ticket(held)
    pilot missing: bool = fs::result_missing(held)
    pilot held_path = fs::directory_path_ticket(held)
    pilot held_identity = fs::directory_identity_ticket(held)
    pilot held_rename = fs::rename_relative_new_checked(held, "old", held, "new")
    pilot from_workspace = fs::rename_relative_new_from_workspace_checked(held, "old", held, "new")
    pilot into_workspace = fs::rename_relative_new_into_workspace_checked(held, "old", held, "new")
    pilot held_mode = fs::set_mode_relative_checked(held, "owned", 420)
    pilot write: int = fs::write_checked("path", "text")
    pilot write_bytes: int = fs::write_bytes_checked("path", bytes)
    pilot append: int = fs::append_checked("path", "text")
    pilot rename: int = fs::rename_checked("old", "new")
    pilot publish: int = fs::rename_new_checked("old", "new")
    pilot mkdir: int = fs::mkdir_checked("path")
    pilot remove: int = fs::remove_checked("path")
    pilot rmdir: int = fs::rmdir_checked("path")
    pilot exclusive: int = fs::exclusive_create("path", "text")
    pilot temporary: int = fs::temp_dir("parent", "prefix")
    pilot canonical: int = fs::canonical_path("path")
    pilot stat: int = fs::stat_checked("path")
    pilot directory: int = fs::list_dir_checked("path")
    say fs::result_ok(text)
    pilot payload: word = fs::result_word(text)
    pilot error: word = fs::result_error(text)
    pilot raw: ByteBuffer = fs::result_bytes(binary)
    say fs::result_kind(stat)
    say fs::result_size(stat)
    say fs::result_mode(stat)
    say fs::result_count(directory)
    pilot entry: word = fs::result_entry(directory, 0)
    pilot watch: int = fs::watch_ticket("folder", true)
    pilot changes: int = fs::watch_poll(watch)
    pilot change_kind: int = fs::watch_kind(watch, 0)
    fs::result_release(watch)
    pilot digest: word = fs::sha256_bytes(bytes)
    raw.release()
    bytes.release()
    fs::result_release(text)
}
'''

OPERATIONS = (
    "set_mode_relative_checked",
    "rename_relative_new_checked",
    "rename_relative_new_from_workspace_checked",
    "rename_relative_new_into_workspace_checked",
    "directory_identity_ticket",
    "open_dir_ticket",
    "read_bytes_limit_ticket",
    "read_relative_ticket",
    "read_source_relative_ticket",
    "read_relative_bytes_ticket",
    "read_relative_bytes_limit_ticket",
    "write_relative_bytes_checked",
    "remove_temp_dir_checked",
    "publish_temp_dir_checked",
    "result_completed",
    "lock_dir_ticket",
    "private_dir_checked",
    "lock_dir_new_ticket",
    "abort_new_lock_checked",
    "temp_dir_ticket",
    "remove_relative_file_checked",
    "mkdir_relative_checked",
    "open_relative_dir_ticket",
    "list_dir_ticket",
    "result_missing",
    "directory_path_ticket",
    "read_ticket", "read_bytes_ticket", "read_source_ticket",
    "write_checked", "write_bytes_checked", "append_checked",
    "rename_checked", "rename_new_checked", "mkdir_checked", "remove_checked",
    "rmdir_checked", "exclusive_create", "temp_dir", "canonical_path",
    "stat_checked", "list_dir_checked", "result_ok", "result_word",
    "result_error", "result_bytes", "result_kind", "result_size", "result_mode",
    "result_count", "result_entry", "result_release", "sha256_bytes",
    "watch_ticket", "watch_poll", "watch_kind",
)

NEGATIVE = {
    "abort_lock_type": (
        'fs::abort_new_lock_checked("lock")', "argument 1 expects int, got word", False,
    ),
    "abort_lock_arity": (
        'fs::abort_new_lock_checked()', "expects 1 argument(s), got 0", False,
    ),
    "abort_lock_extra_argument": (
        'fs::abort_new_lock_checked(1, 2)', "expects 1 argument(s), got 2", False,
    ),
    "anchored_temp_parent_type": (
        'fs::temp_dir_ticket("parent", "prefix")', "argument 1 expects int, got word", False,
    ),
    "anchored_temp_prefix_type": (
        'fs::temp_dir_ticket(1, 2)', "argument 2 expects word, got int", False,
    ),
    "anchored_temp_arity": (
        'fs::temp_dir_ticket(1)', "expects 2 argument(s), got 1", False,
    ),
    "new_lock_parent_type": (
        'fs::lock_dir_new_ticket("parent", "fresh")',
        "argument 1 expects int, got word", False,
    ),
    "new_lock_name_type": (
        'fs::lock_dir_new_ticket(1, 2)',
        "argument 2 expects word, got int", False,
    ),
    "new_lock_arity": (
        'fs::lock_dir_new_ticket(1)', "expects 2 argument(s), got 1", False,
    ),
    "held_mode_path_type": (
        'fs::set_mode_relative_checked(1, 2, 420)',
        "argument 2 expects word, got int", False,
    ),
    "held_mode_arity": (
        'fs::set_mode_relative_checked(1, "owned")',
        "expects 3 argument(s), got 2", False,
    ),
    "held_rename_parent_type": (
        'fs::rename_relative_new_checked(1, "old", "parent", "new")',
        "argument 3 expects int, got word", False,
    ),
    "held_rename_arity": (
        'fs::rename_relative_new_checked(1, "old", 2)',
        "expects 4 argument(s), got 3", False,
    ),
    "from_workspace_rename_parent_type": (
        'fs::rename_relative_new_from_workspace_checked(1, "old", "parent", "new")',
        "argument 3 expects int, got word", False,
    ),
    "into_workspace_rename_arity": (
        'fs::rename_relative_new_into_workspace_checked(1, "old", 2)',
        "expects 4 argument(s), got 3", False,
    ),
    "directory_identity_type": (
        'fs::directory_identity_ticket("dir")',
        "argument 1 expects int, got word", False,
    ),
    "anchored_path_type": (
        'fs::read_relative_ticket(1, 2)', "argument 2 expects word, got int", False,
    ),
    "anchored_limit_type": (
        'fs::read_relative_bytes_limit_ticket(1, "path", "limit")',
        "argument 3 expects int, got word", False,
    ),
    "anchored_buffer_type": (
        'fs::write_relative_bytes_checked(1, "path", "bytes")',
        "argument 3 expects ByteBuffer, got word", False,
    ),
    "publication_parent_type": (
        'fs::publish_temp_dir_checked(1, "parent", "stage")',
        "argument 2 expects int, got word", False,
    ),
    "directory_arity": (
        'fs::open_relative_dir_ticket(1)', "expects 2 argument(s), got 1", False,
    ),
    "held_listing_type": (
        'fs::list_dir_ticket("dir")', "argument 1 expects int, got word", False,
    ),
    "missing_is_bool": (
        'pilot status: int = fs::result_missing(1)',
        "cannot initialize int binding 'status' with bool", False,
    ),
    "completed_is_bool": (
        'pilot status: int = fs::result_completed(1)',
        "cannot initialize int binding 'status' with bool", False,
    ),
    "released_held_directory": (
        'pilot held = fs::open_dir_ticket("path")\n'
        'fs::result_release(held)\nfs::directory_path_ticket(held)',
        "You gave this away", True,
    ),
    "inferred_payload_release": (
        'pilot bytes = fs::result_bytes(1)\nbytes.release()\nbytes.length()',
        "You gave this away", True,
    ),
    "write_payload_type": (
        'fs::write_checked("path", 1)', "argument 2 expects word, got int", False,
    ),
    "write_bytes_type": (
        'fs::write_bytes_checked("path", "bytes")',
        "argument 2 expects ByteBuffer, got word", False,
    ),
    "entry_index_type": (
        'fs::result_entry(1, "index")', "argument 2 expects int, got word", False,
    ),
    "digest_input_type": (
        'fs::sha256_bytes(1)', "argument 1 expects ByteBuffer, got int", False,
    ),
    "watch_path_type": (
        'fs::watch_ticket(1, true)', "argument 1 expects word, got int", False,
    ),
    "watch_recursive_type": (
        'fs::watch_ticket("folder", 1)', "argument 2 expects bool, got int", False,
    ),
    "watch_poll_type": (
        'fs::watch_poll("folder")', "argument 1 expects int, got word", False,
    ),
    "watch_kind_arity": (
        'fs::watch_kind(1)', "expects 2 argument(s), got 1", False,
    ),
    "released_watch": (
        'pilot watch: int = fs::watch_ticket("folder", false)\n'
        'fs::result_release(watch)\nfs::watch_poll(watch)',
        "You gave this away", True,
    ),
    "temporary_arity": (
        'fs::temp_dir("parent")', "expects 2 argument(s), got 1", False,
    ),
    "unsupported_prefix": (
        'fs::result_magic(1)', "unknown callable 'fs::result_magic'", False,
    ),
    "released_ticket": (
        'pilot ticket: int = fs::read_ticket("path")\n'
        'fs::result_release(ticket)\nfs::result_ok(ticket)',
        "You gave this away", True,
    ),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, help="fresh exact-source native stage2 compiler")
    parser.add_argument("--clang", default=os.environ.get("FREAK_CLANG") or shutil.which("clang"))
    args = parser.parse_args()
    assert args.clang, "Clang is required for native source reconstruction"
    repo = Path(__file__).resolve().parents[1]
    inventory = []
    with tempfile.TemporaryDirectory(prefix="freak-v35-fs-compiler-") as directory:
        root = Path(directory)
        compiler = (
            args.compiler.resolve(strict=True) if args.compiler
            else build_stage2(clang=args.clang, repo=repo, root=root)
        )
        for backend in ("c", "llvm"):
            source = root / f"filesystem_api_{backend}.fk"
            source.write_text(PROGRAM, encoding="utf-8")
            require_ok(run([str(compiler), str(source), f"--{backend}", "--strict-borrow"], root), backend)
            suffix = ".c" if backend == "c" else ".ll"
            emitted = Path(str(source) + suffix).read_text(encoding="utf-8")
            prefix = "freak_fs_" if backend == "c" else "@freak_llvm_fs_"
            for operation in OPERATIONS:
                symbol = prefix + operation
                assert symbol + "(" in emitted, (backend, operation, emitted)
                if backend == "llvm":
                    assert any("call " in line and symbol + "(" in line for line in emitted.splitlines()), (
                        backend, operation, emitted,
                    )
            assert "__freak_user_fs_" not in emitted, emitted
            inventory.append((backend, "positive"))
            print(f"PASS {backend} filesystem API emission", flush=True)
            for name, (body, diagnostic, strict) in NEGATIVE.items():
                source = root / f"{name}_{backend}.fk"
                source.write_text("task main() {\n" + body + "\n}\n", encoding="utf-8")
                artifact = Path(str(source) + suffix)
                artifact.write_text("stale filesystem output", encoding="utf-8")
                command = [str(compiler), str(source), f"--{backend}"]
                if strict:
                    command.append("--strict-borrow")
                result = run(command, root)
                output = result.stdout + result.stderr
                assert result.returncode != 0, (backend, name, output)
                assert diagnostic in output, (backend, name, diagnostic, output)
                assert not artifact.exists(), (backend, name, "stale artifact survived")
                inventory.append((backend, name))
                print(f"PASS {backend} {name}", flush=True)
    expected = {(backend, name) for backend in ("c", "llvm") for name in ("positive", *NEGATIVE)}
    assert set(inventory) == expected and len(inventory) == len(expected)
    print(f"V3.5 filesystem compiler contracts: PASS ({len(inventory)} cases)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
