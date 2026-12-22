"""std::ui and the COCKPIT package through V4, compared with V3.5.

std::ui has one backend, V3.5's Win32 layer (freakc/runtime/ui). Most hosts
have no window, so the programs here link a platform layer of their own that
implements the same freak_ui_* entry points. V3.5's LLVM build of the same
source links the same layer and is the oracle:

- `examples/std_ui_native.fk` uses every ui:: builtin and std::ui wrapper;
  the recording layer prints each call with its arguments and plays a fixed
  script of events, so both compilers' traces must be equal;
- the package's own tests, and a separate project that depends on the
  package, print the lines tests/v3_v35_cockpit_package.py holds V3.5 to;
- the package's examples draw through the recording layer, traces equal;
- std_ui_native and WINDOWS_EXAMPLES built for x86_64-w64-windows-gnu calls the ui
  symbols V3.5's module calls, with their arity, and every one of them is
  defined by the units a Windows build links. A Windows host links them;
- a target without a backend fails in the linker, which names the symbol, as
  V3.5's build does.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

import check_v4 as checks

ROOT = checks.ROOT
PACKAGE = ROOT / "packages" / "cockpit"
RUNTIME = checks.RUNTIME_ROOT
BRIDGE = RUNTIME / "freak_v4_ui_runtime.c"
BACKEND = RUNTIME / "ui" / "win32_backend.c"
WORK = checks.RUNTIME_BUILD_ROOT / "ui_gate"
WINDOWS_TARGET = "x86_64-w64-windows-gnu"
EXE = ".exe" if sys.platform == "win32" else ".native"
STD_UI = checks.V4_ROOT / "examples" / "std_ui_native.fk"

# Every example of the package, with the root mode V4 builds it in. The
# calculator reads numbers with V3.5's lenient word.to_num(), which an entry
# file has only in bootstrap mode (docs/v4-migration.md).
EXAMPLES = {"smoke": "strict", "showcase": "strict", "settings": "strict",
            "mission_control": "strict", "sortie": "strict", "calculator": "bootstrap"}
# The examples also built for Windows: every widget module, and the Cockpit
# shape's front door. The others would repeat their ui calls.
WINDOWS_EXAMPLES = ("mission_control", "sortie")

# Kind, key, character, button, pressed, x, y, scroll, width, height, gained
# (freak_ui_platform.h). One row per event; a poll plays one frame's rows and
# the poll after the last frame asks the program to quit.
EVENT_FIELDS = ("kind", "key", "character", "button", "pressed", "repeat",
                "mouse_x", "mouse_y", "scroll_dy", "width", "height", "gained")
EVENT_SCRIPT = (
    ({"kind": 7, "gained": 1}, {"kind": 4, "mouse_x": 40, "mouse_y": 60}),
    ({"kind": 4, "button": 1, "pressed": 1, "mouse_x": 40, "mouse_y": 60},
     {"kind": 4, "button": 1, "mouse_x": 40, "mouse_y": 60}, {"kind": 5, "scroll_dy": -2}),
    ({"kind": 2, "key": 40, "pressed": 1}, {"kind": 2, "key": 40}, {"kind": 3, "character": 0x1F642},
     {"kind": 2, "key": 1, "pressed": 1, "repeat": 1}, {"kind": 6, "width": 500, "height": 410}),
    ({"kind": 2, "key": 38, "pressed": 1}, {"kind": 2, "key": 38}),
)

RECORDER = r'''
#include "freak_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <inttypes.h>
/* A window that exists only as a transcript: each call prints its arguments,
 * each poll plays the next frame of a fixed event script. */
enum { FIELDS = @FIELDS@, EVENTS = @EVENTS@, FRAMES = @FRAMES@ };
static const int64_t script[EVENTS][FIELDS] = { @ROWS@ };
static const int counts[FRAMES] = { @COUNTS@ };
static int frame = -1, first = 0;
static void row(const char *name, int count, const int64_t *values) {
    printf("ui %s", name);
    for (int i = 0; i < count; i++) printf(" %" PRId64, values[i]);
    putchar('\n');
}
#define ROW(name, ...) do { const int64_t v[] = { __VA_ARGS__ }; row(name, (int)(sizeof v / sizeof *v), v); } while (0)
static void text_row(const char *name, freak_word text) { printf("ui %s [%.*s]", name, (int)text.length, text.data); }
int64_t freak_ui_create_window_word(freak_word title, int64_t w, int64_t h, int64_t flags) { text_row("create_window", title); ROW("", w, h, flags); return 7; }
void freak_ui_destroy_window(int64_t h) { ROW("destroy_window", h); }
int64_t freak_ui_poll_events(int64_t h) {
    ROW("poll_events", h);
    if (frame >= 0 && frame < FRAMES) first += counts[frame];
    frame++;
    return frame < FRAMES ? counts[frame] : -1;
}
static int64_t field(int64_t index, int which) { return script[first + index][which]; }
@READERS@
void freak_ui_begin_frame(int64_t h) { ROW("begin_frame", h); }
void freak_ui_end_frame(int64_t h) { ROW("end_frame", h); }
void freak_ui_set_clip(int64_t h, int64_t x, int64_t y, int64_t w, int64_t t) { ROW("set_clip", h, x, y, w, t); }
void freak_ui_reset_clip(int64_t h) { ROW("reset_clip", h); }
void freak_ui_clear(int64_t h, int64_t r, int64_t g, int64_t b, int64_t a) { ROW("clear", h, r, g, b, a); }
void freak_ui_fill_rect(int64_t h, int64_t x, int64_t y, int64_t w, int64_t t, int64_t r, int64_t g, int64_t b, int64_t a) { ROW("fill_rect", h, x, y, w, t, r, g, b, a); }
void freak_ui_stroke_rect(int64_t h, int64_t x, int64_t y, int64_t w, int64_t t, int64_t r, int64_t g, int64_t b, int64_t a, int64_t s) { ROW("stroke_rect", h, x, y, w, t, r, g, b, a, s); }
void freak_ui_fill_circle(int64_t h, int64_t x, int64_t y, int64_t s, int64_t r, int64_t g, int64_t b, int64_t a) { ROW("fill_circle", h, x, y, s, r, g, b, a); }
void freak_ui_draw_line(int64_t h, int64_t x, int64_t y, int64_t w, int64_t t, int64_t r, int64_t g, int64_t b, int64_t a, int64_t s) { ROW("draw_line", h, x, y, w, t, r, g, b, a, s); }
int64_t freak_ui_draw_text_word(int64_t h, freak_word text, int64_t x, int64_t y, int64_t r, int64_t g, int64_t b, int64_t size, int64_t bold, int64_t italic) { text_row("draw_text", text); ROW("", h, x, y, r, g, b, size, bold, italic); return (int64_t)text.length * 7; }
int64_t freak_ui_measure_text_word(freak_word text, int64_t size, int64_t bold, int64_t italic) { text_row("measure_text", text); ROW("", size, bold, italic); return (int64_t)text.length * 7; }
void freak_ui_draw_pixels_buffer(int64_t h, int64_t x, int64_t y, int64_t w, int64_t t, int64_t pixels) { ROW("draw_pixels", h, x, y, w, t, freak_byte_buffer_length(pixels), freak_byte_buffer_byte_at(pixels, 5)); }
void freak_ui_move_pixels(int64_t h, int64_t x, int64_t y, int64_t w, int64_t t, int64_t dx, int64_t dy) { ROW("move_pixels", h, x, y, w, t, dx, dy); }
int64_t freak_ui_get_width(int64_t h) { ROW("get_width", h); return 480; }
int64_t freak_ui_get_height(int64_t h) { ROW("get_height", h); return 400; }
'''


def recorder_source() -> str:
    events = [event for frame in EVENT_SCRIPT for event in frame]
    rows = ", ".join("{ " + ", ".join(str(event.get(name, 0)) for name in EVENT_FIELDS) + " }" for event in events)
    readers = "\n".join(f"int64_t freak_ui_event_{name}(int64_t i) {{ return field(i, {index}); }}"
                        for index, name in enumerate(EVENT_FIELDS))
    text = RECORDER
    for key, value in (("FIELDS", len(EVENT_FIELDS)), ("EVENTS", len(events)), ("FRAMES", len(EVENT_SCRIPT)),
                       ("ROWS", rows), ("COUNTS", ", ".join(str(len(frame)) for frame in EVENT_SCRIPT)),
                       ("READERS", readers)):
        text = text.replace(f"@{key}@", str(value))
    return text


def run(command: list, label: str, *, timeout: int = 180, memory: int = 1024):
    return checks.run_with_heartbeat([str(part) for part in command], label=label,
                                     timeout_seconds=timeout, memory_limit_mb=memory)


def succeed(command: list, label: str, **limits) -> str:
    result = run(command, label, **limits)
    if result.returncode != 0:
        raise RuntimeError(f"{label} failed ({result.returncode}):\n{result.stdout}{result.stderr}")
    return result.stdout.replace("\r\n", "\n")


def emit_v4(source: Path, name: str, root_mode: str = "strict", target: str | None = None) -> Path:
    output = WORK / f"{name}{'.windows' if target else ''}.v4.ll"
    output.unlink(missing_ok=True)
    command = [sys.executable, checks.V4_ROOT / "tools" / "build_v4.py", source, "-o", output, "--emit-llvm",
               *checks.ROOT_MODE_FLAGS[root_mode], *(("--target", target) if target else ())]
    succeed(command, f"V4 ui build: {output.name}", memory=1536)
    return output


class V35:
    """V3.5's LLVM route from its compiler: one flat file, as the CLI hands it."""

    def __init__(self, clang: str, seed) -> None:
        self.compiler = seed.v35_compiler(clang)
        self.clang = clang

    def emit(self, name: str, parts: list[str]) -> Path:
        source = WORK / f"{name}.v35.fk"
        source.write_text("\n".join(parts), encoding="utf-8")
        output = Path(str(source) + ".ll")
        output.unlink(missing_ok=True)
        succeed([self.compiler, source, "--llvm"], f"V3.5 ui build: {name}")
        if not output.is_file():
            raise RuntimeError(f"V3.5 wrote no module for {name}")
        return output


def without_imports(text: str) -> str:
    return re.sub(r"(?m)^use std::ui::\{[^}]*\}[ \t]*$", "", text)


def ui_calls(module: Path, prefix: str) -> dict[str, int]:
    """Each ui symbol the module calls -> its argument count."""
    calls: dict[str, int] = {}
    for name, arguments in re.findall(r"\bcall\b[^@\n]*@" + prefix + r"(\w+)\(([^)\n]*)\)", module.read_text(encoding="utf-8")):
        count = len(arguments.split(",")) if arguments.strip() else 0
        if calls.setdefault(name, count) != count:
            raise RuntimeError(f"{module.name} calls {prefix}{name} with {calls[name]} and {count} arguments")
    return calls


def c_definitions(source: Path, prefix: str) -> dict[str, int]:
    text = source.read_text(encoding="utf-8")
    return {name: len(arguments.split(",")) for name, arguments in
            re.findall(r"(?m)^(?:int64_t|void)\s+" + prefix + r"(\w+)\(([^)]*)\)\s*\{", text)}


def check_windows_units() -> dict[str, int]:
    """Every bridge forwards to a function V3.5's Windows backend defines."""
    bridges = c_definitions(BRIDGE, "freak_v4_ui_")
    backend = c_definitions(BACKEND, "freak_ui_")
    text = BRIDGE.read_text(encoding="utf-8")
    for name, arity in bridges.items():
        body = re.search(r"freak_v4_ui_" + name + r"\([^)]*\) \{(.*)\}", text)
        target = re.search(r"\bfreak_ui_(\w+)\(", body.group(1)) if body else None
        if target is None or backend.get(target.group(1)) != arity:
            raise RuntimeError(f"freak_v4_ui_{name} has no {arity}-argument function in {BACKEND.name}")
    return bridges


def same(name: str, v4: str, v35: str) -> None:
    if v4 == v35:
        return
    left, right = v4.splitlines(), v35.splitlines()
    at = next((i for i, pair in enumerate(zip(left, right)) if pair[0] != pair[1]), min(len(left), len(right)))
    raise RuntimeError(f"V4's {name} differs from V3.5's at line {at + 1}:\n  V4   {left[at:at + 3]}\n  V3.5 {right[at:at + 3]}")


def check(build_v4, seed) -> None:
    sys.path.insert(0, str(ROOT / "tests"))
    import v3_cockpit_compat as flat
    import v3_v35_cockpit_package as package

    clang = shutil.which("clang")
    if clang is None:
        raise RuntimeError("the ui gate needs clang")
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    v35 = V35(clang, seed)
    platforms = {"record": recorder_source(), "mock": package.MOCK_UI}
    objects = {}
    for name, text in platforms.items():
        source = WORK / f"{name}.c"
        source.write_text(text, encoding="utf-8")
        objects[name] = WORK / f"{name}.o"
        succeed([clang, "-w", "-O1", "-c", source, f"-I{RUNTIME}", "-o", objects[name]], f"ui platform: {name}")
    bridge, v35_llvm, v35_core = WORK / "bridge.o", WORK / "v35_llvm.o", WORK / "v35_core.o"
    succeed([clang, "-w", "-O2", "-c", BRIDGE, f"-I{RUNTIME}", "-o", bridge], "V4 ui bridge")
    succeed([clang, "-w", "-O1", "-DFREAK_HAS_UI", "-c", RUNTIME / "freak_llvm_runtime.c", f"-I{RUNTIME}", "-o", v35_llvm], "V3.5 ui runtime")
    succeed([clang, "-w", "-O1", "-c", RUNTIME / "freak_runtime.c", f"-I{RUNTIME}", "-o", v35_core], "V3.5 core runtime")
    libraries = checks.runtime_platform_final_link_args()
    v4_runtime = build_v4.native_runtime_objects(clang)

    def execute(name: str, module: Path, inputs: list[Path]) -> str:
        binary = WORK / (module.stem.replace(".", "_") + EXE)
        succeed([clang, "-w", "-O1", module, *inputs, "-o", binary, *libraries], f"ui link: {binary.name}")
        return succeed([binary], f"ui run: {binary.name}", timeout=30, memory=256)

    def run_v4(name: str, module: Path, platform: str) -> str:
        return execute(name, module, [*v4_runtime, bridge, objects[platform]])

    def run_v35(name: str, module: Path) -> str:
        return execute(name, module, [v35_llvm, v35_core, objects["record"]])

    bridges = check_windows_units()
    windows: list[tuple[str, Path, Path]] = []

    std_module = v35.emit("std_ui", [(ROOT / "std/ui/window.fk").read_text(encoding="utf-8"),
                                     without_imports(STD_UI.read_text(encoding="utf-8"))])
    used = ui_calls(std_module, "freak_llvm_ui_")
    if used != bridges:
        raise RuntimeError(f"{STD_UI.name} must use every ui builtin: {sorted(set(used.items()) ^ set(bridges.items()))}")
    v4_module = emit_v4(STD_UI, "std_ui")
    trace = run_v4("std_ui", v4_module, "record")
    same("std_ui", trace, run_v35("std_ui", std_module))
    if "ui create_window [FREAK \u30d7\u30ed\u30c8\u30bf\u30a4\u30d7]" not in trace or not trace.rstrip().endswith("ui destroy_window 7"):
        raise RuntimeError(f"the recording platform saw no whole window:\n{trace[:2000]}")
    windows.append(("std_ui", std_module, emit_v4(STD_UI, "std_ui", target=WINDOWS_TARGET)))

    if sys.platform != "win32":
        check_missing_backend(clang, v4_module, std_module, v4_runtime, v35_core, libraries)

    consumer = WORK / "consumer"
    (consumer / "src").mkdir(parents=True)
    names = sorted(set(re.findall(r"\bcockpit_\w+\b", flat.PURE_PROGRAM)))
    (consumer / "hangar.toml").write_text(
        '[project]\nname = "cockpit_consumer"\nversion = "0.1.0"\nentry = "src/main.fk"\n\n'
        f'[dependencies]\ncockpit = {{ path = "{Path("..") / ".." / ".." / ".." / "packages" / "cockpit"}" }}\n'.replace("\\", "/"), encoding="utf-8")
    (consumer / "src/main.fk").write_text(
        "use cockpit::{\n    " + ",\n    ".join(names) + "\n}\n" + flat.PURE_PROGRAM, encoding="utf-8")
    suites = {
        "consumer": (consumer / "src/main.fk", flat.PURE_STDOUT),
        "pure": (PACKAGE / "tests/pure.fk", []),
        "replay": (PACKAGE / "tests/replay.fk", flat.REPLAY_STDOUT),
        "replay_input": (PACKAGE / "tests/replay_input.fk", package.INPUT_STDOUT),
        "replay_widgets": (PACKAGE / "tests/replay_widgets.fk", package.WIDGETS_STDOUT),
        "flight": (PACKAGE / "tests/flight.fk", package.FLIGHT_STDOUT),
        "hud": (PACKAGE / "tests/hud.fk", package.HUD_STDOUT),
    }
    missing = {path.stem for path in (PACKAGE / "tests").glob("*.fk")} - set(suites)
    if missing or {path.stem for path in (PACKAGE / "examples").glob("*.fk")} != set(EXAMPLES):
        raise RuntimeError(f"a cockpit test or example is not in the ui gate: {sorted(missing)}")
    for name, (source, expected) in suites.items():
        same(name, run_v4(name, emit_v4(source, name), "mock").strip(), "\n".join(expected))

    modules = [PACKAGE / "src" / name for name in (*flat.SOURCE_ORDER, "hud.fk")]
    for name, root_mode in EXAMPLES.items():
        source = PACKAGE / "examples" / f"{name}.fk"
        v35_module = v35.emit(name, flat.flatten_package_sources([*modules, source]))
        same(name, run_v4(name, emit_v4(source, name, root_mode), "record"), run_v35(name, v35_module))
        if name in WINDOWS_EXAMPLES:
            windows.append((name, v35_module, emit_v4(source, name, root_mode, target=WINDOWS_TARGET)))

    for name, v35_module, windows_module in windows:
        text = windows_module.read_text(encoding="utf-8")
        if f'target triple = "{WINDOWS_TARGET}"' not in text:
            raise RuntimeError(f"{windows_module.name} is not a Windows module")
        reached = ui_calls(windows_module, "freak_v4_ui_")
        # V3.5 emits every task it is given; V4 only what main reaches, so
        # for the package its set may be smaller, never different.
        wanted = ui_calls(v35_module, "freak_llvm_ui_")
        extra = set(reached.items()) - set(wanted.items())
        if extra or not reached or (name == "std_ui" and reached != wanted):
            raise RuntimeError(f"{name}: V4's Windows ui calls differ from V3.5's: {sorted(set(reached.items()) ^ set(wanted.items()))}")
        if sys.platform == "win32":
            command = build_v4.cached_native_link_command(clang, windows_module, WORK / f"{name}.windows.exe")
            succeed(command, f"Windows ui link: {name}")
    print(f"V4 std::ui: builtins={len(bridges)} trace=V3.5 cockpit-tests={len(suites)} examples={len(EXAMPLES)} "
          f"windows-modules={len(windows)} linked={'yes' if sys.platform == 'win32' else 'windows-only'}")


def check_missing_backend(clang: str, v4_module: Path, v35_module: Path, v4_runtime: list[Path],
                          v35_core: Path, libraries: list[str]) -> None:
    """Without a backend both compilers' builds stop in the linker, which names the window call."""
    stubs = WORK / "v35_llvm_noui.o"
    succeed([clang, "-w", "-O1", "-c", RUNTIME / "freak_llvm_runtime.c", f"-I{RUNTIME}", "-o", stubs], "V3.5 runtime without ui")
    output = WORK / "no_backend"
    for module, inputs, symbol in ((v4_module, v4_runtime, "freak_v4_ui_create_window"),
                                   (v35_module, [stubs, v35_core], "freak_llvm_ui_create_window")):
        linked = run([clang, "-w", "-O1", module, *inputs, "-o", output, *libraries], f"ui link without a backend: {symbol}")
        if linked.returncode == 0 or symbol not in linked.stdout + linked.stderr:
            raise RuntimeError(f"a target without a ui backend must fail naming {symbol}:\n{linked.stdout}{linked.stderr}")
