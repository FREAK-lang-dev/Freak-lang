#!/usr/bin/env python3
"""freak run keeps what the toolchain probes proved between runs.

- After a run, the runtime cache holds a run-tools facts file, and the next
  cache hit reuses it: no toolchain probe runs.
- A damaged facts file, FREAK_RUN_TOOL_FACTS=off, or a change in a folder
  the proof searched (a clang in an earlier PATH entry, a header in an
  earlier include folder or new on the search list, a library behind a
  linked LD_LIBRARY_PATH folder) makes the run prove the toolchain live
  again; the program still runs from its cache.

Usage: v3_run_tool_facts.py FREAK  (run from the repository root, like the
other CLI checks, so the CLI finds its runtime and std).
"""
import json
import os
import shutil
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
        include_path = root / "include-entry"
        include_path.mkdir()
        # existing subfolders: one like a system include folder's sys/, and
        # ones only an __has_include in the shadow header below names
        (include_path / "sys").mkdir()
        (include_path / "feature").mkdir()
        (include_path / "remark").mkdir()
        # a header the shadow pulls in quotes "quoted/q.h", found on the
        # search list; sys/quoted/ (next to the includer) is looked in first
        (include_path / "quoted").mkdir()
        (include_path / "quoted" / "q.h").write_text("/* q */\n", encoding="utf-8")
        (include_path / "sys" / "quoted").mkdir()
        # and quotes "continued/r.h" in a directive continued onto a second
        # line (its own folders, so the q.h watch can't catch it)
        (include_path / "continued").mkdir()
        (include_path / "continued" / "r.h").write_text("/* r */\n", encoding="utf-8")
        (include_path / "sys" / "continued").mkdir()
        (include_path / "sys" / "quoting.h").write_text(
            '#include "quoted/q.h"\n#include \\\n  "continued/r.h"\n', encoding="utf-8"
        )
        # a header whose only directives have a splice inside the keyword
        # (no "include" text left in it), each with its own folders
        (include_path / "spliced").mkdir()
        (include_path / "spliced" / "s.h").write_text("/* s */\n", encoding="utf-8")
        (include_path / "sys" / "spliced").mkdir()
        (include_path / "splicedopt").mkdir()
        # and a quoted include right after a comment that spans lines
        (include_path / "spanned").mkdir()
        (include_path / "spanned" / "c.h").write_text("/* c */\n", encoding="utf-8")
        (include_path / "sys" / "spanned").mkdir()
        (include_path / "sys" / "spanning.h").write_text(
            '/* an explanation\n*/ #include "spanned/c.h"\n', encoding="utf-8"
        )
        (include_path / "sys" / "spliced.h").write_text(
            '#if __has_inc\\\nlude(<splicedopt/o.h>)\n#endif\n#inc\\\nlude "spliced/s.h"\n',
            encoding="utf-8",
        )
        # a CPATH folder that doesn't exist yet: clang leaves it off its list
        early_path = root / "early-entry"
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
        if os.name != "nt":
            # searched before the system folders, empty until the shadow case
            env["CPATH"] = str(early_path) + os.pathsep + str(include_path)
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

        def why(report: dict) -> str:
            # the phases, then what the kept facts watch, so a CI failure on
            # a platform we can't reproduce shows which folder was missed
            lines = [repr(phase_names(report))]
            for path in sorted(cache.rglob("run-tools/*")):
                if path.is_file() and path.name != "ownership.lock" and not path.name.endswith(".tmp"):
                    text = path.read_text(encoding="utf-8", errors="replace")
                    lines.extend(line for line in text.splitlines() if "\t" in line and not line.startswith("d\t"))
            lines.append("CPATH=" + env.get("CPATH", ""))
            return "\n".join(lines)

        def rebuilt(report: dict) -> bool:
            # a program cache miss compiles and links the program again:
            # with a runtime object, from source, or against the packaged
            # runtime (Windows and other unproved toolchains)
            names = phase_names(report)
            return any(name in names for name in ("Clang program compilation/link", "Clang compilation/link", "packaged runtime link"))

        def proved_live(report: dict) -> bool:
            # a live proof always asks the linker and clang for versions
            return "tool version probe" in phase_names(report)

        first = run("first run")
        facts = [path for path in cache.rglob("run-tools/*") if path.is_file() and path.name != "ownership.lock" and not path.name.endswith(".tmp")]
        assert proved_live(first), why(first)
        assert rebuilt(first), why(first)
        assert facts, "no run-tools facts file was kept"
        print("facts kept after a live proof: OK")
        # Headers only count where the runtime build context is proved
        # (Linux, and macOS once its loader closure resolves). The legacy
        # whole-program cache makes no header promise, live or kept.
        headers_proved = any("|runtime-context=proven:" in path.read_text(encoding="utf-8", errors="replace") for path in facts)
        if sys.platform.startswith("linux"):
            assert headers_proved, why(first)

        hit = run("second run")
        assert not proved_live(hit), why(hit)
        assert "cache check: toolchain facts" in phase_names(hit), phase_names(hit)
        print("cache hit reuses the facts, no version probes: OK")

        off = run("facts off", {"FREAK_RUN_TOOL_FACTS": "off"})
        assert proved_live(off), why(off)
        # proving live must still reach the same program cache entry
        assert not rebuilt(off), why(off)
        print("FREAK_RUN_TOOL_FACTS=off proves live: OK")

        for path in facts:
            path.write_bytes(path.read_bytes()[:200])
        damaged = run("damaged facts")
        assert proved_live(damaged), why(damaged)
        assert not rebuilt(damaged), why(damaged)
        print("damaged facts are proved again: OK")

        time.sleep(SETTLE_SECONDS)
        settled = run("settled again")
        assert not proved_live(settled), why(settled)
        def settles(label: str, extra: dict = None) -> None:
            # wait out the 2 s guard; the next run keeps facts, the one after uses them
            time.sleep(SETTLE_SECONDS)
            run(label + " (keeps facts)", extra)
            report = run(label, extra)
            assert not proved_live(report), why(report)

        # The PATH case needs clang chosen by a PATH search, which then looks
        # in extra_path first. Left alone, freak may pick an absolute clang
        # (FREAK_CLANG, llvm-mingw) that searches nothing, so this setup names
        # clang bare: on Linux and macOS that selector is resolved through PATH.
        clang = shutil.which("clang", path=env["PATH"])
        if os.name == "nt":
            # Windows launches a bare selector from the working directory
            # only (CreateProcessW gets it as the module name, no PATH walk),
            # so freak never picks clang by a PATH search there.
            print("PATH case skipped: Windows never launches clang by a PATH search")
        elif clang is None:
            print("PATH case skipped: no clang on PATH")
        else:
            by_path = {"FREAK_CLANG": "clang"}
            settles("settled with clang from PATH", by_path)
            # a clang earlier in PATH than the one the facts proved
            (extra_path / "clang").symlink_to(Path(clang).resolve())
            changed = run("PATH entry changed", by_path)
            assert proved_live(changed), why(changed)
            print("a new clang in an earlier PATH folder is proved again: OK")

        if os.name == "nt" or not headers_proved:
            print("header cases skipped: the runtime build context is not proved here")
        else:
            # A header appearing in a search folder before the one it came
            # from would be included instead: prove again.
            settles("settled after PATH change")
            (include_path / "stdio.h").write_text(
                "#if __has_include(<feature/optional.h>)\n#endif\n"
                "#if __has_include /* __has_include */ (<remark/commented.h>)\n#endif\n"
                f'#if __has_include("{root}/abs-feature/optional.h")\n#endif\n'
                "#include <sys/quoting.h>\n"
                "#include <sys/spliced.h>\n"
                "#include <sys/spanning.h>\n"
                "#include_next <stdio.h>\n",
                encoding="utf-8",
            )
            shadowed = run("header shadow")
            assert proved_live(shadowed), why(shadowed)
            print("a header shadowing one the proof used is proved again: OK")

            # A header the proof never read (an __has_include that fell
            # back) leaves no .d line; one appearing on the search list must
            # still prove again.
            settles("settled after header shadow")
            (include_path / "sys" / "freak_tool_facts_new.h").write_text("/* new */\n", encoding="utf-8")
            appeared = run("new header")
            assert proved_live(appeared), why(appeared)
            print("a header appearing on the search list is proved again: OK")

            # The header the shadow tests for, in a subfolder no header the
            # proof read lives in: only the __has_include names it.
            settles("settled after new header")
            (include_path / "feature" / "optional.h").write_text("/* optional */\n", encoding="utf-8")
            optional = run("optional header appeared")
            assert proved_live(optional), why(optional)
            print("a header an __has_include tested for appearing is proved again: OK")

            # A comment between __has_include and its "(" is still one test,
            # even one that names the operator.
            settles("settled after optional header")
            (include_path / "remark" / "commented.h").write_text("/* commented */\n", encoding="utf-8")
            commented = run("commented test's header appeared")
            assert proved_live(commented), why(commented)
            print("a header a commented __has_include tested for appearing is proved again: OK")

            # An absolute name is looked up as itself.
            settles("settled after commented header")
            (root / "abs-feature").mkdir()
            (root / "abs-feature" / "optional.h").write_text("/* absolute */\n", encoding="utf-8")
            absolute = run("absolute optional header appeared")
            assert proved_live(absolute), why(absolute)
            print("a header an absolute __has_include tested for appearing is proved again: OK")
            # A header found outside every search folder keeps no facts by
            # design (nothing proves its folder stays put), so take it away
            # again for the cases below that need settled runs.
            shutil.rmtree(root / "abs-feature")

            # A quoted include looks next to its includer first.
            settles("settled after absolute header")
            (include_path / "sys" / "quoted" / "q.h").write_text("/* nearer */\n", encoding="utf-8")
            nearer = run("quoted include shadowed next to its includer")
            assert proved_live(nearer), why(nearer)
            print("a header shadowing a quoted include next to its includer is proved again: OK")

            # The same for a quoted include continued with backslash-newline.
            settles("settled after nearer quoted header")
            (include_path / "sys" / "continued" / "r.h").write_text("/* nearer, continued */\n", encoding="utf-8")
            continued = run("continued quoted include shadowed next to its includer")
            assert proved_live(continued), why(continued)
            print("a header shadowing a continued quoted include next to its includer is proved again: OK")

            # Splices inside the keywords themselves: #inc\<newline>lude and
            # __has_inc\<newline>lude.
            settles("settled after continued quoted shadow")
            (include_path / "sys" / "spliced" / "s.h").write_text("/* nearer, spliced */\n", encoding="utf-8")
            spliced = run("spliced quoted include shadowed next to its includer")
            assert proved_live(spliced), why(spliced)
            print("a header shadowing a spliced quoted include next to its includer is proved again: OK")
            settles("settled after spliced quoted shadow")
            (include_path / "splicedopt" / "o.h").write_text("/* spliced optional */\n", encoding="utf-8")
            spliced_optional = run("spliced __has_include header appeared")
            assert proved_live(spliced_optional), why(spliced_optional)
            print("a header a spliced __has_include tested for appearing is proved again: OK")

            # A directive whose line starts inside a comment opened earlier.
            settles("settled after spliced optional header")
            (include_path / "sys" / "spanned" / "c.h").write_text("/* nearer, after a comment */\n", encoding="utf-8")
            spanned = run("quoted include after a spanning comment shadowed")
            assert proved_live(spanned), why(spanned)
            print("a header shadowing a quoted include after a spanning comment is proved again: OK")

            # A configured search folder that didn't exist, created with a
            # shadow in it.
            settles("settled after spanned quoted shadow")
            early_path.mkdir()
            (early_path / "stdio.h").write_text("#include_next <stdio.h>\n", encoding="utf-8")
            early = run("missing search folder created")
            assert proved_live(early), why(early)
            print("a missing search folder created with a shadow in it is proved again: OK")

        if sys.platform.startswith("linux"):
            # A library folder reached through a link: a library added to the
            # target changes what the linker finds while the link's own
            # stamp stays put.
            libs = root / "libs"
            libs.mkdir()
            linked = root / "libs-link"
            linked.symlink_to(libs, target_is_directory=True)
            by_link = {"LD_LIBRARY_PATH": str(linked)}
            settles("settled with a linked library folder", by_link)
            (libs / "libfreak_tool_facts.so").write_bytes(b"")
            relinked = run("library added behind a link", by_link)
            assert proved_live(relinked), why(relinked)
            print("a library added behind a linked LD_LIBRARY_PATH folder is proved again: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
