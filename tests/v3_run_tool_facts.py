#!/usr/bin/env python3
"""freak run keeps what the toolchain probes proved between runs.

- After a run, the runtime cache holds a run-tools facts file, and the next
  cache hit reuses it: no toolchain probe runs.
- A damaged facts file, FREAK_RUN_TOOL_FACTS=off, or a change in a folder
  the proof searched (a new file in a PATH entry) makes the run prove the
  toolchain live again; the program still runs from its cache.

Usage: v3_run_tool_facts.py FREAK  (run from the repository root, like the
other CLI checks, so the CLI finds its runtime and std).
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Facts refuse files changed in the last 2 s (CLI_RUNTIME_CACHE_SETTLE_MS);
# wait a little longer so the files this test makes count as settled.
SETTLE_SECONDS = 2.5


def timings(stdout: bytes) -> dict:
    for line in reversed(stdout.decode("utf-8", "replace").splitlines()):
        line = line.strip()
        if line.startswith('{"schema":"freak-timings/1"'):
            return json.loads(line)
    raise AssertionError("no freak-timings/1 line:\n" + stdout.decode("utf-8", "replace"))


def phase_names(report: dict) -> list:
    return [phase["name"] for phase in report["phases"]]


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: v3_run_tool_facts.py FREAK", file=sys.stderr)
        return 2
    freak = str(Path(sys.argv[1]).resolve())
    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="freak-run-tool-facts-") as tmp:
        root = Path(tmp).resolve()
        cache = root / "cache"
        cache.mkdir(mode=0o700)
        extra_path = root / "path-entry"
        extra_path.mkdir()
        hello = root / "hello.fk"
        hello.write_text('say "facts"\n', encoding="utf-8")
        env = os.environ.copy()
        for name in ("FREAK_LIVE", "FREAK_TIMINGS", "FREAK_PLAIN", "COLUMNS", "FREAK_RUN_TOOL_FACTS", "FREAK_RUN_TOOL_DIAGNOSTICS"):
            env.pop(name, None)
        # The runtime cache (and its run-tools folder) lives under these.
        env["XDG_CACHE_HOME"] = str(cache)
        env["LOCALAPPDATA"] = str(cache)
        if sys.platform == "darwin":
            (cache / "Library" / "Caches").mkdir(parents=True)
            env["HOME"] = str(cache)
        env["PATH"] = str(extra_path) + os.pathsep + env.get("PATH", "")
        time.sleep(SETTLE_SECONDS)

        def run(label: str, extra: dict = None) -> dict:
            merged = dict(env)
            if extra:
                merged.update(extra)
            result = subprocess.run([freak, "run", str(hello), "--timings=json"], cwd=repo, env=merged,
                                    capture_output=True, stdin=subprocess.DEVNULL, timeout=900)
            output = result.stdout.decode("utf-8", "replace")
            assert result.returncode == 0, f"{label}: exit {result.returncode}\n{output}\n{result.stderr.decode('utf-8', 'replace')}"
            assert "facts" in output, f"{label}: program output missing\n{output}"
            return timings(result.stdout)

        def proved_live(report: dict) -> bool:
            # a live proof always asks the linker and clang for versions
            return "tool version probe" in phase_names(report)

        first = run("first run")
        facts = [path for path in cache.rglob("run-tools/*") if path.is_file() and path.name != "ownership.lock" and not path.name.endswith(".tmp")]
        assert proved_live(first), phase_names(first)
        assert facts, "no run-tools facts file was kept"
        print("facts kept after a live proof: OK")

        hit = run("second run")
        assert not proved_live(hit), phase_names(hit)
        assert "cache check: toolchain facts" in phase_names(hit), phase_names(hit)
        print("cache hit reuses the facts, no version probes: OK")

        off = run("facts off", {"FREAK_RUN_TOOL_FACTS": "off"})
        assert proved_live(off), phase_names(off)
        print("FREAK_RUN_TOOL_FACTS=off proves live: OK")

        for path in facts:
            path.write_bytes(path.read_bytes()[:200])
        damaged = run("damaged facts")
        assert proved_live(damaged), phase_names(damaged)
        print("damaged facts are proved again: OK")

        time.sleep(SETTLE_SECONDS)
        settled = run("settled again")
        assert not proved_live(settled), phase_names(settled)
        (extra_path / "unrelated-tool").write_text("not clang\n", encoding="utf-8")
        changed = run("PATH entry changed")
        assert proved_live(changed), phase_names(changed)
        print("a new file in a searched PATH folder is proved again: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
