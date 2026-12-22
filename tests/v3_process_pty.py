#!/usr/bin/env python3
"""Execution gate for terminal children: process::command_pty, command_resize
and command_take_stdout_bytes / command_take_stderr_bytes.

Part 1 drives the runtime from C against a small helper program: it must
see a terminal of the asked size on stdin, stdout and stderr; typing (Enter
as a carriage return) reaches it; a resize reaches it while it runs; Ctrl+C
typed into the terminal interrupts it; its exit code or signal comes back;
output far past the capture limit is fine while the caller keeps taking it;
cancelling a program that never stops writing really ends it; a missing
program fails to spawn; misuse fails loudly. POSIX uses a pseudo-terminal,
Windows ConPTY. Part 2 builds a FREAK program with a fresh stage2 compiler on
both backends and runs the helper on a terminal through the same calls.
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

CHILD = r'''#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <windows.h>
#include <io.h>
#define isatty _isatty
static volatile LONG interrupted;
static BOOL WINAPI on_break(DWORD kind) { if (kind == CTRL_C_EVENT) { interrupted = 1; return TRUE; } return FALSE; }
static void pause_ms(int ms) { Sleep((DWORD)ms); }
static int self_id(void) { return (int)GetCurrentProcessId(); }
static void size_of(int *columns, int *rows) {
    CONSOLE_SCREEN_BUFFER_INFO info;
    HANDLE out = CreateFileW(L"CONOUT$", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL);
    *columns = *rows = 0;
    if (out != INVALID_HANDLE_VALUE && GetConsoleScreenBufferInfo(out, &info)) {
        *columns = info.srWindow.Right - info.srWindow.Left + 1;
        *rows = info.srWindow.Bottom - info.srWindow.Top + 1;
    }
    if (out != INVALID_HANDLE_VALUE) CloseHandle(out);
}
#else
#include <unistd.h>
#include <signal.h>
#include <time.h>
#include <sys/ioctl.h>
static volatile sig_atomic_t interrupted;
static void on_interrupt(int number) { (void)number; interrupted = 1; }
static void pause_ms(int ms) { struct timespec t = {ms / 1000, (ms % 1000) * 1000000L}; nanosleep(&t, NULL); }
static int self_id(void) { return (int)getpid(); }
static void size_of(int *columns, int *rows) {
    struct winsize size; memset(&size, 0, sizeof(size));
    ioctl(1, TIOCGWINSZ, &size);
    *columns = size.ws_col; *rows = size.ws_row;
}
#endif

int main(int argc, char **argv) {
    if (argc < 2) return 90;
    setvbuf(stdout, NULL, _IONBF, 0);
    int columns, rows;
    if (!strcmp(argv[1], "info")) {
        size_of(&columns, &rows);
        printf("tty:%d%d%d size:%dx%d\n", isatty(0) ? 1 : 0, isatty(1) ? 1 : 0, isatty(2) ? 1 : 0, columns, rows);
        fprintf(stderr, "on-stderr\n");
        return 0;
    }
    if (!strcmp(argv[1], "echo")) {
        char line[256];
        printf("ready\n");
        if (!fgets(line, sizeof line, stdin)) return 91;
        line[strcspn(line, "\r\n")] = 0;
        printf("got:%s\n", line);
        return 5;
    }
    if (!strcmp(argv[1], "resize")) {
        int c0, r0;
        size_of(&c0, &r0);
        printf("ready\n");
        for (int i = 0; i < 500; i++) {
            size_of(&columns, &rows);
            if (columns != c0 || rows != r0) { printf("size:%dx%d\n", columns, rows); return 0; }
            pause_ms(20);
        }
        return 92;
    }
    if (!strcmp(argv[1], "interrupt")) {
#ifdef _WIN32
        SetConsoleCtrlHandler(on_break, TRUE);
#else
        signal(SIGINT, on_interrupt);
#endif
        printf("ready\n");
        for (int i = 0; i < 500 && !interrupted; i++) pause_ms(20);
        if (!interrupted) return 93;
        printf("interrupted\n");
        return 3;
    }
    if (!strcmp(argv[1], "spam")) {
        printf("pid:%d\n", self_id());
        for (;;) { printf("spam spam spam spam\n"); pause_ms(1); }
    }
    if (!strcmp(argv[1], "flood")) {
        long total = atol(argv[2]);
        char line[65]; memset(line, 'x', 63); line[63] = '\n'; line[64] = 0;
        for (long sent = 0; sent < total; sent += 64) fputs(line, stdout);
        printf("END\n");
        return 0;
    }
    if (!strcmp(argv[1], "die")) {
#ifdef _WIN32
        return 4;
#else
        raise(SIGTERM);
        return 94;
#endif
    }
    return 95;
}
'''

HARNESS = r'''#include "freak_runtime.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <errno.h>
#ifdef _WIN32
#include <windows.h>
static void pause_ms(int ms) { Sleep((DWORD)ms); }
#else
#include <unistd.h>
#include <signal.h>
#include <time.h>
static void pause_ms(int ms) { struct timespec t = {ms / 1000, (ms % 1000) * 1000000L}; nanosleep(&t, NULL); }
#endif

static const char *child;
static int failures;
static char seen[1 << 16];
static size_t seen_length;
static long long seen_total;

static void fail(const char *what, const char *detail) {
    fprintf(stderr, "FAIL %s %s\n", what, detail ? detail : "");
    failures++;
}
/* Takes what the terminal printed since last time; keeps the newest 64 KiB. */
static void take(int64_t job) {
    int64_t bytes = freak_process_command_take_stdout_bytes(job);
    int64_t length = freak_byte_buffer_length(bytes);
    for (int64_t i = 0; i < length; i++) {
        if (seen_length == sizeof(seen) - 1) {
            memmove(seen, seen + sizeof(seen) / 2, sizeof(seen) / 2 - 1);
            seen_length = sizeof(seen) / 2 - 1;
        }
        seen[seen_length++] = (char)freak_byte_buffer_byte_at(bytes, i);
    }
    seen[seen_length] = 0;
    seen_total += length;
    freak_byte_buffer_release(bytes);
}
static void forget(void) { seen_length = 0; seen[0] = 0; seen_total = 0; }
static int wait_text(int64_t job, const char *text, int budget_ms) {
    for (int waited = 0; ; waited += 10) {
        freak_process_command_poll(job);
        take(job);
        if (strstr(seen, text)) return 1;
        if (waited >= budget_ms) break;
        pause_ms(10);
    }
    fail("missing text:", text);
    fprintf(stderr, "  saw: %s\n", seen);
    return 0;
}
static int64_t start(const char *mode, const char *extra, int64_t columns, int64_t rows, int64_t limit) {
    int64_t job = freak_process_command_new(freak_word_lit(child));
    freak_process_command_arg(job, freak_word_lit(mode));
    if (extra) freak_process_command_arg(job, freak_word_lit(extra));
    freak_process_command_pty(job, columns, rows);
    forget();
    freak_process_command_spawn(job, 20000, limit, limit);
    return job;
}
static void finish(int64_t job, const char *name, int64_t status, int64_t code) {
    int64_t ended = freak_process_command_wait(job);
    take(job);
    if (ended != status) {
        char detail[512];
        freak_word error = freak_process_command_error(job);
        snprintf(detail, sizeof detail, "%s: status %lld want %lld (%.*s)", name, (long long)ended,
                 (long long)status, (int)error.length, error.data);
        freak_word_release_owned(&error);
        fail("status", detail);
    } else if (status == FREAK_COMMAND_EXITED && freak_process_command_exit_code(job) != code) {
        char detail[128];
        snprintf(detail, sizeof detail, "%s: exit %lld want %lld", name,
                 (long long)freak_process_command_exit_code(job), (long long)code);
        fail("exit code", detail);
    }
}

int main(int argc, char **argv) {
    if (argc < 3) return 2;
    child = argv[1];
    if (!strcmp(argv[2], "pty-inherit")) {
        int64_t job = freak_process_command_new(freak_word_lit(child));
        freak_process_command_pty(job, 80, 24);
        freak_process_command_spawn_inherit(job, 1000);
        return 0;
    }
    if (!strcmp(argv[2], "pty-size")) {
        int64_t job = freak_process_command_new(freak_word_lit(child));
        freak_process_command_pty(job, 0, 24);
        return 0;
    }

    /* the child sees a terminal on all three streams, of the size asked;
       stderr comes through the same stream */
    int64_t job = start("info", NULL, 100, 30, 1 << 20);
    finish(job, "info", FREAK_COMMAND_EXITED, 0);
    if (!strstr(seen, "tty:111 size:100x30")) fail("info", seen);
    if (!strstr(seen, "on-stderr")) fail("stderr not on the terminal", seen);
    freak_process_command_release(job);

    /* typing: Enter is a carriage return, as from a keyboard */
    job = start("echo", NULL, 80, 24, 1 << 20);
    if (wait_text(job, "ready", 10000)) {
        if (freak_process_command_write(job, freak_word_lit("hello\r")) != 0) fail("write", NULL);
        wait_text(job, "got:hello", 10000);
    }
    finish(job, "echo", FREAK_COMMAND_EXITED, 5);
    freak_process_command_release(job);

    /* resizing reaches the running program */
    job = start("resize", NULL, 80, 24, 1 << 20);
    if (wait_text(job, "ready", 10000)) {
        if (freak_process_command_resize(job, 132, 43) != 0) fail("resize", NULL);
        wait_text(job, "size:132x43", 10000);
    }
    finish(job, "resize", FREAK_COMMAND_EXITED, 0);
    freak_process_command_release(job);

    /* Ctrl+C typed into the terminal interrupts the program */
    job = start("interrupt", NULL, 80, 24, 1 << 20);
    if (wait_text(job, "ready", 10000)) {
        freak_process_command_write(job, freak_word_lit("\x03"));
        wait_text(job, "interrupted", 10000);
    }
    finish(job, "interrupt", FREAK_COMMAND_EXITED, 3);
    freak_process_command_release(job);

    /* how the program ended comes through */
#ifdef _WIN32
    job = start("die", NULL, 80, 24, 1 << 20);
    finish(job, "die", FREAK_COMMAND_EXITED, 4);
#else
    job = start("die", NULL, 80, 24, 1 << 20);
    finish(job, "die", FREAK_COMMAND_SIGNALED, 0);
    if (freak_process_command_signal(job) != SIGTERM) fail("die signal", NULL);
#endif
    freak_process_command_release(job);

    /* far more output than the limit, taken as it comes: no limit error */
    job = start("flood", "2000000", 80, 24, 65536);
    wait_text(job, "END", 20000);
    finish(job, "flood", FREAK_COMMAND_EXITED, 0);
    if (seen_total < 2000000) fail("flood total", NULL);
    freak_process_command_release(job);

    /* cancelling a program that never stops writing ends it */
    job = start("spam", NULL, 80, 24, 1 << 20);
    if (wait_text(job, "pid:", 10000)) {
        wait_text(job, "\n", 10000);
        long pid = strtol(strstr(seen, "pid:") + 4, NULL, 10);
        freak_process_command_terminate(job);
        if (freak_process_command_status(job) != FREAK_COMMAND_CANCELLED) fail("cancel status", NULL);
#ifndef _WIN32
        int gone = 0;
        for (int tries = 0; tries < 200 && !gone; tries++) {
            if (kill((pid_t)pid, 0) != 0 && errno == ESRCH) gone = 1; else pause_ms(10);
        }
        if (!gone) { fail("cancelled program still running", NULL); kill((pid_t)pid, SIGKILL); }
#else
        HANDLE process = OpenProcess(SYNCHRONIZE, FALSE, (DWORD)pid);
        if (process) {
            if (WaitForSingleObject(process, 2000) != WAIT_OBJECT_0) fail("cancelled program still running", NULL);
            CloseHandle(process);
        }
#endif
    }
    freak_process_command_release(job);

    /* a missing program fails to spawn, with a reason */
    int64_t missing = freak_process_command_new(freak_word_lit("freak-no-such-program-anywhere"));
    freak_process_command_pty(missing, 80, 24);
    if (freak_process_command_run(missing, 5000, 4096, 4096) != FREAK_COMMAND_SPAWN_FAILED) fail("missing program", NULL);
    freak_process_command_release(missing);

    /* resize without a terminal */
    int64_t plain = freak_process_command_new(freak_word_lit(child));
    if (freak_process_command_resize(plain, 80, 24) != -1) fail("resize without terminal", NULL);
    freak_process_command_release(plain);

    if (freak_process_command_live() != 0) fail("commands left open", NULL);
    if (failures) return 1;
    printf("ok\n");
    return 0;
}
'''

PROGRAM = '''task main() {
    pilot helper: word = process::arg(1)
    pilot job: int = process::command_new(helper)
    process::command_arg(job, "info")
    process::command_pty(job, 90, 20)
    pilot started: int = process::command_spawn(job, 20000, 65536, 65536)
    pilot ended: int = process::command_wait(job)
    say ended
    say process::command_exit_code(job)
    pilot text: word = process::command_stdout(job)
    say text.contains("tty:111 size:90x20")
    say text.contains("on-stderr")
    pilot taken: ByteBuffer = process::command_take_stdout_bytes(job)
    say taken.length() > 0
    taken.release()
    pilot again: ByteBuffer = process::command_take_stdout_bytes(job)
    say again.length()
    again.release()
    say process::command_resize(job, 100, 30)
    process::command_release(job)
}
'''

EXPECTED = ["2", "0", "true", "true", "true", "0", "-2"]


def build_helpers(clang: str, repo: Path, root: Path) -> tuple[Path, Path]:
    runtime = repo / "freakc" / "runtime"
    suffix = ".exe" if os.name == "nt" else ""
    child_source = root / "pty_child.c"
    child_source.write_text(CHILD, encoding="utf-8")
    child = root / f"pty_child{suffix}"
    built = subprocess.run([clang, str(child_source), "-O1", "-w", "-o", str(child)],
                           capture_output=True, text=True, timeout=180)
    assert built.returncode == 0, built.stderr
    harness_source = root / "pty_harness.c"
    harness_source.write_text(HARNESS, encoding="utf-8")
    harness = root / f"pty_harness{suffix}"
    flags = ["-lws2_32", "-lshell32"] if os.name == "nt" else ["-lm"]
    built = subprocess.run(
        [clang, str(harness_source), str(runtime / "freak_runtime.c"), str(runtime / "freak_llvm_runtime.c"),
         f"-I{runtime}", "-O1", "-g", "-w", "-D_CRT_SECURE_NO_WARNINGS", "-DFREAK_RUNTIME_OWNERSHIP_AUDIT=1",
         *flags, "-o", str(harness)],
        capture_output=True, text=True, timeout=180,
    )
    assert built.returncode == 0, built.stderr
    return child, harness


def run_harness(child: Path, harness: Path, root: Path) -> None:
    result = subprocess.run([str(harness), str(child), "all"], capture_output=True, text=True,
                            timeout=180, cwd=root)
    assert result.returncode == 0, f"harness failed ({result.returncode})\n{result.stdout}\n{result.stderr}"
    assert result.stdout.strip() == "ok", result.stdout
    assert "ownership audit found" not in result.stderr, result.stderr
    for case, message in (
        ("pty-inherit", "command_pty needs command_spawn"),
        ("pty-size", "terminal size must be 1 to 32767"),
    ):
        failed = subprocess.run([str(harness), str(child), case], capture_output=True, text=True,
                                timeout=60, cwd=root)
        assert failed.returncode != 0 and message in failed.stderr, (case, failed.stdout, failed.stderr)


def run_program(compiler: Path, clang: str, repo: Path, root: Path, child: Path, backend: str) -> None:
    source = root / f"pty_{backend}.fk"
    source.write_text(PROGRAM, encoding="utf-8")
    require_ok(run([str(compiler), str(source), f"--{backend}", "--strict-borrow"], root), f"pty/{backend} emission")
    generated = Path(str(source) + (".c" if backend == "c" else ".ll"))
    binary = root / (f"pty_{backend}.exe" if os.name == "nt" else f"pty_{backend}")
    compile_generated(clang=clang, repo=repo, generated=generated, backend=backend, binary=binary)
    executed = subprocess.run([str(binary), str(child)], capture_output=True, text=True, timeout=120, cwd=root)
    assert executed.returncode == 0, (backend, executed.stdout, executed.stderr)
    assert "ownership audit found" not in executed.stderr, (backend, executed.stderr)
    assert executed.stdout.splitlines() == EXPECTED, (backend, executed.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, help="fresh exact-source native stage2 compiler")
    parser.add_argument("--clang", default=os.environ.get("FREAK_CLANG") or shutil.which("clang"))
    parser.add_argument("--runtime-only", action="store_true", help="skip the compiled FREAK program")
    args = parser.parse_args()
    assert args.clang, "Clang is required"
    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="freak-pty-") as directory:
        root = Path(directory)
        child, harness = build_helpers(args.clang, repo, root)
        run_harness(child, harness, root)
        print("PASS runtime: terminal, typing, resize, Ctrl+C, status, take, cancel, failures", flush=True)
        if not args.runtime_only:
            compiler = (
                args.compiler.resolve(strict=True) if args.compiler
                else build_stage2(clang=args.clang, repo=repo, root=root)
            )
            for backend in ("c", "llvm"):
                run_program(compiler, args.clang, repo, root, child, backend)
                print(f"PASS {backend} program on a terminal", flush=True)
    print("process pty: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
