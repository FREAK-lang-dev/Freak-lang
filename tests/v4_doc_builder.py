#!/usr/bin/env python3
"""A stand-in for the freak-v4 launcher when tests/v4_doc.py runs
`freak-doc --test` from a checkout (release archives ship the launcher).

    python tests/v4_doc_builder.py build <source.fk> --output=<program> [--opt=N]

Builds with src/compiler/v4/tools/build_v4.py, which the V4 CI lanes use, and
exits with its status.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] != "build":
        print("usage: v4_doc_builder.py build <source.fk> --output=<program> [--opt=N]")
        return 2
    source = argv[1]
    output = ""
    for arg in argv[2:]:
        if arg.startswith("--output="):
            output = arg[len("--output="):]
        elif not arg.startswith("--opt="):
            print(f"v4_doc_builder.py: unexpected argument {arg}")
            return 2
    if not output:
        print("v4_doc_builder.py: --output=<program> is required")
        return 2
    return subprocess.run([sys.executable, str(ROOT / "src" / "compiler" / "v4" / "tools" / "build_v4.py"),
                           source, "-o", output], cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
