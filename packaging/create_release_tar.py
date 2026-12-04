#!/usr/bin/env python3
"""Write the Linux release TAR with one exact, ordered Hangar alias."""

import argparse
import filecmp
import gzip
from pathlib import Path
import tarfile


COMPILER = 'freak/bin/freak'
HANGAR = 'freak/bin/hangar'


def create(payload: Path, destination: Path) -> None:
    if payload.is_symlink() or payload.name != 'freak' or not payload.is_dir():
        raise ValueError('release payload must be an ordinary freak directory')
    paths = sorted(payload.rglob('*'))
    if any(path.is_symlink() or not (path.is_dir() or path.is_file()) for path in paths):
        raise ValueError('release payload contains a link or special file')
    compiler, hangar = payload.parent / COMPILER, payload.parent / HANGAR
    if not compiler.is_file() or not hangar.is_file() or not filecmp.cmp(compiler, hangar, shallow=False):
        raise ValueError('the compiler and Hangar binaries must have identical bytes')
    if (compiler.stat().st_mode & 0o777) != (hangar.stat().st_mode & 0o777):
        raise ValueError('the compiler and Hangar binaries must have identical permissions')

    with gzip.GzipFile(destination, 'xb', compresslevel=6, mtime=0) as compressed:
        # Ignore filesystem hardlink identities. Only the explicit alias has
        # link semantics, and its target is already an ordinary member.
        with tarfile.open(fileobj=compressed, mode='w', dereference=True) as archive:
            for path in [payload, *paths]:
                if path != hangar:
                    archive.add(path, path.relative_to(payload.parent).as_posix(), recursive=False)
            alias = archive.gettarinfo(str(hangar), HANGAR)
            alias.type, alias.size, alias.linkname = tarfile.LNKTYPE, 0, COMPILER
            archive.addfile(alias)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('payload', type=Path)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    create(args.payload, args.archive)
