#!/usr/bin/env python3
"""Build the authenticated, ASLR/DEP-hardened Win64 runtime PE32+ base image
(`freak_rt_noui_base.exe` + `freak_rt_noui_base.sym`) used by FREAK's direct
in-process x86-64 O0 backend.

The base PE links `freak_runtime_o2.o` + `freak_llvm_runtime_noui_o2.o` + UCRT
+ `ws2_32` with `--dynamicbase --high-entropy-va --nxcompat` and ZERO RWX
sections. At compile time, `x64_pe_backend.c` authenticates the base PE via live
Windows CNG SHA-256 against `.sym`, appends RIP-relative PIC `.ftext` (RX),
`.frdata` (R), and `.fdata` (RW) sections, patches the 8-byte NOP trampoline in
the in-memory buffer, and publishes the standalone `.exe` atomically.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import subprocess
import tempfile
from pathlib import Path

EXPECTED_NOP_SLED = b"\x90" * 8
IMAGE_DLLCHARACTERISTICS_HIGH_ENTROPY_VA = 0x0020
IMAGE_DLLCHARACTERISTICS_DYNAMIC_BASE = 0x0040
IMAGE_DLLCHARACTERISTICS_NX_COMPAT = 0x0100
REQUIRED_DLL_CHARS = (
    IMAGE_DLLCHARACTERISTICS_HIGH_ENTROPY_VA
    | IMAGE_DLLCHARACTERISTICS_DYNAMIC_BASE
    | IMAGE_DLLCHARACTERISTICS_NX_COMPAT
)


def collect_runtime_symbols(nm_exe: str, obj_paths: list[Path]) -> list[str]:
    syms: set[str] = set()
    for obj in obj_paths:
        r = subprocess.run(
            [nm_exe, "--defined-only", "-g", str(obj)],
            capture_output=True,
            text=True,
            check=True,
        )
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[1] == "T":
                name = parts[2]
                if name.startswith(("freak_", "__freak_")):
                    syms.add(name)
    return sorted(syms)


def parse_lld_map(map_path: Path) -> dict[str, int]:
    found: dict[str, int] = {}
    for line in map_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) == 4 and len(parts[0]) == 8:
            try:
                rva = int(parts[0], 16)
            except ValueError:
                continue
            sym = parts[3]
            if rva > 0 and not sym.startswith(".") and sym not in found:
                found[sym] = rva
    return found


def rva_to_file_offset(pe_bytes: bytes, rva: int) -> int:
    pe_off = struct.unpack_from("<I", pe_bytes, 0x3C)[0]
    num_sec = struct.unpack_from("<H", pe_bytes, pe_off + 6)[0]
    opt_sz = struct.unpack_from("<H", pe_bytes, pe_off + 20)[0]
    sec_tbl = pe_off + 24 + opt_sz
    for i in range(num_sec):
        off = sec_tbl + i * 40
        vsize, vaddr, rsize, roff = struct.unpack_from("<IIII", pe_bytes, off + 8)
        span = max(vsize, rsize)
        if vaddr <= rva < vaddr + span:
            return roff + (rva - vaddr)
    raise RuntimeError(f"RVA 0x{rva:x} does not fall inside any PE section")


def verify_base_pe_security(pe_bytes: bytes, slot_file_off: int) -> None:
    if pe_bytes[:2] != b"MZ":
        raise RuntimeError("Base PE missing MZ header")
    pe_off = struct.unpack_from("<I", pe_bytes, 0x3C)[0]
    if pe_bytes[pe_off : pe_off + 4] != b"PE\x00\x00":
        raise RuntimeError("Base PE missing PE signature")
    machine = struct.unpack_from("<H", pe_bytes, pe_off + 4)[0]
    if machine != 0x8664:
        raise RuntimeError(f"Base PE machine is 0x{machine:x}, expected 0x8664 (AMD64)")
    num_sec = struct.unpack_from("<H", pe_bytes, pe_off + 6)[0]
    opt_sz = struct.unpack_from("<H", pe_bytes, pe_off + 20)[0]
    opt_magic = struct.unpack_from("<H", pe_bytes, pe_off + 24)[0]
    if opt_magic != 0x020B:
        raise RuntimeError(f"Base PE optional magic is 0x{opt_magic:x}, expected 0x020B (PE32+)")
    dll_chars = struct.unpack_from("<H", pe_bytes, pe_off + 24 + 70)[0]
    if (dll_chars & REQUIRED_DLL_CHARS) != REQUIRED_DLL_CHARS:
        raise RuntimeError(f"Base PE missing required security flags: DllCharacteristics=0x{dll_chars:04x}")
    size_of_hdrs = struct.unpack_from("<I", pe_bytes, pe_off + 24 + 60)[0]
    sec_tbl = pe_off + 24 + opt_sz
    free_hdr = size_of_hdrs - (sec_tbl + num_sec * 40)
    if free_hdr < 3 * 40:
        raise RuntimeError(f"Base PE has only {free_hdr} free header bytes, need 120 for 3 sections")
    for i in range(num_sec):
        off = sec_tbl + i * 40
        chars = struct.unpack_from("<I", pe_bytes, off + 36)[0]
        if (chars & 0x80000000) and (chars & 0x20000000):
            raise RuntimeError(f"Base PE section {i} is RWX (chars=0x{chars:08x})")
    slot_bytes = pe_bytes[slot_file_off : slot_file_off + len(EXPECTED_NOP_SLED)]
    if slot_bytes != EXPECTED_NOP_SLED:
        raise RuntimeError(
            f"Base PE entry slot at file offset 0x{slot_file_off:x} is {slot_bytes.hex()}, "
            f"expected {EXPECTED_NOP_SLED.hex()}"
        )


def _find_or_compile_runtime_objs(
    cc: str, runtime_dir: Path, work_dir: Path
) -> tuple[Path, Path]:
    """Locate prebuilt -O2 runtime objects (.obj or .o) or compile them in work_dir."""
    for ext in (".obj", ".o"):
        rt_obj = runtime_dir / f"freak_runtime_o2{ext}"
        llvm_rt_obj = runtime_dir / f"freak_llvm_runtime_noui_o2{ext}"
        if rt_obj.is_file() and llvm_rt_obj.is_file():
            return rt_obj, llvm_rt_obj
    rt_c = runtime_dir / "freak_runtime.c"
    llvm_rt_c = runtime_dir / "freak_llvm_runtime.c"
    if not rt_c.is_file() or not llvm_rt_c.is_file():
        raise FileNotFoundError(f"Missing runtime objects and sources in {runtime_dir}")
    rt_obj = work_dir / "freak_runtime_o2.o"
    llvm_rt_obj = work_dir / "freak_llvm_runtime_noui_o2.o"
    common = ["-c", "-O2", "-w", "-D_CRT_SECURE_NO_WARNINGS", "-I", str(runtime_dir)]
    subprocess.run([cc, *common, str(rt_c), "-o", str(rt_obj)], check=True)
    subprocess.run([cc, *common, str(llvm_rt_c), "-o", str(llvm_rt_obj)], check=True)
    return rt_obj, llvm_rt_obj


def read_runtime_api_marker(runtime_dir: Path) -> str:
    marker = runtime_dir / "freak_runtime_api"
    if not marker.is_file():
        raise FileNotFoundError(f"Missing runtime API marker: {marker}")
    value = marker.read_text(encoding="utf-8").strip()
    if not value:
        raise RuntimeError(f"Empty runtime API marker: {marker}")
    return value


def build_base_pe(cc: str, runtime_dir: Path, out_dir: Path, runtime_api: str = "") -> tuple[Path, Path, str, str]:
    cc_path = Path(cc)
    nm_path = cc_path.parent / ("llvm-nm.exe" if cc_path.suffix.lower() == ".exe" else "llvm-nm")
    if not nm_path.is_file():
        raise FileNotFoundError(f"Missing llvm-nm beside compiler: {nm_path}")
    if not runtime_api:
        runtime_api = read_runtime_api_marker(runtime_dir)

    out_dir.mkdir(parents=True, exist_ok=True)
    out_exe = out_dir / "freak_rt_noui_base.exe"
    out_sym = out_dir / "freak_rt_noui_base.sym"

    with tempfile.TemporaryDirectory(prefix=".freak-base-pe-", dir=out_dir) as td:
        tdir = Path(td)
        staged_exe = tdir / out_exe.name
        staged_sym = tdir / out_sym.name
        rt_obj, llvm_rt_obj = _find_or_compile_runtime_objs(cc, runtime_dir, tdir)
        syms = collect_runtime_symbols(str(nm_path), [rt_obj, llvm_rt_obj])

        stub_lines = [
            "#include <math.h>",
            "#include <stdarg.h>",
            "#include <stdint.h>",
            "#include <stdio.h>",
            "#include <string.h>",
            "",
            "/* 8-byte NOP trampoline patched in memory before publishing the final PE. */",
            '__attribute__((noinline, naked, aligned(16))) int __freak_user_main_slot(int argc, char **argv) {',
            '    __asm__ volatile (".byte 0x90,0x90,0x90,0x90,0x90,0x90,0x90,0x90\\n\\t"',
            '                      "xorl %eax, %eax\\n\\t"',
            '                      "ret\\n\\t");',
            "}",
            "",
            "/* Direct .text forwarding thunks for UCRT symbols referenced by LLVM IR. */",
            "__attribute__((noinline)) int __freak_base_puts(const char *s) { return puts(s); }",
            "__attribute__((noinline)) size_t __freak_base_strlen(const char *s) { return strlen(s); }",
            "__attribute__((noinline)) double __freak_base_fmod(double a, double b) { return fmod(a, b); }",
            "__attribute__((noinline)) int __freak_base_printf(const char *fmt, ...) {",
            "    va_list ap; va_start(ap, fmt); int r = vprintf(fmt, ap); va_end(ap); return r;",
            "}",
            "",
        ]
        for s in syms:
            stub_lines.append(f"extern void {s}(void);")
        stub_lines.append("static const void * const volatile __freak_rt_keep[] = {")
        for s in syms:
            stub_lines.append(f"    (const void *)&{s},")
        stub_lines.extend([
            "    (const void *)&__freak_base_puts,",
            "    (const void *)&__freak_base_strlen,",
            "    (const void *)&__freak_base_fmod,",
            "    (const void *)&__freak_base_printf,",
            "};",
            "int main(int argc, char **argv) {",
            "    if (!__freak_rt_keep[0]) return 127;",
            "    return __freak_user_main_slot(argc, argv);",
            "}",
        ])

        entry_c = tdir / "entry.c"
        base_map = tdir / "base.map"
        entry_c.write_text("\n".join(stub_lines) + "\n", encoding="utf-8")
        subprocess.run(
            [
                cc, "-O2", "-w", str(entry_c),
                str(rt_obj), str(llvm_rt_obj),
                "-lws2_32", "-lm",
                "-Wl,--dynamicbase",
                "-Wl,--high-entropy-va",
                "-Wl,--nxcompat",
                "-Wl,--strip-all",
                f"-Wl,--Map={base_map}",
                "-o", str(staged_exe),
            ],
            check=True,
        )
        sym_rvas = parse_lld_map(base_map)

        pe_bytes = staged_exe.read_bytes()
        slot_rva = sym_rvas.get("__freak_user_main_slot", 0)
        if slot_rva == 0:
            raise RuntimeError("Could not locate __freak_user_main_slot in linker map")
        slot_file_off = rva_to_file_offset(pe_bytes, slot_rva)
        verify_base_pe_security(pe_bytes, slot_file_off)

        base_sha = hashlib.sha256(pe_bytes).hexdigest()

        # Map every runtime symbol + CRT alias -> RVA
        export_map: dict[str, int] = {}
        for s in syms:
            rva = sym_rvas.get(s, 0)
            if rva == 0:
                raise RuntimeError(f"Runtime symbol {s} missing from linker map")
            export_map[s] = rva
        for alias, target in (
            ("puts", "__freak_base_puts"),
            ("strlen", "__freak_base_strlen"),
            ("fmod", "__freak_base_fmod"),
            ("printf", "__freak_base_printf"),
        ):
            rva = sym_rvas.get(target, 0)
            if rva == 0:
                raise RuntimeError(f"CRT thunk {target} missing from linker map")
            export_map[alias] = rva

        sym_lines = [
            "FREAK-RT-BASE-V1",
            f"runtime_api {runtime_api}",
            f"base_sha256 {base_sha}",
            f"entry_slot_rva {slot_rva:x}",
            f"entry_slot_file_off {slot_file_off:x}",
        ]
        for name in sorted(export_map):
            sym_lines.append(f"sym {name} {export_map[name]:x}")
        manifest = ("\n".join(sym_lines) + "\n").encode("utf-8")
        staged_sym.write_bytes(manifest)
        manifest_sha = hashlib.sha256(manifest).hexdigest()
        # Both outputs are validated before touching the destination. Each
        # rename is atomic, not the pair: a mixed pair fails digest validation.
        staged_exe.replace(out_exe)
        staged_sym.replace(out_sym)
    return out_exe, out_sym, base_sha, manifest_sha


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cc", required=True)
    ap.add_argument("--runtime-dir", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--runtime-api", default="", help="Defaults to <runtime-dir>/freak_runtime_api")
    args = ap.parse_args()
    exe, sym, sha, manifest_sha = build_base_pe(args.cc, args.runtime_dir, args.out_dir, args.runtime_api)
    print(f"Built {exe} ({exe.stat().st_size:,} bytes, sha256={sha[:16]}...) + {sym}")
    print(f"Manifest SHA-256: {manifest_sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
