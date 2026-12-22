"""The Hangar package graph of a build_v4.py build.

`freak build --v4` prepares the graph with V3.5's own code
(src/cli/package_sources.fk) and hands the compiler its snapshot. This
developer route never fetches, installs or writes package state: it accepts
only what `hangar install` or `hangar update` left in the project, as V3.5's `freak build
--locked --offline` would, and passes hangar.lock itself as the snapshot.

For the project that encloses the source:

- no hangar.toml, or a hangar.lock whose packages are all local: nothing to
  verify. The compiler reads path dependencies from their manifests and
  refuses a Git or registry dependency by name.
- a hangar.lock with Git or registry packages: the root and local manifests
  must be the ones it locked, and every file it lists for a store package
  must be in .freak/store/<tree sha256>/ with the locked bytes.

The lock must also be one this checkout's Hangar prepared (V3.5 keeps every
graph it verified as .freak/graphs/<sha256 of the lock>.lock), which stands
in for the manifest checks V3.5 repeats and this file does not.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import stat

# V3.5's lock schema and profile (src/cli/package_lock.fk package_lock_validate).
LOCK_SCHEMA = 2
LOCK_PROFILE = "source-only-v2"
# V3.5's canonical input tree (src/cli/package_inputs.fk): this header, the
# record count, then per file its path, kind 1, mode 0 and bytes.
TREE_HEADER = b"FREAK-source-input-tree-v2\n"


class PackageGraphError(RuntimeError):
    def __init__(self, message: str):
        super().__init__("V4 package error: " + message)


def enclosing_project(source: Path) -> Path | None:
    """The nearest directory with a hangar.toml, as V3.5 walks up for it."""
    for directory in source.resolve().parents:
        if (directory / "hangar.toml").is_file():
            return directory
    return None


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tree_sha256(files: list[tuple[str, bytes]]) -> str:
    """V3.5's identity of a package's declared inputs, in lock order."""
    def number(value: int) -> bytes:
        return value.to_bytes(8, "big", signed=True)
    parts = [TREE_HEADER, number(len(files))]
    for path, data in files:
        name = path.encode("utf-8")
        parts += [number(len(name)), name, number(1), number(0), number(len(data)), data]
    return sha256(b"".join(parts))


def read_input(root: Path, relative: str) -> bytes:
    """An ordinary file reached through no symlink, as V3.5 opens inputs."""
    current = root
    for part in ("", *relative.split("/")):
        current = current / part
        try:
            mode = os.lstat(current).st_mode
        except OSError as exc:
            raise PackageGraphError(f"immutable source input is missing: {relative}: {exc.strerror}") from exc
        if stat.S_ISLNK(mode):
            raise PackageGraphError(f"immutable source input is unsafe: {relative} is reached through a symlink")
    if not stat.S_ISREG(mode):
        raise PackageGraphError(f"immutable source input is unsafe: {relative} is not an ordinary file")
    return current.read_bytes()


def records(lock: dict, kind: str, count_key: str) -> list[dict]:
    table = lock.get(kind, {})
    count = lock["lock"][count_key]
    if sorted(table, key=int) != [str(index) for index in range(count)]:
        raise KeyError(count_key)
    return [table[str(index)] for index in range(count)]


def verify_lock(project: Path, content: bytes) -> bool:
    """Whether the lock has packages of Hangar's store, all verified; raises
    PackageGraphError in V3.5's words when one does not match."""
    import tomllib
    try:
        lock = tomllib.loads(content.decode("utf-8"))
        if lock["lock"]["schema"] != LOCK_SCHEMA or lock["lock"]["profile"] != LOCK_PROFILE:
            raise KeyError("lock.schema")
        nodes = records(lock, "node", "node_count")
        files = records(lock, "file", "file_count")
        root_origin = nodes[0]["origin"]
    except (UnicodeDecodeError, tomllib.TOMLDecodeError, KeyError, ValueError, TypeError, IndexError) as exc:
        raise PackageGraphError("invalid or legacy hangar.lock; explicitly regenerate with hangar update") from exc
    if all(node["kind"] == "local" for node in nodes):
        return False
    if not (project / ".freak" / "graphs" / (sha256(content) + ".lock")).is_file():
        raise PackageGraphError("hangar.lock was not prepared in this checkout; run hangar install or hangar update")
    for index, node in enumerate(nodes):
        if node["kind"] == "local":
            # Lock origins are absolute; a moved project keeps its shape.
            root = project / os.path.relpath(node["origin"], root_origin)
            try:
                manifest = (root / node["manifest_file"]).read_bytes()
            except OSError as exc:
                raise PackageGraphError(f"cannot open local package {node['name']}: {exc.strerror}") from exc
            if sha256(manifest) != node["manifest_sha256"]:
                if index == 0:
                    raise PackageGraphError("locked root manifest fingerprint changed; run hangar update explicitly")
                raise PackageGraphError(f"locked package identity or manifest changed: {node['name']}")
            continue
        store = project / ".freak" / "store" / node["tree_sha256"]
        if not store.is_dir():
            raise PackageGraphError(f"offline cache miss for {node['name']} {node['version']}; run hangar install or hangar update")
        inputs = []
        for record in files:
            if record["node"] == index:
                data = read_input(store, record["path"])
                if len(data) != record["length"] or sha256(data) != record["sha256"]:
                    raise PackageGraphError(f"immutable source input digest changed: {record['path']} of {node['name']}")
                inputs.append((record["path"], data))
        if tree_sha256(inputs) != node["tree_sha256"]:
            raise PackageGraphError(f"package inputs disagree with locked canonical integrity: {node['name']}")
    return True


def compiler_arguments(source: Path) -> list[str]:
    """The compiler's graph= and project= arguments for this source ([] when
    it needs none), after verifying what they name."""
    project = enclosing_project(source)
    if project is None:
        return []
    lock = project / "hangar.lock"
    try:
        content = lock.read_bytes()
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise PackageGraphError(f"cannot read hangar.lock: {exc.strerror}") from exc
    if not verify_lock(project, content):
        return []
    return [f"graph={lock}", f"project={project}"]
