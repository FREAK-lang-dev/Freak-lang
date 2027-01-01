"""Build the native FREAK graph tool and refresh its shared local index."""
from __future__ import annotations

from contextlib import contextmanager
import filecmp
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

import adapters
import units

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
V4 = ROOT / "src/compiler/v4"
OUTPUT = ROOT / "build/code_graph"
GRAPH = OUTPUT / "graph.txt"


def build() -> tuple[Path, dict[str, Path]]:
    import baseline
    import frontends

    # Stamp the sources the tools are built from, even if an edit lands later.
    indexer = baseline.indexer_digest()
    clang = shutil.which("clang")
    if not clang:
        raise SystemExit("clang is required")
    lexer = "src/compiler/v4/crates/freak_lex/src/lib.fk"
    crates = [ROOT / path for path in frontends.CRATES[:frontends.CRATES.index(lexer) + 1]]
    entry = HERE / "server.fk"
    sources = [*crates, HERE / "index.fk", HERE / "query.fk", HERE / "impact.fk", entry]
    source = "\n".join(p.read_text(encoding="utf-8") for p in sources)
    binary = frontends.compile_tool(clang, entry, "freak-graph", source, opt=2)
    workers = {"v35": frontends.build_v35(clang), "v4": frontends.build_v4(clang)}
    return install(OUTPUT, binary, workers, indexer)


def install(output, binary, workers, indexer=None):
    # The installed copy of this file has no baseline.py beside it.
    import baseline

    # Codex starts a copy made at build time. Never compile or import the
    # working tree's compiler or Python sources during a watched refresh.
    output.mkdir(parents=True, exist_ok=True)
    scripts = [HERE / name for name in ("watch.py", "build.py", "units.py", "adapters.py", "requirements.txt")]
    binaries = [binary, *workers.values()]
    identities = [path.with_suffix(".identity") for path in binaries]
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        for source in [*binaries, *identities, *scripts]:
            target = output / source.name
            if target.is_file() and filecmp.cmp(source, target, shallow=False):
                continue
            staged = Path(tmp) / source.name
            shutil.copy2(source, staged)
            staged.replace(target)
    # Published with the tools, so a checkout can tell whether they match it.
    (output / baseline.INDEXER).write_text((indexer or baseline.indexer_digest()) + "\n", encoding="ascii")
    return output / binary.name, {key: output / worker.name for key, worker in workers.items()}


def tracked(root):
    patterns = ["*.fk", "*.py", "*.c", "*.h", "*.inc", "hangar.toml", "*/hangar.toml",
                "std/std.toml", units.CLI_MANIFEST, units.CRATE_MANIFEST]
    names = subprocess.check_output(["git", "ls-files", "-z", "--", *patterns], cwd=root,
                                    stdin=subprocess.DEVNULL)
    return [name for name in names.split(b"\0") if name]


@contextmanager
def staging_path(graph, watched):
    if watched:
        # Only the elected watcher uses this path. Recover space if a client
        # forcibly killed its process in the middle of the previous refresh.
        pending = graph.with_suffix(".pending")
        pending.unlink(missing_ok=True)
        try:
            yield pending
        finally:
            pending.unlink(missing_ok=True)
    else:
        with tempfile.TemporaryDirectory(dir=graph.parent) as tmp:
            yield Path(tmp) / graph.name


def refresh(binary: Path, root: Path, graph: Path, workers: dict[str, Path], *,
            publish=None, stop=None, counts=None) -> tuple[int, int]:
    # The binary includes the lexer. Invalidate every record when it changes.
    digest = hashlib.sha256(units.worker_key(binary))
    for dependency in ("adapters.py", "requirements.txt"):
        digest.update((HERE / dependency).read_bytes())
    header = b"graph-v2|" + digest.hexdigest().encode() + b"\n"
    cached = {}
    if graph.exists():
        with graph.open("rb") as old:
            if old.readline() == header:
                rows = None
                for line in old:
                    if line == b"end\n":
                        break
                    if line == b"resolved\n":
                        rows = None
                    if line.startswith(b"file|"):
                        rows = cached[line] = []
                    elif rows is not None:
                        rows.append(line)
                else:
                    # Even a clean row boundary can truncate a file section.
                    cached.clear()

    root = root.resolve()
    files = {}
    count = changed = 0
    with staging_path(graph, stop is not None) as temp:
        with temp.open("xb") as out:
            out.write(header)
            for name in tracked(root):
                if stop and stop.is_set():
                    return count, changed
                path = root / name.decode("utf-8")
                if path.resolve() != path or not path.is_file():
                    continue
                if any(c in name for c in b"\r\n\t|"):
                    raise ValueError(f"unsupported path {name!r}")
                source = path.read_bytes()
                if path.suffix in (".fk", ".toml", ".manifest"):
                    files[name.decode()] = source
                if path.suffix in (".toml", ".manifest"):
                    continue
                key = b"file|" + hashlib.sha256(source).hexdigest().encode() + b"|" + name + b"\n"
                out.write(key)
                count += 1
                if key in cached:
                    out.writelines(cached[key])
                    continue
                if path.suffix == ".fk":
                    records = subprocess.check_output([binary, "index", str(len(source))], input=source)
                else:
                    records = adapters.records(source, path.suffix == ".py")
                out.write(records)
                changed += 1
            units.write_graph(files, workers, graph, out, stop, counts)
            out.write(b"end\n")
        if stop and stop.is_set():
            return count, changed
        if not graph.is_file() or not filecmp.cmp(temp, graph, shallow=False):
            if publish is None or publish(temp):
                temp.replace(graph)
    return count, changed


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-cache", action="store_true",
                        help="try a verified GitHub Actions baseline on first build")
    parser.add_argument("--prebuilt", type=Path, metavar="FOLDER",
                        help="install tools downloaded by ensure.py, and fail instead of indexing from scratch")
    args = parser.parse_args()
    import baseline
    if args.prebuilt:
        # The sources may have been edited while the dependencies installed.
        indexer = (args.prebuilt / baseline.INDEXER).read_text(encoding="ascii").strip()
        if indexer != baseline.indexer_digest():
            raise SystemExit("The indexer changed during setup")
        binary, v35, v4 = (args.prebuilt / name for name in baseline.BINARIES)
        executable, workers = install(OUTPUT, binary, {"v35": v35, "v4": v4}, indexer)
    else:
        executable, workers = build()
    counts = {}
    restored = None
    if args.download_cache or args.prebuilt:
        restored = baseline.restore(executable, ROOT, GRAPH, workers, refresh, counts)
    if args.prebuilt and restored is None:
        raise SystemExit("The published graph could not be restored")
    total, rebuilt = restored or refresh(executable, ROOT, GRAPH, workers, counts=counts)
    print(f"{counts['checked']} compiler units checked, {counts['reused']} reused")
    print(f"{total} files ({rebuilt} lexical scans, {total - rebuilt} lexical records reused)")
    print(f"{executable} serve {GRAPH}")
    print(f"Auto-refresh launcher: {OUTPUT / 'watch.py'}")
