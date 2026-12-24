"""The previous V4: the compiler inside the last pinned FREAK release.

Rust builds each Rust with the release before it. This is the same step for
V4: previous-v4.lock names one published release and the SHA-256 of its
archive per host. fetch() downloads that archive, refuses it unless the hash
matches, and unpacks only its v4/ folder (engine, runtime sources and the
prebuilt runtime objects). No V3.5 or Python compiler takes part.

The engine's module calls the runtime of its own release, so link_command()
links it with the objects from the same archive, never with this checkout's
runtime.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tarfile
import urllib.request
import zipfile

import check_v4 as checks

LOCK = checks.V4_ROOT / "previous-v4.lock"
LOCK_HEADER = "FREAK-V4-PREVIOUS-LOCK-1"
# Release archives hold one top folder, freak/, with the V4 bundle in v4/.
BUNDLE_PREFIX = ("freak", "v4")
EXE = ".exe" if sys.platform.startswith("win") else ""


@dataclass(frozen=True)
class Lock:
    release: str
    url: str
    assets: dict[str, tuple[str, str]]


@dataclass(frozen=True)
class PreviousV4:
    release: str
    engine: Path
    objects: tuple[Path, ...]


def parse_lock(text: str) -> Lock:
    lines = text.splitlines()
    if not lines or lines[0] != LOCK_HEADER:
        raise RuntimeError(f"previous-v4.lock must start with {LOCK_HEADER}")
    single: dict[str, str] = {}
    assets: dict[str, tuple[str, str]] = {}
    for line in lines[1:]:
        fields = line.split()
        if not fields or line.startswith("#"):
            continue
        if fields[0] in ("release", "url") and len(fields) == 2 and fields[0] not in single:
            single[fields[0]] = fields[1]
        elif (fields[0] == "asset" and len(fields) == 4 and fields[1] not in assets
              and re.fullmatch(r"[0-9a-f]{64}", fields[3])):
            assets[fields[1]] = (fields[2], fields[3])
        else:
            raise RuntimeError(f"previous-v4.lock: bad line: {line}")
    if set(single) != {"release", "url"} or not assets:
        raise RuntimeError("previous-v4.lock needs a release, a url and at least one asset")
    return Lock(single["release"], single["url"], assets)


def bundle_path(name: str) -> PurePosixPath | None:
    """Where an archive member goes inside the bundle; None for the rest of the release."""
    parts = PurePosixPath(name.replace("\\", "/")).parts
    if ".." in parts or name.startswith("/"):
        raise RuntimeError(f"unsafe path in release archive: {name}")
    if parts[:2] != BUNDLE_PREFIX or len(parts) == 2:
        return None
    return PurePosixPath(*parts[2:])


def unpack_bundle(archive: Path, destination: Path) -> None:
    def write(relative: PurePosixPath, data) -> None:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with data, target.open("wb") as out:
            shutil.copyfileobj(data, out, 1 << 20)

    # Regular files only: links and devices in an archive are never followed.
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as bundle:
            for info in bundle.infolist():
                relative = bundle_path(info.filename)
                if relative is not None and not info.is_dir():
                    write(relative, bundle.open(info))
        return
    with tarfile.open(archive, "r:*") as bundle:
        for member in bundle:
            relative = bundle_path(member.name)
            if relative is not None and member.isfile():
                write(relative, bundle.extractfile(member))


def sha256_file(path: Path) -> str:
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def fetch(target: str, work: Path) -> PreviousV4:
    """The pinned release's V4 for this host, downloaded and checked once."""
    lock = parse_lock(LOCK.read_text(encoding="utf-8"))
    if target not in lock.assets:
        raise RuntimeError(f"previous-v4.lock pins no {lock.release} archive for {target}")
    asset, expected = lock.assets[target]
    work.mkdir(parents=True, exist_ok=True)
    archive = work / f"{lock.release}-{asset}"
    if not archive.is_file() or sha256_file(archive) != expected:
        source = lock.url.format(release=lock.release, asset=asset)
        print(f"downloading {source}", flush=True)
        partial = archive.with_name(archive.name + ".part")
        with urllib.request.urlopen(source, timeout=300) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out, 1 << 20)
        actual = sha256_file(partial)
        if actual != expected:
            partial.unlink()
            raise RuntimeError(f"checksum mismatch for {asset} of {lock.release}: "
                               f"expected {expected}, got {actual}")
        partial.replace(archive)
    # Unpacked again on every run, so what runs is always what was hashed.
    bundle = work / "bundle"
    if bundle.exists():
        shutil.rmtree(bundle)
    unpack_bundle(archive, bundle)
    engine = bundle / f"freak-v4-engine{EXE}"
    objects = tuple(sorted((bundle / "runtime" / "objects").glob("*.o")))
    if not engine.is_file() or not objects:
        raise RuntimeError(f"{asset} of {lock.release} has no V4 engine or runtime objects")
    engine.chmod(0o755)
    return PreviousV4(lock.release, engine, objects)


def link_command(clang: str, previous: PreviousV4, module: Path, output: Path, opt: int) -> list[str]:
    return [clang, "-w", f"-O{opt}", str(module), *(str(path) for path in previous.objects),
            "-o", str(output), *checks.runtime_platform_final_link_args()]
