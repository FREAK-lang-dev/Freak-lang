"""Answer one code graph question from the command line.

Works in any session without MCP registration or a restart. A checkout with no
graph copies one from another worktree of the same repository, or downloads the
one main publishes. If neither works, the first build starts in the background
and a text search answers until it is ready.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
from subprocess import Popen
import sys
import time

import ensure
from watch import acquire

# Modes that follow calls. Resolved edges are the useful default for these,
# because by-name candidates mix every declaration that shares the name.
CALL_MODES = ("callers", "callees", "impact")
MODES = ("definition", "find", "outline", *CALL_MODES, "coverage", "stats")
# The server's own page size and maximum. Change them together with server.fk.
DEFAULT_ROWS = 10
MAX_ROWS = 30
# Checked-in bootstrap copies repeat the compiler's declarations.
GENERATED = (":(exclude)build/", ":(exclude)self_hosted/")
DECLARATION = r"^[[:space:]]*(launch )?(task|shape|doctrine|route|impl|def|class) "
# What the server answers when no compiler record has the name.
NO_TARGET = "No compiler target."
# How long a question waits for the graph to download and refresh before it
# falls back to text search. That normally takes 10 seconds, or about 35 if the
# branch changes the standard library. Keep it well under the two minutes that
# agent shells allow a command.
DOWNLOAD_WAIT_SECONDS = 60
SEARCHED = ("*.fk", "*.py", "*.c", "*.h", "*.inc")


def interpreter(output):
    return output / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def other_graphs():
    listing = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=ensure.ROOT,
                             capture_output=True, text=True, encoding="utf-8")
    roots = [Path(line[9:]) for line in listing.stdout.splitlines() if line.startswith("worktree ")]
    return [root / "build/code_graph" for root in roots if root.resolve() != ensure.ROOT]


def same_indexer(donor):
    # Installations from before the stamp existed are still worth copying.
    stamp = donor / ensure.baseline.INDEXER
    return not stamp.is_file() or stamp.read_text(encoding="ascii").strip() == ensure.baseline.indexer_digest()


def seed(donor, output):
    # Everything here is keyed by content, so the refresh that follows keeps
    # only what matches this checkout. graph.txt marks a complete graph, so it
    # has to appear last. The donor's virtual environment is used in place.
    skipped = shutil.ignore_patterns("venv", "__pycache__", "*.lock", "*.log", "*.pending", "tmp*", "graph.txt")
    shutil.copytree(donor, output, ignore=skipped, dirs_exist_ok=True)
    staged = output / "graph.seed"
    shutil.copy2(donor / "graph.txt", staged)
    staged.replace(output / "graph.txt")


def ready():
    """Return the Python that can refresh this checkout's graph, or None."""
    output = ensure.OUTPUT
    graphs = [output, *other_graphs()]
    python = next((interpreter(path) for path in graphs if interpreter(path).is_file()), None)
    if python and not (output / "graph.txt").is_file():
        donors = [path for path in graphs[1:] if (path / "graph.txt").is_file() and same_indexer(path)]
        if donors:
            seed(max(donors, key=lambda path: (path / "graph.txt").stat().st_mtime), output)
    return python if (output / "graph.txt").is_file() else None


def set_up():
    """Start setup unless it is running, and wait for it only while it may be downloading.

    Setup is its own process, so it goes on if this question stops waiting.
    Return the Python that can refresh the graph, or None.
    """
    ensure.OUTPUT.mkdir(parents=True, exist_ok=True)
    setup = None
    lock = ensure.OUTPUT / "setup.lock"
    compiling = ensure.OUTPUT / ensure.COMPILING
    deadline = time.monotonic() + DOWNLOAD_WAIT_SECONDS
    while True:
        stopped = setup is not None and setup.poll() is not None
        # The lock is also free for a moment while another question starts
        # setup. Starting a second one is harmless: it waits for the first.
        idle = setup is None and claim(lock, compiling)
        # Check after the lock, because setup may just have finished.
        if python := ready():
            return python
        if idle:
            setup = start_setup()
        if (stopped or compiling.exists() or not ensure.baseline.tools_available()
                or time.monotonic() >= deadline):
            return None
        time.sleep(0.2)


def start_setup():
    options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
               if os.name == "nt" else {"start_new_session": True})
    with (ensure.OUTPUT / "setup.log").open("ab") as out:
        return Popen([sys.executable, "-u", ensure.HERE / "ensure.py", "local"], cwd=ensure.ROOT,
                     stdin=subprocess.DEVNULL, stdout=out, stderr=out, **options)


def claim(path, compiling):
    """Return whether no setup is running, clearing the marker of one that was killed."""
    with path.open("a+b") as lock:
        if not acquire(lock):
            return False
        compiling.unlink(missing_ok=True)
        return True


def text_search(arguments):
    name = arguments.get("name", "").rsplit("::", 1)[-1]
    limit = arguments["limit"]
    if arguments["mode"] == "outline":
        pattern = ["-E", "-e", DECLARATION]
    elif name:
        pattern = ["-F", "-e", name] if arguments["mode"] == "find" else ["-w", "-F", "-e", name]
    else:
        return "No text search for this question."
    # A bare * also matches / in a Git pathspec, so this is a prefix filter.
    prefix = arguments.get("path", "")
    paths = [prefix] if (ensure.ROOT / prefix).is_file() else [f"{prefix}*{glob[1:]}" for glob in SEARCHED]
    result = subprocess.run(["git", "grep", "-n", *pattern, "--", *paths, *GENERATED], cwd=ensure.ROOT,
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = result.stdout.splitlines()
    return "\n".join([f"{len(lines)} text matches", *(line[:200] for line in lines[:limit])])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("name", nargs="?", help="declaration name, or the path for outline and coverage")
    parser.add_argument("--path", help="repo-relative path prefix")
    parser.add_argument("--compiler", choices=("v35", "v4", "none"),
                        help="default: v35 for callers, callees and impact, otherwise none")
    parser.add_argument("--depth", type=int)
    parser.add_argument("--limit", type=int, choices=range(1, MAX_ROWS + 1), default=DEFAULT_ROWS, metavar=f"1-{MAX_ROWS}")
    parser.add_argument("--offset", type=int)
    args = parser.parse_args()
    if args.mode in ("outline", "coverage") and args.name and not args.path:
        args.path, args.name = args.name, None
    compiler = args.compiler or ("v35" if args.mode in CALL_MODES else "none")
    values = {"mode": args.mode, "name": args.name, "path": args.path, "depth": args.depth,
              "compiler": None if compiler == "none" else compiler, "limit": args.limit, "offset": args.offset}
    arguments = {key: value for key, value in values.items() if value is not None}

    python = ready() or set_up()
    if not python:
        log = ensure.OUTPUT / "setup.log"
        print(f"The code graph is being built (a few minutes, log: {log}). Text search until then:")
        print(text_search(arguments))
        return 0
    refresh = subprocess.run([python, "-E", "-s", ensure.HERE / "watch.py", "--refresh"], cwd=ensure.ROOT,
                             stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if refresh.returncode:
        print("Refresh failed. Results may be stale:", refresh.stderr.decode(errors="replace")[-500:], file=sys.stderr)
    # One question needs no watcher, so ask the native server directly.
    server = [str(ensure.OUTPUT / ("freak-graph.exe" if os.name == "nt" else "freak-graph")),
              "serve", str(ensure.OUTPUT / "graph.txt")]
    answer = ensure.query(server, arguments)
    if answer.startswith(NO_TARGET) and not args.compiler and args.mode in ("callers", "callees"):
        # Python, C and unchecked FREAK files have by-name records only.
        del arguments["compiler"]
        answer = "No compiler-checked match. By name:\n" + ensure.query(server, arguments)
    print(answer)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"freak_graph: {error}")
