"""Build freak-doc, the Maverick (V4) documentation generator (`freak doc`).

The tool is the V4 crates plus tools/freak_doc.fk, compiled to C by the
native V3.5 compiler like every other V4 tool (see v35_seed.py). The
stylesheet and search script in tools/doc_assets/ are embedded as string
constants, so the binary is self-contained.

    python src/compiler/v4/tools/build_doc.py -o build/freak-doc
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import check_v4 as checks
import v35_seed

sys.path.insert(0, str(checks.ROOT / "tools"))
from release_version import read_version

TOOL = checks.V4_ROOT / "tools" / "freak_doc.fk"
ASSETS = checks.V4_ROOT / "tools" / "doc_assets"
# Asset file -> the FREAK constant freak_doc.fk reads it from.
EMBEDDED_ASSETS = (
    ("style.css", "fdoc_style_css"),
    ("search.js", "fdoc_search_js"),
)


def freak_string(text: str) -> str:
    """A V3.5 string literal holding text exactly.

    Braces are escaped because V3.5 reads {name} inside a string as
    interpolation."""
    escaped = (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
        .replace("{", "\\{")
        .replace("}", "\\}")
    )
    return f'"{escaped}"'


def tool_prelude() -> str:
    # The release version is part of the tool's cache key, so a version
    # bump rebuilds it, like freak-lsp.
    lines = [f'pilot fdoc_release_version = "{read_version()}"']
    for name, constant in EMBEDDED_ASSETS:
        text = (ASSETS / name).read_text(encoding="utf-8")
        lines.append(f"pilot {constant} = {freak_string(text)}")
    return "\n".join(lines) + "\n"


def default_output() -> Path:
    suffix = ".exe" if sys.platform.startswith("win") else ""
    return checks.ROOT / "build" / f"freak-doc{suffix}"


def build(clang: str, output: Path, opt: int) -> None:
    source = tool_prelude() + v35_seed.tool_source(TOOL)
    built = v35_seed.build_tool(clang, TOOL, "freak-doc", opt=opt, source=source)
    output.parent.mkdir(parents=True, exist_ok=True)
    if built.resolve() != output.resolve():
        shutil.copy2(built, output)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-o", "--output", type=Path, default=None)
    parser.add_argument("--opt", type=int, choices=(0, 1, 2, 3), default=2,
                        help="C optimization level for the tool (default: 2)")
    args = parser.parse_args()
    clang = shutil.which("clang")
    if clang is None:
        parser.error("clang is required")
    output = args.output or default_output()
    try:
        build(clang, output, args.opt)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"built {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
