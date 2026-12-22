#!/usr/bin/env python3
"""Execution gate for fs::watch_ticket / fs::watch_poll / fs::watch_kind.

Part 1 drives the runtime directly from C: a file's life (created, changed,
renamed, removed), flat vs recursive watches, folders that appear with files
already in them, folders moved inside and out of the tree, the overflow
signal (-1) and failures for missing folders and plain files. Part 2 builds
a FREAK program with a fresh stage2 compiler on both backends and checks the
same calls end to end. Systems without a watcher must return a failed result
with a reason, never crash.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from v3_checked_parsing import build_stage2, compile_generated
from v3_v35_language import require_ok, run

HARNESS = r'''#include "freak_runtime.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#ifdef _WIN32
#include <windows.h>
#include <direct.h>
static void pause_ms(int ms) { Sleep((DWORD)ms); }
static int make_dir(const char *path) { return _mkdir(path); }
#else
#include <unistd.h>
#include <sys/stat.h>
static void pause_ms(int ms) { usleep((useconds_t)ms * 1000); }
static int make_dir(const char *path) { return mkdir(path, 0700); }
#endif

static char seen[256][512];
static int seen_count;
static int failures;

static freak_word w(const char *text) { return freak_word_lit(text); }
static void fail(const char *what) { fprintf(stderr, "FAIL %s\n", what); failures++; }
static void write_file(const char *path, const char *text) {
    FILE *f = fopen(path, "wb"); if (!f) { fail(path); return; }
    fputs(text, f); fclose(f);
}
static const char *kind_name(int64_t kind) {
    switch (kind) { case 1: return "created"; case 2: return "changed"; case 3: return "removed";
        case 4: return "renamed_from"; case 5: return "renamed_to"; default: return "?"; }
}
/* Polls until "kind:path" shows up (Windows reports asynchronously) and keeps
   everything seen, so later checks can also say what must NOT appear. */
static int wait_for(int64_t watch, const char *want, int budget_ms) {
    for (int waited = 0; ; waited += 20) {
        int64_t count = freak_fs_watch_poll(watch);
        if (count < 0) { fail("unexpected overflow"); return 0; }
        for (int64_t i = 0; i < count; i++) {
            freak_word entry = freak_fs_result_entry(watch, i);
            if (seen_count < 256) {
                snprintf(seen[seen_count], sizeof(seen[0]), "%s:%.*s", kind_name(freak_fs_watch_kind(watch, i)),
                         (int)entry.length, (const char *)entry.data);
                seen_count++;
            }
            freak_word_release_owned(&entry);
        }
        for (int i = 0; i < seen_count; i++) if (strcmp(seen[i], want) == 0) return 1;
        if (waited >= budget_ms) break;
        pause_ms(20);
    }
    fprintf(stderr, "FAIL missing %s; saw:", want);
    for (int i = 0; i < seen_count; i++) fprintf(stderr, " %s", seen[i]);
    fprintf(stderr, "\n"); failures++;
    return 0;
}
static int saw_prefix(const char *prefix) {
    for (int i = 0; i < seen_count; i++) if (strncmp(seen[i], prefix, strlen(prefix)) == 0) return 1;
    return 0;
}
static void forget(void) { seen_count = 0; }

int main(int argc, char **argv) {
    if (argc < 3) return 2;
    const char *root = argv[1], *outside = argv[2];
    char path[1024], other[1024];
    freak_word root_word = w(root);
    int64_t flat = freak_fs_watch_ticket(root_word, false);
    if (!freak_fs_result_ok(flat)) {
        freak_word error = freak_fs_result_error(flat);
        printf("unsupported %.*s\n", (int)error.length, (const char *)error.data);
        freak_word_release_owned(&error);
        freak_fs_result_release(flat); 
        return freak_fs_result_live() == 0 ? 0 : 3;
    }
    int64_t deep = freak_fs_watch_ticket(root_word, true);
    if (!freak_fs_result_ok(deep)) fail("recursive watch");
    if (freak_fs_watch_poll(flat) != 0) fail("quiet folder reports changes");

    /* one file's life: created, changed, renamed, removed */
    snprintf(path, sizeof path, "%s/a.txt", root);
    write_file(path, "one");
    wait_for(flat, "created:a.txt", 3000);
    forget();
    write_file(path, "two, longer");
    wait_for(flat, "changed:a.txt", 3000);
    forget();
    snprintf(other, sizeof other, "%s/b.txt", root);
    if (rename(path, other) != 0) fail("rename");
    wait_for(flat, "renamed_from:a.txt", 3000);
    wait_for(flat, "renamed_to:b.txt", 3000);
    forget();
    if (remove(other) != 0) fail("remove");
    wait_for(flat, "removed:b.txt", 3000);
    forget();

    /* a new folder: the flat watch sees the folder, not what goes in it;
       the recursive one follows it right away */
    freak_fs_watch_poll(deep);
    snprintf(path, sizeof path, "%s/sub", root);
    if (make_dir(path) != 0) fail("mkdir sub");
    wait_for(flat, "created:sub", 3000);
    forget();
    wait_for(deep, "created:sub", 3000);
    snprintf(path, sizeof path, "%s/sub/inner.txt", root);
    write_file(path, "inner");
    wait_for(deep, "created:sub/inner.txt", 3000);
    pause_ms(100);
    freak_fs_watch_poll(flat);
    for (int64_t i = 0; i < freak_fs_result_count(flat); i++) {
        /* Windows may report "sub" itself changed; nothing below it */
        freak_word entry = freak_fs_result_entry(flat, i);
        if (entry.length > 4 && memcmp(entry.data, "sub/", 4) == 0) fail("flat watch reported inside a subfolder");
        freak_word_release_owned(&entry);
    }
    forget();

    /* a folder made with something already in it before the watch reached it */
    snprintf(path, sizeof path, "%s/sub/deep", root);
    if (make_dir(path) != 0) fail("mkdir deep");
    snprintf(path, sizeof path, "%s/sub/deep/early.txt", root);
    write_file(path, "early");
    wait_for(deep, "created:sub/deep/early.txt", 3000);
    forget();

    /* a folder moved inside the tree is followed under its new name */
    snprintf(path, sizeof path, "%s/sub", root);
    snprintf(other, sizeof other, "%s/moved", root);
    if (rename(path, other) != 0) fail("rename folder");
    wait_for(deep, "renamed_to:moved", 3000);
    snprintf(path, sizeof path, "%s/moved/deep/late.txt", root);
    write_file(path, "late");
    wait_for(deep, "created:moved/deep/late.txt", 3000);
    if (saw_prefix("created:sub/deep/late")) fail("moved folder reported under its old name");
    forget();

    /* a folder moved out of the tree is no longer reported */
    snprintf(path, sizeof path, "%s/moved", root);
    snprintf(other, sizeof other, "%s/gone", outside);
    if (rename(path, other) != 0) fail("move folder out");
#ifdef _WIN32
    wait_for(deep, "removed:moved", 3000); /* Windows reports a move to another folder as a removal */
#else
    wait_for(deep, "renamed_from:moved", 3000);
#endif
    forget();
    snprintf(path, sizeof path, "%s/gone/deep/after.txt", outside);
    write_file(path, "after");
    pause_ms(300);
    freak_fs_watch_poll(deep);
    for (int64_t i = 0; i < freak_fs_result_count(deep); i++) {
        freak_word entry = freak_fs_result_entry(deep, i);
        if (entry.length) { fprintf(stderr, "FAIL outside change reported: %.*s\n", (int)entry.length, (const char *)entry.data); failures++; }
        freak_word_release_owned(&entry);
    }

    /* more changes than one poll keeps: -1, then the watch carries on */
    freak_fs_watch_poll(flat);
    for (int i = 0; i < 9000; i++) {
        snprintf(path, sizeof path, "%s/f%04d", root, i);
        write_file(path, "x");
    }
    int overflowed = 0;
    for (int tries = 0; tries < 100 && !overflowed; tries++) {
        if (freak_fs_watch_poll(flat) < 0) overflowed = 1; else pause_ms(20);
    }
    if (!overflowed) fail("9000 new files did not overflow");
    if (freak_fs_result_count(flat) != 0) fail("overflow left entries");
    pause_ms(200);
    while (freak_fs_watch_poll(flat) != 0) pause_ms(50); /* drain what is left */
    snprintf(path, sizeof path, "%s/f0000", root);
    write_file(path, "again");
    forget();
    wait_for(flat, "changed:f0000", 3000);
    forget();
    freak_fs_result_release(deep);
    freak_fs_result_release(flat);

    /* bad targets fail as results */
    snprintf(path, sizeof path, "%s/missing", outside);
    freak_word missing = w(path);
    int64_t none = freak_fs_watch_ticket(missing, false);
    if (freak_fs_result_ok(none)) fail("watching a missing folder succeeded");
    freak_fs_result_release(none); 
    snprintf(path, sizeof path, "%s/plain.txt", outside);
    write_file(path, "plain");
    freak_word plain = w(path);
    int64_t file_watch = freak_fs_watch_ticket(plain, false);
    if (freak_fs_result_ok(file_watch)) fail("watching a file succeeded");
    freak_fs_result_release(file_watch); 

#ifndef _WIN32
    /* the watched folder itself removed: -1 so the caller rescans */
    snprintf(path, sizeof path, "%s/doomed", outside);
    if (make_dir(path) != 0) fail("mkdir doomed");
    freak_word doomed_word = w(path);
    int64_t doomed = freak_fs_watch_ticket(doomed_word, true);
    if (!freak_fs_result_ok(doomed)) fail("watch doomed");
    if (rmdir(path) != 0) fail("rmdir doomed");
    int rescan = 0;
    for (int tries = 0; tries < 100 && !rescan; tries++) {
        if (freak_fs_watch_poll(doomed) < 0) rescan = 1; else pause_ms(20);
    }
    if (!rescan) fail("removing the watched folder did not ask for a rescan");
    freak_fs_result_release(doomed); 
#endif

    
    if (freak_fs_result_live() != 0) fail("results left open");
    if (failures) return 1;
    printf("ok\n");
    return 0;
}
'''

PROGRAM = '''task main() {
    pilot root: word = process::arg(1)
    pilot watch: int = fs::watch_ticket(root, true)
    if not fs::result_ok(watch) {
        say "unsupported " + fs::result_error(watch)
        fs::result_release(watch)
        give back
    }
    pilot made: int = fs::write_checked(root + "/hello.txt", "hi")
    fs::result_release(made)
    pilot mut found: bool = false
    pilot mut tries: int = 0
    while not found and tries < 150 {
        pilot count: int = fs::watch_poll(watch)
        pilot mut index: int = 0
        while index < count {
            pilot kind: int = fs::watch_kind(watch, index)
            -- write_checked publishes through a temporary name, so the
            -- file arrives as "renamed here" (5); a plain create is 1
            if (kind == 1 or kind == 5) and fs::result_entry(watch, index) == "hello.txt" {
                found = true
            }
            index = index + 1
        }
        if not found {
            time::sleep(20)
        }
        tries = tries + 1
    }
    fs::result_release(watch)
    if found { say "created hello.txt" } else { say "missing hello.txt" }
}
'''


def run_harness(clang: str, repo: Path, root: Path) -> str:
    runtime = repo / "freakc" / "runtime"
    source = root / "watch_harness.c"
    source.write_text(HARNESS, encoding="utf-8")
    exe = root / ("watch_harness.exe" if os.name == "nt" else "watch_harness")
    flags = ["-lws2_32", "-lshell32"] if os.name == "nt" else ["-lm"]
    built = subprocess.run(
        [clang, str(source), str(runtime / "freak_runtime.c"), str(runtime / "freak_llvm_runtime.c"),
         f"-I{runtime}", "-O1", "-g", "-w", "-DFREAK_RUNTIME_OWNERSHIP_AUDIT=1", *flags, "-o", str(exe)],
        capture_output=True, text=True, timeout=180,
    )
    assert built.returncode == 0, built.stderr
    watched = root / "watched"
    outside = root / "outside"
    watched.mkdir()
    outside.mkdir()
    result = subprocess.run([str(exe), str(watched), str(outside)], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, f"harness failed ({result.returncode})\n{result.stdout}\n{result.stderr}"
    assert "ownership audit found" not in result.stderr, result.stderr
    line = result.stdout.strip()
    if sys.platform.startswith("linux") or os.name == "nt":
        assert line == "ok", line
    else:
        assert line.startswith("unsupported "), line
    return line


def run_program(compiler: Path, clang: str, repo: Path, root: Path, backend: str, supported: bool) -> str:
    source = root / f"watch_{backend}.fk"
    source.write_text(PROGRAM, encoding="utf-8")
    require_ok(run([str(compiler), str(source), f"--{backend}", "--strict-borrow"], root), f"watch/{backend} emission")
    generated = Path(str(source) + (".c" if backend == "c" else ".ll"))
    binary = root / (f"watch_{backend}.exe" if os.name == "nt" else f"watch_{backend}")
    os.environ.setdefault("FREAK_CLANG", clang)
    compile_generated(clang=clang, repo=repo, generated=generated, backend=backend, binary=binary)
    folder = root / f"program_{backend}"
    folder.mkdir()
    executed = subprocess.run([str(binary), str(folder)], capture_output=True, text=True, timeout=60)
    assert executed.returncode == 0, (backend, executed.stdout, executed.stderr)
    assert "ownership audit found" not in executed.stderr, (backend, executed.stderr)
    line = executed.stdout.strip()
    if supported:
        assert line == "created hello.txt", (backend, line)
    else:
        assert line.startswith("unsupported "), (backend, line)
    return line


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, help="fresh exact-source native stage2 compiler")
    parser.add_argument("--clang", default=os.environ.get("FREAK_CLANG") or shutil.which("clang"))
    parser.add_argument("--runtime-only", action="store_true", help="skip the compiled FREAK program")
    args = parser.parse_args()
    assert args.clang, "Clang is required"
    repo = Path(__file__).resolve().parents[1]
    supported = sys.platform.startswith("linux") or os.name == "nt"
    with tempfile.TemporaryDirectory(prefix="freak-fs-watch-") as directory:
        root = Path(directory)
        print(f"PASS runtime {run_harness(args.clang, repo, root)}")
        if not args.runtime_only:
            compiler = (
                args.compiler.resolve(strict=True) if args.compiler
                else build_stage2(clang=args.clang, repo=repo, root=root)
            )
            for backend in ("c", "llvm"):
                print(f"PASS {backend} {run_program(compiler, args.clang, repo, root, backend, supported)}")
    print("fs watch: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
