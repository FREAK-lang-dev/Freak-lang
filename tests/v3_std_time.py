#!/usr/bin/env python3
"""Run the std::time contract through the public CLI on C and LLVM.

tests/v35_std_time.fk holds the checks; V4 runs the same file in
check_v4_native_std_time. This runner also checks how the machine's own zone is
found: FREAK_TIME_ZONE, then TZ, then the system setting (tzutil on Windows).
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v3_std_library import build  # noqa: E402

CONTRACT = Path(__file__).resolve().parent / "v35_std_time.fk"
# "ok" lines the contract prints. Bump it with every check added there; it
# catches a program that stops early.
CHECKS = 130
# On Windows time_tzutil() must read what tzutil prints; elsewhere it's unused.
LOCAL_ZONE = """use std::time::{datetime_now, timezone_find, timezone_local, time_tzutil}
task main() -> void {
    say timezone_local().name()
    say datetime_now().offset().total_seconds().to_int()
    if process::platform_is_windows() {
        say time_tzutil()
        say timezone_find(time_tzutil()).name()
    }
}
"""


def output_of(binary: Path, **changes: str) -> list[str]:
    env = {k: v for k, v in os.environ.items() if k not in ("TZ", "FREAK_TIME_ZONE")} | changes
    p = subprocess.run([str(binary)], cwd=binary.parent, env=env, capture_output=True, timeout=120)
    text = p.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
    if p.returncode:
        raise AssertionError(f"{binary.name} exited {p.returncode}:\n{text[-3000:]}{p.stderr.decode(errors='replace')[-2000:]}")
    return text.splitlines()


def run_contract(binary: Path) -> int:
    lines = output_of(binary, FREAK_TIME_ZONE="Europe/Oslo")
    wrong = [line for line in lines if not line.startswith("ok ")]
    if wrong != ["std time checks done"] or len(lines) != CHECKS + 1:
        raise AssertionError(f"std::time contract: {len(lines) - 1} checks, expected {CHECKS}:\n" + "\n".join(wrong))
    return CHECKS


def run_local_zone(binary: Path) -> None:
    for want, env in (
        ("Europe/Oslo", {"FREAK_TIME_ZONE": "Europe/Oslo", "TZ": "Asia/Tokyo"}),
        ("Asia/Tokyo", {"FREAK_TIME_ZONE": "Mars/Olympus", "TZ": ":Asia/Tokyo"}),
        ("America/New_York", {"TZ": "/usr/share/zoneinfo/America/New_York"}),
    ):
        got = output_of(binary, **env)[0]
        if got != want:
            raise AssertionError(f"local zone with {env}: got {got!r}, wanted {want!r}")
    system = output_of(binary)
    if not system[0]:
        raise AssertionError("the system's own zone has no name")
    ask = [sys.executable, "-c", "import time; print(time.localtime().tm_gmtoff)"]
    env = {k: v for k, v in os.environ.items() if k != "TZ"}
    offset = subprocess.run(ask, env=env, capture_output=True, text=True, timeout=60, check=True).stdout.strip()
    if system[1] != offset:
        raise AssertionError(f"local zone {system[0]!r} is {system[1]} s from UTC, Python says {offset}")
    if os.name == "nt":
        real = subprocess.run(["tzutil.exe", "/g"], capture_output=True, text=True, timeout=60).stdout.strip()
        if system[2] != real or not real:
            raise AssertionError(f"tzutil says {real!r}, std::time read {system[2]!r}")
        if system[3] != system[0] and not real.endswith("_dstoff"):
            raise AssertionError(f"{real!r} is {system[3]!r}, but the local zone is {system[0]!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freak", type=Path, required=True)
    freak = parser.parse_args().freak.resolve()
    for backend in ("llvm", "c"):
        with tempfile.TemporaryDirectory(prefix="freak-std-time-") as scratch:
            source = Path(shutil.copy(CONTRACT, scratch))
            count = run_contract(build(freak, source, backend))
            probe = Path(scratch) / "local_zone.fk"
            probe.write_text(LOCAL_ZONE, encoding="utf-8", newline="\n")
            run_local_zone(build(freak, probe, backend))
        print(f"std::time {backend}: {count} checks and the local zone passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
