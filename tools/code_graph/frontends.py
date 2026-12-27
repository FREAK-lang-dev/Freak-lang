"""Build private, analysis-only compiler entry points. Never emit or run indexed programs."""
import hashlib
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
V4 = ROOT / "src/compiler/v4"
sys.path.insert(0, str(V4 / "tools"))
import v35_seed
from freakc.v4_native_runtime import RUNTIME_INVENTORY, runtime_file


def inventory(manifest):
    return manifest.read_text(encoding="utf-8").splitlines()


CLI = inventory(ROOT / "packaging/cli-sources.manifest")
CRATES = ["src/compiler/v4/" + row for row in inventory(V4 / "crate-sources.manifest")]
V35 = [p.relative_to(ROOT).as_posix() for p in v35_seed.V3_SOURCES]


def runtime_includes():
    # The seed hashes freak_runtime.c and .h. Its V3.5 fragments and their
    # vendored includes are also compiled directly into each graph worker.
    return tuple(runtime_file(v35_seed.checks.RUNTIME_ROOT, name)
                 for role, name in RUNTIME_INVENTORY
                 if role == "header" and name.startswith(("freak_v35_", "third_party/")))


def compile_tool(clang, entry, name, source, opt=0):
    header = V4 / "tools/lsp_stdio.h"
    key_files = (header, *runtime_includes())
    binary = v35_seed.build_tool(
        clang, entry, name, source=source, opt=opt,
        extra=("-include", str(header)), key_files=key_files,
        extra_sources=(header.with_suffix(".c"),),
        libraries=("-lpsapi",) if sys.platform.startswith("win") else (),
    )
    # Native binaries embed host paths and differ by target. Key portable
    # analysis results by the exact worker source and its bootstrap inputs.
    # Bind this identity to the local executable so replacing a binary by
    # hand still invalidates its cache. Never distribute the identity files.
    portable = v35_seed._digest(
        "graph-worker-v1", source, name, str(opt), v35_seed.HOST_PROFILE,
        Path(v35_seed.__file__).read_bytes(), v35_seed.SEED_C.read_bytes(),
        *(p.read_bytes() for p in v35_seed.V3_SOURCES), v35_seed._runtime_key(),
        *(p.read_bytes() for p in key_files), header.with_suffix(".c").read_bytes(),
    )
    native = hashlib.sha256(binary.read_bytes()).hexdigest()
    binary.with_suffix(".identity").write_text(f"{native} {portable}\n", encoding="ascii")
    return binary


def build_v4(clang):
    entry = HERE / "v4.fk"
    files = [ROOT / path for path in CRATES[:CRATES.index("src/compiler/v4/airframe/freak_mir_build/src/lib.fk") + 1]]
    return compile_tool(clang, entry, "graph-v4", "\n".join(
        p.read_text(encoding="utf-8") for p in [*files, entry]))


def build_v35(clang):
    # This copy lives only in the worker build directory. Observe the checker's
    # lexical environment before it drops locals, without altering freakc.
    entry = HERE / "v35.fk"
    text = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in CLI)
    text, marker, _ = text.rpartition("\ntask main() { freakc_cli_main()")
    # The worker uses the CLI's actual import grammar and scope binder. Supply
    # tracked module buffers in place of its filesystem-backed Hangar store.
    hooks = {
        "array_set(tc_checked_expr_types, expr_id, tc_expr_type(expr_id))":
            "graph_observe(expr_id)",
        "tc_reset_callable_index(top_count)": "graph_seed_headers()",
        # Host script statements see the already initialized crate globals.
        "pilot initialized_globals = 0": "initialized_globals = graph_preinitialized",
        "task pb_load_module(node: int, module: word) -> int {":
            "give back graph_load_module(node, module)",
    }
    for anchor, hook in hooks.items():
        if not marker or text.count(anchor) != 1:
            raise RuntimeError(f"V3.5 frontend changed, review graph hook at {anchor}")
        text = text.replace(anchor, anchor + "\n    " + hook)
    return compile_tool(clang, entry, "graph-v35", text + "\n" + entry.read_text(encoding="utf-8"), opt=1)
