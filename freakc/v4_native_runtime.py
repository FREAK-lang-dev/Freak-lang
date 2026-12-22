"""Read the closed native V4 runtime inventory used by bootstrap and packaging."""
from pathlib import Path, PurePosixPath

MANIFEST_PATH = Path(__file__).resolve().parents[1] / "src/compiler/v4/native-runtime.manifest"

# tls_source/tls_file rows are the std::tls units and what they include:
# shipped with every snapshot, linked only into std::tls programs. ui_source/
# ui_file rows are std::ui's, linked only into Windows programs that draw.
ROLES = frozenset({"source", "header", "asset", "marker", "tls_source", "tls_file",
                   "ui_source", "ui_file"})

def read_inventory(path: Path = MANIFEST_PATH) -> tuple[tuple[str, str], ...]:
    rows = []
    seen = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw or raw.startswith("#"):
            continue
        fields = raw.split(" ")
        if len(fields) != 2 or fields[0] not in ROLES:
            raise ValueError("invalid native runtime inventory record")
        role, name = fields
        components = name.split("/")
        if (not name.isascii() or "\\" in name or ":" in name or
                PurePosixPath(name).is_absolute() or
                any(part in {"", ".", ".."} for part in components) or name.casefold() in seen):
            raise ValueError("unsafe or duplicate native runtime inventory path")
        if role in {"source", "tls_source", "ui_source"} and not name.endswith(".c"):
            raise ValueError("native runtime source must be C")
        seen.add(name.casefold())
        rows.append((role, name))
    if not rows or not any(role == "source" for role, _ in rows):
        raise ValueError("empty native runtime inventory")
    return tuple(rows)

RUNTIME_INVENTORY = read_inventory()
SOURCE_NAMES = tuple(name for role, name in RUNTIME_INVENTORY if role == "source")
# Existing build gates resolve these names below freakc/runtime; vendor records
# are carried in the complete inventory and resolved by runtime_file instead.
HEADER_NAMES = tuple(name for role, name in RUNTIME_INVENTORY
                     if role == "header" and not name.startswith("third_party/"))
RUNTIME_FILE_NAMES = tuple(name for _, name in RUNTIME_INVENTORY)

def runtime_file(runtime_root: Path, name: str) -> Path:
    if name not in RUNTIME_FILE_NAMES:
        raise ValueError("file is not in the native runtime inventory")
    direct = runtime_root / name
    if direct.is_file():
        return direct
    if runtime_root.parts[-2:] == ("freakc", "runtime") and name.startswith("third_party/"):
        return runtime_root.parents[1] / name
    return direct

# std::tls runtime units (vendored mbedTLS), linked only into programs that
# use std::tls, as V3.5 does (src/cli/build.fk cli_link_tls).
TLS_SOURCE_NAMES = tuple(name for role, name in RUNTIME_INVENTORY if role == "tls_source")
# Every std::tls extern is named freak_tls_* (std/tls.fk), so a module that
# declares one of these symbols is a module that needs the TLS units. Only
# `declare` records count: the marker inside a string constant does not.
TLS_SYMBOL_MARKER = "@freak_tls_"

# std::ui runtime units: the freak_v4_ui_* bridges and V3.5's Win32 backend.
UI_SOURCE_NAMES = tuple(name for role, name in RUNTIME_INVENTORY if role == "ui_source")
UI_SYMBOL_MARKER = "@freak_v4_ui_"
# What the Win32 backend links besides the base libraries (cli_link_ui in
# src/cli/build.fk names the same three).
UI_LINK_LIBRARIES = ("-luser32", "-lgdi32", "-lmsimg32")

def module_declares(module_text: str, marker: str) -> bool:
    if marker not in module_text:
        return False
    return any(line.startswith("declare ") and marker in line
               for line in module_text.splitlines())

def module_needs_tls(module_text: str) -> bool:
    return module_declares(module_text, TLS_SYMBOL_MARKER)

def module_needs_ui(module_text: str, windows: bool) -> bool:
    """Only Windows has a std::ui backend. A program for another target links
    neither unit, and its linker names each freak_v4_ui_* symbol it calls,
    as V3.5's does."""
    return windows and module_declares(module_text, UI_SYMBOL_MARKER)
