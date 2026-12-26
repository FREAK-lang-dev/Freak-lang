#!/usr/bin/env python3
"""freak commands that meet in one project wait for its package lock.

An editor checks a file in the background while the user runs the project.
Both read the package graph under .freak/graph.lock; the second used to stop
with "graph preparation is active or private cache lock is unavailable".
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

COMMANDS = 8  # enough at once that some always meet at the lock
ROUNDS = 5
HOLD_SECONDS = 1.5  # past the point where freak says what it waits for


def check(freak: Path, project: Path) -> subprocess.Popen:
    return subprocess.Popen([str(freak), "check", "src/main.fk"], cwd=project, text=True, encoding="utf-8",
                            errors="replace", stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def main() -> int:
    freak = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="freak-lock-wait-") as location:
        project = Path(location) / "app"
        (project / "src").mkdir(parents=True)
        (project / "src/main.fk").write_text('task main() { say "hi" }\n', encoding="utf-8")
        (project / "hangar.toml").write_text(
            '[project]\nname = "app"\nversion = "0.1.0"\nkind = "app"\nentry = "src/main.fk"\n', encoding="utf-8")

        for _ in range(ROUNDS):
            # a new project: the commands also race to make .freak
            shutil.rmtree(project / ".freak", ignore_errors=True)
            (project / "hangar.lock").unlink(missing_ok=True)
            running = [check(freak, project) for _ in range(COMMANDS)]
            for process in running:
                out, err = process.communicate(timeout=60)
                assert process.returncode == 0, out + err
        print("lock-wait:commands-at-once:passed", flush=True)

        if os.name == "posix":
            import fcntl
            with open(project / ".freak/graph.lock", "r+b") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                process = check(freak, project)
                time.sleep(HOLD_SECONDS)
                assert process.poll() is None, "freak didn't wait for the lock"
                fcntl.flock(lock, fcntl.LOCK_UN)
                out, err = process.communicate(timeout=60)
            assert process.returncode == 0, out + err
            assert "waiting for another freak command" in err, err
            print("lock-wait:held:passed", flush=True)

            # a folder others can read is no lock to wait for
            (project / ".freak").chmod(0o755)
            started = time.monotonic()
            process = check(freak, project)
            out, err = process.communicate(timeout=60)
            assert process.returncode != 0 and time.monotonic() - started < 10, out + err
            print("lock-wait:not-private:passed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
