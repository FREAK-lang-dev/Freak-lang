#!/usr/bin/env python3
"""Run independent CI commands in parallel without adding runner jobs.

Input is read from stdin (or --file) as one task per non-empty, non-comment line:
    [Label] command to run

Lines without a [Label] prefix use the command itself as the label.
All tasks run to completion so every failure in a group is reported together.
Exit status is 0 only if every task succeeds.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import threading
import time

# Default matches the 4-core GitHub-hosted runner tier while bounding memory
# pressure on larger local machines. Override explicitly with --jobs.
DEFAULT_MAX_WORKERS = 4


def parse_tasks(text: str) -> list[tuple[str, str]]:
    """Parse `[Label] command` lines, ignoring blank lines and `#` comments."""
    tasks: list[tuple[str, str]] = []
    for raw_line in text.lstrip("\ufeff").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and not line.startswith(("[ ", "[[")) and "]" in line:
            end = line.index("]")
            label = line[1:end].strip()
            command = line[end + 1 :].strip()
            if not command:
                raise ValueError(f"missing command for task [{label}]")
            tasks.append((label or command, command))
        else:
            tasks.append((line, line))
    return tasks


def resolve_bash() -> str:
    """Find a bash executable for --shell bash (prefer Git Bash over WSL on Windows)."""
    if sys.platform == "win32":
        bash = shutil.which("bash")
        if bash and not Path(bash).resolve().as_posix().replace("\\", "/").lower().endswith("/system32/bash.exe"):
            return bash
        for candidate in (
            Path("C:/Program Files/Git/bin/bash.exe"),
            Path("C:/Program Files/Git/usr/bin/bash.exe"),
        ):
            if candidate.is_file():
                return str(candidate)
        if bash:
            return bash
    else:
        bash = shutil.which("bash")
        if bash:
            return bash
    raise RuntimeError("bash executable not found for --shell bash")


def run_group(
    tasks: list[tuple[str, str]],
    *,
    jobs: int,
    shell: str,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> tuple[int, list[tuple[str, int, float, str]]]:
    """Execute tasks across up to `jobs` workers and return (exit_code, results)."""
    if not tasks:
        return 0, []
    bash_exe = resolve_bash() if shell == "bash" else None
    print_lock = threading.Lock()
    workers = max(1, min(jobs, len(tasks)))

    def run_one(index: int, label: str, command: str) -> tuple[int, str, int, float, str]:
        started = time.monotonic()
        try:
            if shell == "bash":
                assert bash_exe is not None
                argv: list[str] | str = [bash_exe, "-euo", "pipefail", "-c", command]
                use_shell = False
            elif shell == "system":
                argv = command
                use_shell = True
            else:
                raw_tokens = shlex.split(command, posix=(os.name != "nt"))
                if os.name == "nt":
                    argv = [
                        tok[1:-1]
                        if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in ("'", '"')
                        else tok
                        for tok in raw_tokens
                    ]
                else:
                    argv = raw_tokens
                use_shell = False
            proc = subprocess.run(
                argv,
                shell=use_shell,
                cwd=cwd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            returncode = proc.returncode
            output = proc.stdout
        except (OSError, ValueError) as exc:
            returncode = 127
            output = f"{type(exc).__name__}: {exc}\n"
        elapsed = time.monotonic() - started
        status = "PASS" if returncode == 0 else f"FAIL (exit {returncode})"
        with print_lock:
            print(f"{status} [{label}] ({elapsed:.1f}s)", flush=True)
            if returncode != 0 and output:
                print(f"--- output: {label} ---", flush=True)
                print(output.rstrip(), flush=True)
                print(f"--- end: {label} ---", flush=True)
        return index, label, returncode, elapsed, output

    indexed_results: dict[int, tuple[str, int, float, str]] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(run_one, index, label, command)
            for index, (label, command) in enumerate(tasks)
        ]
        for future in as_completed(futures):
            index, label, code, elapsed, output = future.result()
            indexed_results[index] = (label, code, elapsed, output)

    ordered = [indexed_results[i] for i in range(len(tasks))]
    failed = [item for item in ordered if item[1] != 0]
    return (1 if failed else 0), ordered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--jobs",
        type=int,
        default=max(1, min(DEFAULT_MAX_WORKERS, os.cpu_count() or 1)),
        help="maximum parallel worker count (default: min(4, cpu_count))",
    )
    parser.add_argument(
        "--shell",
        choices=("bash", "exec", "system"),
        default="bash",
        help="how to execute each task line (default: bash -euo pipefail -c)",
    )
    parser.add_argument(
        "--file",
        type=Path,
        help="read task lines from this file instead of stdin",
    )
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")

    raw = args.file.read_text(encoding="utf-8") if args.file else sys.stdin.read()
    tasks = parse_tasks(raw)
    started = time.monotonic()
    exit_code, results = run_group(tasks, jobs=args.jobs, shell=args.shell)
    wall = time.monotonic() - started
    cpu_sum = sum(elapsed for _, _, elapsed, _ in results)
    failed = [label for label, code, _, _ in results if code != 0]
    print(
        f"ci-group: {len(results) - len(failed)}/{len(results)} passed "
        f"in {wall:.1f}s wall ({cpu_sum:.1f}s task-sum, jobs={min(args.jobs, max(1, len(results)))})",
        flush=True,
    )
    if failed:
        print("ci-group failed tasks:", ", ".join(failed), file=sys.stderr, flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
