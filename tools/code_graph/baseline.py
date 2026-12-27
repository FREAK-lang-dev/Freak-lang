"""Restore graph data and native tools only from the canonical repository's successful main builds."""
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

# Never infer the publisher from a checkout remote or accept pull-request runs.
REPOSITORY = "FREAK-lang-dev/Freak-lang"
WORKFLOW = "code-graph.yml"
ARTIFACT = "freak-graph-v2"  # Bump with the snapshot format or archive layout.
BRANCH = "main"
# The published native tools and the file naming the indexer they were built
# from. Keep the artifact name, its platform and this list in sync with
# code-graph.yml. Bump the version with the list.
TOOLS_ARTIFACT = "freak-graph-tools-v1-linux-x86_64"
TOOLS_PLATFORM = ("Linux", "x86_64")
INDEXER = "indexer.sha256"
BINARIES = ("freak-graph", "graph-v35", "graph-v4")
TOOLS = (*BINARIES, *(name + ".identity" for name in BINARIES), INDEXER)
HERE = Path(__file__).resolve().parent
# Bound a best-effort network operation and extraction. The full data set is
# currently about 35 MiB across fewer than 2,000 files, compressed to a few MiB.
API_TIMEOUT = 15
DOWNLOAD_TIMEOUT = 60
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_DATA_BYTES = 256 * 1024 * 1024
MAX_ENTRIES = 10000


def api(endpoint, output=None):
    command = ["gh", "api", "--hostname", "github.com", f"repos/{REPOSITORY}/actions/{endpoint}"]
    with subprocess.Popen(command, env={**os.environ, "GH_PROMPT_DISABLED": "1"},
                          stdin=subprocess.DEVNULL, stdout=output or subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as process:
        try:
            data, _ = process.communicate(timeout=DOWNLOAD_TIMEOUT if output else API_TIMEOUT)
        except subprocess.TimeoutExpired:
            process.kill()
            raise
        if process.returncode:
            raise RuntimeError("GitHub Actions unavailable or gh lacks Actions read access")
    return json.loads(data) if output is None else None


def latest(name=ARTIFACT):
    runs = api(f"workflows/{WORKFLOW}/runs?branch={BRANCH}&status=success")["workflow_runs"]
    for run in runs:
        if (run["event"] not in ("push", "schedule", "workflow_dispatch")
                or run["head_branch"] != BRANCH or run["conclusion"] != "success"
                or run["path"] != f".github/workflows/{WORKFLOW}"
                or run["head_repository"]["full_name"] != REPOSITORY
                or run["repository"]["full_name"] != REPOSITORY):
            continue
        artifacts = api(f"runs/{int(run['id'])}/artifacts")["artifacts"]
        for item in artifacts:
            if (item["name"] == name and not item["expired"]
                    and item["workflow_run"]["id"] == run["id"]
                    and item["workflow_run"]["head_sha"] == run["head_sha"]
                    and 0 < item["size_in_bytes"] <= MAX_ARCHIVE_BYTES
                    and re.fullmatch(r"sha256:[0-9a-f]{64}", item["digest"] or "")):
                return item
        # The newest successful publisher has no usable data. Avoid walking
        # expired history, which could delay an otherwise local build.
        break
    raise RuntimeError("no compatible main artifact")


def verify(archive, item):
    if archive.stat().st_size != item["size_in_bytes"] or archive.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("unexpected archive size")
    with archive.open("rb") as source:
        if "sha256:" + hashlib.file_digest(source, "sha256").hexdigest() != item["digest"]:
            raise ValueError("artifact digest mismatch")


def indexer_digest():
    """Identify the indexer sources, so older or edited ones build their own tools."""
    digest = hashlib.sha256()
    for path in sorted([*HERE.glob("*.fk"), HERE / "frontends.py"]):
        source = path.read_bytes()
        digest.update(f"{path.name}|{len(source)}\n".encode() + source)
    return digest.hexdigest()


def available():
    return os.environ.get("FREAK_GRAPH_OFFLINE") != "1" and shutil.which("gh") is not None


def fetch_tools(folder):
    """Download the native tools main built from this checkout's indexer sources.

    They run on this machine, so they get the same publisher and digest checks
    as the graph data and nothing beyond the listed files is written.
    """
    if (platform.system(), platform.machine()) != TOOLS_PLATFORM:
        raise RuntimeError("no published tools for this platform")
    item = latest(TOOLS_ARTIFACT)
    archive = folder / "tools.zip"
    with archive.open("wb") as output:
        api(f"artifacts/{int(item['id'])}/zip", output)
    verify(archive, item)
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        if (sorted(entry.filename for entry in entries) != sorted(TOOLS)
                or sum(entry.file_size for entry in entries) > MAX_DATA_BYTES
                or any(stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG) for entry in entries)):
            raise ValueError("unexpected tools archive")
        if source.read(INDEXER).decode("ascii").strip() != indexer_digest():
            raise RuntimeError("published tools come from another version of the indexer")
        for name in TOOLS:
            (folder / name).write_bytes(source.read(name))
    for name in BINARIES:
        # Artifact ZIPs do not keep the executable bit.
        (folder / name).chmod(0o755)


def unpack(archive, item, folder):
    verify(archive, item)
    # Do not extract arbitrary paths, links, scripts, identities or executables.
    graph = folder / "graph.txt"
    (folder / "units").mkdir()
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_DATA_BYTES:
            raise ValueError("oversized snapshot")
        for entry in entries:
            name = entry.filename
            if name == "units/" and entry.is_dir():
                continue
            if (name != "graph.txt" and not re.fullmatch(r"units/[0-9a-f]{64}", name)
                    or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise ValueError("unexpected archive member")
            with source.open(entry) as src, (folder / name).open("xb") as dest:
                shutil.copyfileobj(src, dest)
    with graph.open("rb") as source:
        if not re.fullmatch(rb"graph-v2\|[a-f0-9]{64}\n", source.readline(128)):
            raise ValueError("invalid graph header")
        source.seek(-len(b"\nend\n"), os.SEEK_END)
        if source.read() != b"\nend\n":
            raise ValueError("incomplete graph")
    return graph


def restore(binary, root, graph, workers, refresh, counts):
    """Stage, reconcile, then publish. On any failure keep the local path usable."""
    if graph.exists() or not available():
        return None
    try:
        item = latest()
        with tempfile.TemporaryDirectory(dir=graph.parent) as tmp:
            folder = Path(tmp)
            archive = folder / "baseline.zip"
            supplied = os.environ.get("FREAK_GRAPH_ARCHIVE")
            with archive.open("wb") as output:
                if supplied:
                    # For clients that fetch the ZIP via the GitHub connector.
                    # Verify this private copy against the same live metadata.
                    with Path(supplied).open("rb") as source:
                        output.write(source.read(item["size_in_bytes"] + 1))
                else:
                    api(f"artifacts/{int(item['id'])}/zip", output)
            candidate = unpack(archive, item, folder)
            # Local paths and hashes always win, even on an exact HEAD match.
            result = refresh(binary, root, candidate, workers, counts=counts)
            subprocess.run([binary, "serve", candidate], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, check=True, timeout=DOWNLOAD_TIMEOUT)
            cache = graph.parent / "units"
            cache.mkdir(exist_ok=True)
            for record in (folder / "units").iterdir():
                record.replace(cache / record.name)
            candidate.replace(graph)
        print(f"Restored {ARTIFACT} from {item['workflow_run']['head_sha']}")
        return result
    except Exception as exc:
        # Optional acceleration must never prevent offline or first-time use.
        print(f"Graph baseline unavailable ({exc}). Indexing locally.", file=sys.stderr)
        return None
