#!/usr/bin/env python3
"""Verify ui::draw_pixels: V3 lowering, argument checks and Win32 pixels.

ui::draw_pixels(window, x, y, width, height, pixels: ByteBuffer) copies a
block of RGBA bytes (alpha ignored) into the window's frame, clipped to the
window and the active clip rectangle. Software painters use it to hand over a
frame they drew themselves, in bands if they want to stay small.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import v3_word_foundation as foundation

PROGRAM = '''task main() {
    pilot handle = ui::create_window("FREAK pixel upload", 64, 64, 1)
    pilot mut pixels = ByteBuffer::new()
    repeat 4 times {
        pixels.write_byte(255)
        pixels.write_byte(0)
        pixels.write_byte(0)
        pixels.write_byte(255)
    }
    ui::draw_pixels(handle, 1, 2, 2, 2, pixels)
    pixels.release()
    ui::destroy_window(handle)
    say "pixels-ok"
}
'''

# Includes the backend directly so the probe can read the DIB section.
PROBE = r'''#include "ui/win32_backend.c"

static HWND test_window;
static int64_t handle;
static int bridge;
static int64_t block;

static void expect(int value, const char* why) {
    if (!value) { fprintf(stderr, "pixel probe: %s\n", why); exit(2); }
}
static BOOL CALLBACK find_own_window(HWND hwnd, LPARAM unused) {
    (void)unused;
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    char name[64];
    GetClassNameA(hwnd, name, sizeof(name));
    if (pid == GetCurrentProcessId() && strcmp(name, "FreakUIClass") == 0) {
        test_window = hwnd;
        return FALSE;
    }
    return TRUE;
}
static void locate_window(void) {
    test_window = NULL;
    EnumWindows(find_own_window, 0);
    expect(test_window != NULL, "find window belonging to probe PID");
    SetWindowLongPtrA(test_window, GWL_STYLE, WS_POPUP | WS_DISABLED);
    SetWindowPos(test_window, NULL, -32000, -32000, 0, 0,
                 SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED);
    RECT rect = {0, 0, 64, 64};
    AdjustWindowRect(&rect, (DWORD)GetWindowLongPtrA(test_window, GWL_STYLE), FALSE);
    SetWindowPos(test_window, NULL, 0, 0, rect.right - rect.left, rect.bottom - rect.top,
                 SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);
    expect(freak_ui_get_width(handle) == 64 && freak_ui_get_height(handle) == 64, "64x64 client");
}
static void black(void) { freak_ui_reset_clip(handle); freak_ui_clear(handle, 0, 0, 0, 255); }
static uint32_t pixel(int x, int y) {
    GdiFlush();
    return g_win->pixels[(size_t)y * g_win->width + x] & 0xffffff;
}
static int ink(void) {
    int count = 0;
    for (int y = 0; y < 64; ++y) for (int x = 0; x < 64; ++x) if (pixel(x, y)) ++count;
    return count;
}
static void draw(int64_t x, int64_t y, int64_t w, int64_t h) {
    if (bridge) freak_llvm_ui_draw_pixels(handle, x, y, w, h, block);
    else freak_ui_draw_pixels_buffer(handle, x, y, w, h, block);
}
int main(int argc, char** argv) {
    (void)argv;
    bridge = argc > 1;
    handle = freak_ui_create_window("FREAK pixel probe", 64, 64, 1);
    expect(handle > 0, "create hidden native window");
    locate_window();
    /* red, green / blue, white; the last alpha is not 255 and must not matter */
    const uint8_t bytes[16] = {255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 255, 255, 255, 7};
    block = freak_byte_buffer_new();
    for (int i = 0; i < 16; ++i) freak_byte_buffer_write_byte(block, bytes[i]);

    black(); draw(3, 4, 2, 2);
    expect(pixel(3, 4) == 0xff0000, "top-left is red (RGBA byte order)");
    expect(pixel(4, 4) == 0x00ff00, "top-right is green");
    expect(pixel(3, 5) == 0x0000ff, "bottom-left is blue");
    expect(pixel(4, 5) == 0xffffff, "bottom-right is white whatever its alpha");
    expect(ink() == 4, "nothing outside the block");

    black(); draw(-1, -1, 2, 2);
    expect(pixel(0, 0) == 0xffffff && ink() == 1, "negative origin keeps the visible corner");
    black(); draw(63, 63, 2, 2);
    expect(pixel(63, 63) == 0xff0000 && ink() == 1, "block past the far edge is cut");

    black(); freak_ui_set_clip(handle, 4, 4, 10, 10); draw(3, 4, 2, 2);
    expect(pixel(3, 4) == 0 && pixel(4, 4) == 0x00ff00 && pixel(4, 5) == 0xffffff, "clip rectangle");
    expect(ink() == 2, "clip keeps only the inside column");

    black(); draw(10, 10, 3, 2);
    expect(ink() == 0, "short buffer draws nothing");
    black(); draw(0, 0, 0, 2); draw(0, 0, 2, 0); draw(0, 0, -2, 2); draw(0, 0, 2, -2);
    draw(0, 0, INT64_MAX, 2); draw(0, 0, 2, INT64_MAX); draw(INT64_MAX, INT64_MAX, 1, 1);
    freak_ui_draw_pixels(handle, 0, 0, 1, 1, NULL, 4);
    freak_ui_draw_pixels(handle, 0, 0, 1, 1, bytes, -1);
    expect(ink() == 0, "empty, huge or invalid blocks draw nothing");

    int64_t stale = handle;
    freak_ui_destroy_window(handle);
    freak_ui_draw_pixels_buffer(stale, 0, 0, 2, 2, block);
    freak_byte_buffer_release(block);
    puts("pixel-probe-ok");
    return 0;
}
'''


def run(command: list[str], cwd: Path, timeout: int = 240) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("freak", type=Path, nargs="?")
    parser.add_argument("--runtime-root", type=Path)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    runtime = args.runtime_root.resolve() if args.runtime_root else repo / "freakc/runtime"
    clang = os.environ.get("FREAK_CLANG") or shutil.which("clang")
    assert clang, "Clang is required"
    with tempfile.TemporaryDirectory(prefix="freak-v3-pixels-") as temporary:
        root = Path(temporary).resolve(strict=True)
        freak = args.freak.resolve() if args.freak else foundation.build_fresh_cli(
            clang=clang, repo=repo, root=root, runtime_root=runtime)
        shutil.copytree(runtime, root / "runtime")
        shutil.copytree(repo / "std", root / "std")
        os.environ["FREAK_HOME"] = str(root)
        os.environ["FREAK_CLANG"] = clang
        print(f"UI pixels CLI: {freak}", flush=True)
        for backend, symbol in (("c", "freak_ui_draw_pixels_buffer("),
                                ("llvm", "@freak_llvm_ui_draw_pixels")):
            source = root / f"pixels_{backend}.fk"
            source.write_text(PROGRAM, encoding="utf-8")
            generated, text = foundation.transpile(freak=freak, repo=repo, source=source, backend=backend)
            assert symbol in text, (backend, symbol)
            if sys.platform == "win32":
                binary = root / f"pixels_{backend}.exe"
                command = [clang, "-O1", "-DFREAK_HAS_UI=1", str(generated),
                           str(runtime / "freak_runtime.c"), str(runtime / "ui/win32_backend.c"),
                           "-I", str(runtime), "-o", str(binary), "-lws2_32", "-lgdi32", "-luser32"]
                if backend == "llvm":
                    command.append(str(runtime / "freak_llvm_runtime.c"))
                compiled = run(command, repo)
                assert compiled.returncode == 0, compiled.stdout + compiled.stderr
                executed = run([str(binary)], root, 20)
                assert executed.returncode == 0, executed.stdout + executed.stderr
                assert executed.stdout.strip() == "pixels-ok", executed.stdout

        for call, diagnostic in (
            ("ui::draw_pixels(0, 1, 2, 3, 4)", "expects 6 argument(s), got 5"),
            ('ui::draw_pixels(0, 1, 2, 3, 4, "rgba")', "argument 6 expects ByteBuffer, got word"),
            ("ui::draw_pixels(0, 1.5, 2, 3, 4, ByteBuffer::new())", "argument 2 expects int, got num"),
        ):
            source = root / "pixels_negative.fk"
            source.write_text("task main() { " + call + " }\n", encoding="utf-8")
            for command in ([str(freak), "check", str(source)],
                            [str(freak), "build", str(source), "--c"],
                            [str(freak), "build", str(source), "--llvm"]):
                rejected = run(command, repo)
                assert rejected.returncode != 0, (command, rejected.stdout)
                assert diagnostic in rejected.stdout + rejected.stderr, (command, rejected.stdout, rejected.stderr)

        # Without a UI backend the call stays unavailable instead of becoming
        # a silent no-op (same rule as ui::set_clip).
        unavailable_source = root / "unavailable_pixels.c"
        unavailable_source.write_text('''#include "freak_runtime.h"
int main(void) {
    freak_ui_draw_pixels_buffer(0, 0, 0, 1, 1, 0);
    freak_llvm_ui_draw_pixels(0, 0, 0, 1, 1, 0);
    return 0;
}
''', encoding="utf-8")
        unavailable = run([clang, str(unavailable_source), str(runtime / "freak_runtime.c"),
                           str(runtime / "freak_llvm_runtime.c"), "-I", str(runtime),
                           "-o", str(root / "unavailable_pixels"),
                           *(["-lws2_32"] if sys.platform == "win32" else ["-lm"])], repo)
        unavailable_output = unavailable.stdout + unavailable.stderr
        assert unavailable.returncode != 0, unavailable_output
        for symbol in ("freak_ui_draw_pixels_buffer", "freak_llvm_ui_draw_pixels"):
            assert symbol in unavailable_output, unavailable_output

        if sys.platform == "win32":
            source = root / "pixel_probe.c"
            source.write_text(PROBE, encoding="utf-8")
            binary = root / "pixel_probe.exe"
            compiled = run([clang, "-O1", "-DFREAK_HAS_UI=1", str(source),
                            str(runtime / "freak_runtime.c"), str(runtime / "freak_llvm_runtime.c"),
                            "-I", str(runtime), "-o", str(binary), "-lws2_32", "-lgdi32", "-luser32"], repo)
            assert compiled.returncode == 0, compiled.stdout + compiled.stderr
            for extra in ([], ["llvm"]):
                executed = run([str(binary), *extra], root, 30)
                assert executed.returncode == 0, executed.stdout + executed.stderr
                assert executed.stdout.strip() == "pixel-probe-ok", executed.stdout
        else:
            print("Win32 pixel execution not applicable on this host", flush=True)
    print("V3 UI pixels: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
