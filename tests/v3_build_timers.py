#!/usr/bin/env python3
"""Build timers and the plain/live view contract.

- `--timings=json` prints one freak-timings/1 object with monotonic,
  millisecond-rounded laps whose top-level phases fit inside the total.
- `--timings` prints the table; malformed values are rejected up front.
- Piped output (the plain view) never moves the cursor, so CI logs stay
  readable. FREAK_LIVE=1 forces the live view and only then may the CLI
  emit cursor-up sequences.
- check, transpile and failing builds report their time too.
- Motion: --reduced-motion draws no scenes and nothing that blinks,
  --no-animation never moves the cursor, a flag beats FREAK_MOTION, and
  neither reaches the program that `freak run` starts.
- The skull of a failed command comes after the whole error, rewrites only
  its own rows and stays away without full motion.
- The logo varies, and the stage loses its temper when a build drags on.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CURSOR_MOVE = re.compile(rb"\x1b\[\d*[AJK]|\x1b\[\?\d+[hl]")
STYLE = re.compile(rb"\x1b\[[0-9;]*m")
HALF_BLOCK = "\u2580".encode()  # only scenes draw these
BLINK = b"\x1b[5m"
# Live frames (CLI_FX_BEGIN to CLI_FX_END) that get wiped off the screen again. A
# machine that needs longer than VIEW_QUIET_MS (150 ms) before the first report shows some.
WIPED_FRAMES = re.compile(
    rb"(?:\x1b\[\?2026h(?:(?!\x1b\[\?2026l).)*\x1b\[\?2026l)+\x1b\[\d+A\r\x1b\[J", re.S)


def run(freak, repo, *args, env=None, timeout=600):
    merged = os.environ.copy()
    merged.pop("FREAK_LIVE", None)
    merged.pop("FREAK_TIMINGS", None)
    merged.pop("FREAK_PLAIN", None)
    merged.pop("COLUMNS", None)
    merged.pop("FREAK_MOTION", None)
    merged.pop("FREAK_WAIFU", None)
    merged.pop("FREAK_LOGO", None)
    merged.pop("NO_COLOR", None)
    merged.pop("FREAK_NO_COLOR", None)
    # Windows without a modern terminal (CI has none) gets ASCII art, which has
    # no scenes. Ask for the same drawings everywhere.
    merged.pop("FREAK_ASCII", None)
    merged["FREAK_UNICODE"] = "1"
    if env:
        merged.update(env)
    return subprocess.run([freak, *args], cwd=repo, env=merged, capture_output=True, timeout=timeout)


def timings_json(stdout: bytes) -> dict:
    for line in reversed(stdout.decode("utf-8", "replace").splitlines()):
        line = line.strip()
        if line.startswith('{"schema":"freak-timings/1"'):
            return json.loads(line)
    raise AssertionError("no freak-timings/1 line:\n" + stdout.decode("utf-8", "replace"))


def check_report(report: dict, command: str, outcome: str, phases: list) -> None:
    assert report["schema"] == "freak-timings/1", report
    assert report["clock"] == "monotonic", report
    assert report["command"] == command, report
    assert report["outcome"] == outcome, report
    total_ns = report["total_ns"]
    assert total_ns > 0 and report["total_ms"] == (total_ns + 500000) // 1000000, report
    names = [p["name"] for p in report["phases"] if p["depth"] == 0]
    for phase in phases:
        assert phase in names, (phase, names)
    top = [p for p in report["phases"] if p["depth"] == 0]
    assert sum(p["ns"] for p in top) <= total_ns, report
    for p in report["phases"]:
        assert p["ns"] >= 0 and p["start_ns"] >= 0, p
        assert p["start_ns"] + p["ns"] <= total_ns + 1000000, p
        assert p["ms"] == (p["ns"] + 500000) // 1000000 or p["ns"] == 0, p


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: v3_build_timers.py FREAK", file=sys.stderr)
        return 2
    freak = str(Path(sys.argv[1]).resolve())
    repo = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="freak-build-timers-") as tmp:
        tmp_path = Path(tmp)
        hello = tmp_path / "hello.fk"
        hello.write_text('say "timers"\n', encoding="utf-8")
        bad = tmp_path / "bad.fk"
        bad.write_text('task main() -> void {\n    pilot x: int = "nope"\n    say x\n}\n', encoding="utf-8")
        exe = tmp_path / "hello-bin"

        built = run(freak, repo, "build", str(hello), "-o", str(exe), "--timings=json")
        assert built.returncode == 0, built.stdout + built.stderr
        assert not CURSOR_MOVE.search(built.stdout), "plain (piped) output moved the cursor"
        report = timings_json(built.stdout)
        check_report(report, "build", "ok", ["Sources & packages", "Lexing", "Parsing", "Type checking", "Emit LLVM IR", "Native binary"])
        nested = [p for p in report["phases"] if p["depth"] > 0]
        assert nested, "child processes were not recorded as nested laps"
        assert b"Time:   " in built.stdout and b"ms" in built.stdout, built.stdout
        print("build --timings=json: schema, rounding and nesting OK", flush=True)

        table = run(freak, repo, "build", str(hello), "-o", str(exe), "--timings")
        assert table.returncode == 0, table.stdout + table.stderr
        assert b"TIMINGS" in table.stdout and b"Total" in table.stdout, table.stdout
        print("build --timings: table OK", flush=True)

        env_json = run(freak, repo, "check", str(hello), env={"FREAK_TIMINGS": "json"})
        assert env_json.returncode == 0, env_json.stdout + env_json.stderr
        check_report(timings_json(env_json.stdout), "check", "ok", ["Sources & packages", "Lexing", "Parsing", "Type checking"])
        assert b"no type errors found" in env_json.stdout and b"Time:   " in env_json.stdout, env_json.stdout
        print("check via FREAK_TIMINGS=json: OK", flush=True)

        failed = run(freak, repo, "build", str(bad), "--timings=json")
        assert failed.returncode != 0, failed.stdout
        check_report(timings_json(failed.stdout), "build", "failed", ["Type checking"])
        assert b"BUILD FAILED" in failed.stdout and b"Time:   " in failed.stdout, failed.stdout
        print("failed build reports its time: OK", flush=True)

        transpiled = run(freak, repo, "transpile", str(hello), "--timings=json")
        assert transpiled.returncode == 0, transpiled.stdout + transpiled.stderr
        check_report(timings_json(transpiled.stdout), "transpile", "ok", ["Emit LLVM IR"])
        print("transpile timings: OK", flush=True)

        rejected = run(freak, repo, "build", str(hello), "--timings=xml")
        assert rejected.returncode == 1 and b"--timings must be" in rejected.stdout, rejected.stdout
        print("malformed --timings rejected: OK", flush=True)

        live = run(freak, repo, "build", str(hello), "-o", str(exe), env={"FREAK_LIVE": "1"})
        assert live.returncode == 0, live.stdout + live.stderr
        assert b"BUILD SUCCESSFUL" in STYLE.sub(b"", live.stdout), live.stdout
        assert HALF_BLOCK in live.stdout and BLINK in live.stdout, live.stdout
        # The live view closes with a summary card instead of the plain rows.
        assert b"Time:   " not in live.stdout and b"  \xe2\x9c\x93  Lexing (" not in live.stdout, live.stdout
        plain = run(freak, repo, "build", str(hello), "-o", str(exe), env={"FREAK_LIVE": "1", "FREAK_PLAIN": "1"})
        assert plain.returncode == 0 and not CURSOR_MOVE.search(plain.stdout), plain.stdout
        assert b"Time:   " in plain.stdout, plain.stdout
        narrow = run(freak, repo, "build", str(hello), "-o", str(exe), env={"FREAK_LIVE": "1", "COLUMNS": "60"})
        assert narrow.returncode == 0 and not CURSOR_MOVE.search(narrow.stdout) and b"Time:   " in narrow.stdout, narrow.stdout
        print("live view renders; FREAK_PLAIN and narrow COLUMNS fall back to plain: OK", flush=True)

        # The header keeps the end of a long path and never cuts a letter in half.
        wide = tmp_path / ("\u754c" * 24 + ".fk")
        wide.write_text(hello.read_text(encoding="utf-8"), encoding="utf-8")
        for pad in ("", "a", "ab"):
            shifted = wide.with_name("\u754c" * 24 + pad + ".fk")
            wide = wide.rename(shifted)
            checked = run(freak, repo, "check", str(wide), env={"FREAK_LIVE": "1", "COLUMNS": "100"})
            assert checked.returncode == 0, checked.stdout + checked.stderr
            assert "\u754c" + pad + ".fk" in checked.stdout.decode("utf-8"), checked.stdout  # strict decode
        print("long non-ASCII file names stay valid UTF-8: OK", flush=True)

        def live_build(*flags, **env):
            result = run(freak, repo, "build", str(hello), "-o", str(exe), *flags, env={"FREAK_LIVE": "1", **env})
            assert result.returncode == 0, result.stdout + result.stderr
            assert b"BUILD SUCCESSFUL" in STYLE.sub(b"", result.stdout), result.stdout
            return result.stdout

        for calm in (live_build("--reduced-motion"), live_build(FREAK_MOTION="reduced")):
            assert HALF_BLOCK not in calm and BLINK not in calm, calm
        for still in (live_build("--no-animation"), live_build("--motion=off", FREAK_MOTION="full")):
            assert not CURSOR_MOVE.search(still) and HALF_BLOCK not in still and BLINK not in still, still
        assert HALF_BLOCK in live_build("--motion=full", FREAK_MOTION="off")
        plain_letters = live_build(FREAK_ASCII="1", FREAK_UNICODE="")
        assert HALF_BLOCK not in plain_letters and b"  OK  Lexing" in STYLE.sub(b"", plain_letters), plain_letters
        piped = run(freak, repo, "version", "--motion=full")
        assert piped.returncode == 0 and not CURSOR_MOVE.search(piped.stdout), piped.stdout
        bogus = run(freak, repo, "build", str(hello), "--motion=ludicrous")
        assert bogus.returncode == 1 and b"--motion must be" in bogus.stdout, bogus.stdout
        echo = tmp_path / "echo.fk"
        echo.write_text('task main() -> void {\n    say process::args_count()\n    say process::arg(1)\n}\n', encoding="utf-8")
        passed = run(freak, repo, "run", str(echo), "--no-animation", "--", "--no-animation")
        assert passed.returncode == 0 and b"\n2\n--no-animation\n" in passed.stdout.replace(b"\r", b""), passed.stdout
        print("reduced motion, no animation, precedence and pass-through: OK", flush=True)

        captain = b"CAPTAIN TOMOSHI"
        for shown in (live_build("--waifu"), live_build(FREAK_WAIFU="1")):
            plain = STYLE.sub(b"", shown)
            assert plain.index(b"BUILD SUCCESSFUL") < plain.index(captain), shown
        assert captain not in STYLE.sub(b"", live_build())
        assert captain not in STYLE.sub(b"", live_build("--no-waifu", FREAK_WAIFU="1"))
        still = live_build("--waifu", "--no-animation")
        assert captain in STYLE.sub(b"", still) and not CURSOR_MOVE.search(still), still
        # She never reaches a pipe or the program that `freak run` starts.
        piped = run(freak, repo, "build", str(hello), "--waifu", env={"FREAK_WAIFU": "1"})
        assert piped.returncode == 0 and captain not in piped.stdout and HALF_BLOCK not in piped.stdout, piped.stdout
        passed = run(freak, repo, "run", str(echo), "--waifu", "--", "--waifu")
        assert passed.returncode == 0 and b"\n2\n--waifu\n" in passed.stdout.replace(b"\r", b""), passed.stdout
        print("waifu mode is opt-in, after the result, and absent from pipes: OK", flush=True)

        def live_failure(*flags):
            result = run(freak, repo, "build", str(bad), *flags, env={"FREAK_LIVE": "1"})
            text = STYLE.sub(b"", result.stdout)
            assert result.returncode != 0 and b"BUILD FAILED" in text and b"Type checking" in text, result.stdout
            return result.stdout

        skull = live_failure()
        report_end = skull.index(b"code generation skipped")
        # 13 is CLI_SKULL_ROWS: it may only go back over the rows it drew.
        assert set(re.findall(rb"\x1b\[(\d+)A", skull[report_end:])) == {b"13"}, skull
        assert HALF_BLOCK not in WIPED_FRAMES.sub(b"", skull[:report_end]), skull
        assert HALF_BLOCK in skull[report_end:], skull
        assert HALF_BLOCK not in live_failure("--reduced-motion")
        assert not CURSOR_MOVE.search(live_failure("--no-animation"))
        with_captain = STYLE.sub(b"", live_failure("--waifu"))
        assert with_captain.rindex(b"BUILD FAILED") < with_captain.index(captain), with_captain
        print("a failure shows the skull under the full error, with full motion only: OK", flush=True)

        # `freak` says where to start, `freak help` lists everything, and the board
        # animation settles on exactly the text a pipe gets.
        front, manual = run(freak, repo), run(freak, repo, "help")
        assert front.returncode == 0 and b"freak help" in STYLE.sub(b"", front.stdout), front.stdout
        assert manual.returncode == 0, manual.stdout
        listed = STYLE.sub(b"", manual.stdout).decode("utf-8")
        for command in ("build", "run", "check", "transpile", "test", "doc", "init", "hangar", "doctor", "upgrade", "version",
                        "about", "flex", "lsp", "runtime", "audit-conformance", "foreshadow-audit", "v4", "bootstrap-v4"):
            assert re.search(rf"^  {command}\b", listed, re.M), (command, listed)
        assert max(map(len, listed.splitlines())) < 80, listed
        assert "freak hangar" not in listed + front.stdout.decode("utf-8"), listed
        live = run(freak, repo, "help", env={"FREAK_LIVE": "1"}).stdout
        assert CURSOR_MOVE.search(live), live
        settled = STYLE.sub(b"", live).decode("utf-8")
        assert all(line in settled for line in listed.splitlines()), settled[-4000:]
        lost = run(freak, repo, "no-such-command")
        assert lost.returncode == 1 and b"Run 'freak help' for" in STYLE.sub(b"", lost.stdout), lost.stdout
        print("front door and manual: OK", flush=True)

        # The old `freak hangar` is `hangar` plus one line on stderr: same output,
        # same exit code, every argument passed on, wherever a motion flag sits.
        hangar = Path(freak).with_name("hangar" + Path(freak).suffix)
        with tempfile.TemporaryDirectory(prefix="freak-old-hangar-") as empty:
            for before, arguments, status in (((), (), 0), ((), ("help",), 0), ((), ("--version",), 0),
                                              (("--no-animation",), ("version",), 1), ((), ("remove", "two words"), 1),
                                              ((), ("no-such-command",), 1)):
                short = run(hangar, Path(empty), *arguments)
                old = run(freak, Path(empty), *before, "hangar", *arguments)
                assert (old.returncode, old.stdout) == (short.returncode, short.stdout), (arguments, old, short)
                assert short.returncode == status, (arguments, short)
                notice = old.stderr.replace(b"\r\n", b"\n")
                assert notice.count(b"\n") == 1 and b"now just 'hangar'" in notice, (arguments, old.stderr)
                assert b"now just" not in short.stderr, short.stderr
        print("freak hangar forwards to hangar and says so on stderr: OK", flush=True)

        # 0 is the classic logo, 1..15 the gags (15 needs Captain Tomoshi, else the
        # cat steps in), 18 the shop sign (2) upside down.
        logos = {}
        for number in (*range(16), 18):
            shown = run(freak, repo, env={"FREAK_LIVE": "1", "FREAK_LOGO": str(number)})
            assert shown.returncode == 0 and b"self-hosting compiler" in STYLE.sub(b"", shown.stdout), shown.stdout
            logos[number] = shown.stdout[:shown.stdout.index(b"self-hosting")].split(b"\x1b[?2026h")[-2]  # the finished logo
        without_tomoshi = logos.pop(15)
        assert without_tomoshi == logos[1], "Tomoshi's logo without --waifu"
        assert len(set(logos.values())) == 16, len(set(logos.values()))
        assert b"WHO TOOK THE LOGO?" in STYLE.sub(b"", logos[6]), logos[6]
        caught = run(freak, repo, env={"FREAK_LIVE": "1", "FREAK_LOGO": "15", "FREAK_WAIFU": "1"})
        assert b"I caught it" in STYLE.sub(b"", caught.stdout), caught.stdout
        piped = run(freak, repo, env={"FREAK_LOGO": "1"})
        assert not CURSOR_MOVE.search(piped.stdout) and HALF_BLOCK not in piped.stdout, piped.stdout
        print("logo variants: OK", flush=True)

        if os.name == "posix":
            # A linker that naps past CLI_TEMPER_ANNOYED (6 s).
            slow = tmp_path / "slow-bin"
            slow.mkdir()
            real = shutil.which("clang")
            assert real, "clang is not on PATH"
            nap = slow / "clang"
            nap.write_text(f'#!/bin/sh\ncase " $* " in *hello-bin*) sleep 7;; esac\nexec "{real}" "$@"\n', encoding="utf-8")
            nap.chmod(0o755)
            dragged = live_build(PATH=f"{slow}{os.pathsep}{os.environ['PATH']}", FREAK_CLANG="")
            assert b"ANNOYED" in dragged, dragged
            # An ordinary build must stay calm, unless this machine is so busy
            # that it needs CLI_TEMPER_ANNOYED for one: then the badge is right.
            started = time.monotonic()
            quick = live_build()
            assert b"ANNOYED" not in quick or time.monotonic() - started >= 6, quick
            print("a slow build annoys the stage, a quick one does not: OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
