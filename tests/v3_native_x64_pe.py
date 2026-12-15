#!/usr/bin/env python3
"""Verify Wave 3 optional direct Win64 x86-64 PE32+ O0 backend (x64pe),
PE32+ security hardening, semantics parity, tamper rejection, and fallbacks."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
BASE_PE_BUILDER = ROOT / "tools/build_native_base_pe.py"


def run(
    cmd: list[str],
    cwd: Path,
    env: dict[str, str],
    expect_ok: bool = True,
    timeout: int = 180,
) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if expect_ok and res.returncode != 0:
        raise RuntimeError(
            f"Command failed ({res.returncode}): {cmd}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res


def copy_payload(freak: Path, dest: Path) -> Path:
    shutil.copytree(ROOT / "freakc/runtime", dest / "runtime")
    shutil.copytree(ROOT / "third_party/llhttp", dest / "runtime/third_party/llhttp")
    shutil.copytree(ROOT / "std", dest / "std")
    bin_dir = dest / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    exe_name = "freak.exe" if os.name == "nt" else "freak"
    installed = bin_dir / exe_name
    shutil.copy2(freak, installed)
    llvm_dll = freak.parent.parent / "runtime" / "LLVM-C.dll"
    if llvm_dll.is_file():
        shutil.copy2(llvm_dll, dest / "runtime" / "LLVM-C.dll")
    return installed


def inspect_doctor(installed: Path, work: Path, env: dict[str, str]) -> tuple[bool, str]:
    doc = run([str(installed), "doctor", "--json"], work, env, expect_ok=False)
    try:
        data = json.loads(doc.stdout)
    except json.JSONDecodeError:
        return (False, "")
    checks = data.get("checks", {})
    return (bool(checks.get("irbuilder", {}).get("linked")), str(checks.get("clang", {}).get("executable") or ""))


def verify_pe_security(exe_path: Path) -> None:
    data = exe_path.read_bytes()
    assert data[:2] == b"MZ", f"{exe_path}: missing MZ"
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    assert data[pe_off : pe_off + 4] == b"PE\x00\x00", f"{exe_path}: missing PE sig"
    machine = struct.unpack_from("<H", data, pe_off + 4)[0]
    num_sec = struct.unpack_from("<H", data, pe_off + 6)[0]
    opt_sz = struct.unpack_from("<H", data, pe_off + 20)[0]
    opt_magic = struct.unpack_from("<H", data, pe_off + 24)[0]
    dll_chars = struct.unpack_from("<H", data, pe_off + 24 + 70)[0]
    assert machine == 0x8664, f"{exe_path}: machine=0x{machine:x}"
    assert opt_magic == 0x020B, f"{exe_path}: opt_magic=0x{opt_magic:x}"
    assert dll_chars & 0x0040, f"{exe_path}: missing DYNAMIC_BASE (ASLR)"
    assert dll_chars & 0x0020, f"{exe_path}: missing HIGH_ENTROPY_VA"
    assert dll_chars & 0x0100, f"{exe_path}: missing NX_COMPAT (DEP)"
    sec_tbl = pe_off + 24 + opt_sz
    sec_map: dict[str, int] = {}
    for i in range(num_sec):
        off = sec_tbl + i * 40
        name = data[off : off + 8].rstrip(b"\0").decode("ascii", "replace")
        chars = struct.unpack_from("<I", data, off + 36)[0]
        assert not ((chars & 0x80000000) and (chars & 0x20000000)), (
            f"{exe_path}: section {name} is RWX (0x{chars:08x})"
        )
        sec_map[name] = chars
    assert sec_map.get(".ftext") == 0x60000020, f"bad .ftext chars: {sec_map.get('.ftext')}"
    assert sec_map.get(".frdata") == 0x40000040, f"bad .frdata chars: {sec_map.get('.frdata')}"
    assert sec_map.get(".fdata") == 0xC0000040, f"bad .fdata chars: {sec_map.get('.fdata')}"


def test_cross_platform_inert(installed: Path, work: Path, base_env: dict[str, str], has_irbuilder: bool) -> None:
    exe_ext = ".exe" if os.name == "nt" else ""
    src = work / "hello_inert.fk"
    src.write_text('task main() {\n    say "X64PE_INERT_OK"\n}\n', encoding="utf-8")
    out = work / f"hello_inert{exe_ext}"
    trace_env = dict(base_env, FREAK_IRBUILDER_TRACE="1")
    res = run([str(installed), "build", str(src), "--O0", "-o", str(out)], work, trace_env)
    assert "irbuilder: x64pe" not in res.stdout, f"x64pe activated without base PE:\n{res.stdout}"
    if has_irbuilder:
        assert "irbuilder: irbuilder" in res.stdout, res.stdout
    assert run([str(out)], work, base_env).stdout.strip() == "X64PE_INERT_OK"

    # FREAK_FAST_X64=off separates freak run cache fingerprints cleanly on all platforms.
    rdir = work / "run_sep"
    rdir.mkdir(parents=True, exist_ok=True)
    rsrc = rdir / "app.fk"
    rsrc.write_text('task main() {\n    say "RUN_X64_OK"\n}\n', encoding="utf-8")
    r1 = run([str(installed), "run", str(rsrc), "--O0"], rdir, base_env)
    assert "RUN_X64_OK" in r1.stdout, r1.stdout
    sidecar = rdir / f"app{exe_ext}.freak-run-cache"
    fp1 = sidecar.read_text(encoding="utf-8").strip()
    r2 = run([str(installed), "run", str(rsrc), "--O0"], rdir, dict(base_env, FREAK_FAST_X64="off"))
    assert "RUN_X64_OK" in r2.stdout, r2.stdout
    fp2 = sidecar.read_text(encoding="utf-8").strip()
    assert fp1 != fp2, "FREAK_FAST_X64=off must separate freak run cache fingerprints"
    print("PASS cross-platform inertness (no base PE) & freak run cache separation", flush=True)


def can_build_mingw_base_pe(clang: str, work: Path, env: dict[str, str]) -> bool:
    if os.name != "nt" or not clang:
        return False
    cc_path = Path(clang)
    if not cc_path.is_file():
        return False
    nm_path = cc_path.parent / "llvm-nm.exe"
    if not nm_path.is_file():
        return False
    probe = run(
        [clang, "-###", "-g", "-x", "c", "-O0", "nul", "-o", "freak-probe.exe"],
        work,
        env,
        expect_ok=False,
    )
    text = probe.stdout + probe.stderr
    return "ld.lld" in text.lower() and '"i386pep"' in text


def test_windows_x64pe(
    installed: Path, payload: Path, work: Path, base_env: dict[str, str], clang: str, has_irbuilder: bool
) -> None:
    runtime = payload / "runtime"
    run(
        [sys.executable, "-u", str(BASE_PE_BUILDER), "--cc", clang, "--runtime-dir", str(runtime), "--out-dir", str(runtime)],
        work,
        base_env,
    )
    assert (runtime / "freak_rt_noui_base.exe").is_file()
    assert (runtime / "freak_rt_noui_base.sym").is_file()
    # CI is the producer: pin the fixture once, before testing any copies.
    manifest_sha = hashlib.sha256((runtime / "freak_rt_noui_base.sym").read_bytes()).hexdigest()
    print("PASS built and pinned freak_rt_noui_base.exe + .sym test fixture", flush=True)

    no_clang = str(work / "nonexistent-x64pe-verify" / "clang.exe")
    x64_env = dict(base_env, FREAK_CLANG=no_clang, FREAK_IRBUILDER_TRACE="1",
                   FREAK_X64PE_MANIFEST_SHA256=manifest_sha)
    llvm_env = dict(base_env, FREAK_CLANG=clang, FREAK_FAST_X64="off", FREAK_IRBUILDER_TRACE="1")

    # 1. Zero-Clang hello build + PE32+ security check.
    hello_fk = work / "hello_x64.fk"
    hello_fk.write_text('task main() {\n    say "X64PE_HELLO_OK"\n}\n', encoding="utf-8")
    hello_exe = work / "hello_x64.exe"
    r_hello = run([str(installed), "build", str(hello_fk), "--O0", "-o", str(hello_exe)], work, x64_env)
    assert "irbuilder: x64pe" in r_hello.stdout, r_hello.stdout
    verify_pe_security(hello_exe)
    assert run([str(hello_exe)], work, base_env).stdout.strip() == "X64PE_HELLO_OK"
    print("PASS zero-Clang hello build via x64pe + PE32+ ASLR/HIGH_ENTROPY_VA/DEP/0-RWX", flush=True)

    # 2. Semantics parity vs LLVM IRBuilder (incl. 10-arg stack calls, recursion, phi2,
    # wrapping arithmetic, logical shift, rotate, 64-bit hex literals, NaN fcmp, ByteBuffer).
    sem_fk = work / "sem_stress.fk"
    sem_fk.write_text(
        """pilot g_counter: int = 10

task sum10(a: int, b: int, c: int, d: int, e: int, f: int, g: int, h: int, i: int, j: int) -> int {
    give back a + b * 2 + c * 3 + d * 4 + e * 5 + f * 6 + g * 7 + h * 8 + i * 9 + j * 10
}

task fib(n: int) -> int {
    if n <= 1 { give back n }
    give back fib(n - 1) + fib(n - 2)
}

task side_effect(v: int) -> bool {
    g_counter += v
    give back v > 0
}

task main() -> void {
    pilot s10 = sum10(1, 2, 3, 4, 5, 6, 7, 8, 9, 10)
    pilot f10 = fib(10)
    pilot sc1 = (1 == 2) and side_effect(100)
    pilot sc2 = (1 == 1) or side_effect(200)
    pilot sc3 = (1 == 1) and side_effect(5)
    pilot bw = ((1 << 5) | 7) ^ 3
    pilot sar = (0 - 16) >> 2
    pilot all_ones: int = 0xFFFFFFFFFFFFFFFF
    pilot max_i64: int = 9223372036854775807
    pilot lshr_val = all_ones.shr_logical(60)
    pilot wrap_add = max_i64.wrapping_add(1)
    pilot rot_l = (0x0123456789ABCDEF).rotate_left(8)
    pilot rot_r = rot_l.rotate_right(8)
    pilot fa: num = 7.5
    pilot fb: num = 2.0
    pilot fsum = fa + fb
    pilot fdiff = fa - fb
    pilot fprod = fa * fb
    pilot fdiv = fa / fb
    pilot fnan: num = (0.0) / (0.0)
    pilot fcmp_ok = (fa > fb) and (fb < fa) and (fa >= 7.5) and (fb <= 2.0) and (fa != fb) and (fdiff == 5.5) and (fnan != fnan) and not (fnan == fnan) and not (fnan < 1.0) and not (fnan > 1.0)
    pilot d1 = (0 - 17) / 5
    pilot r1 = (0 - 17) % 5
    pilot bb: ByteBuffer = ByteBuffer::with_capacity(4)
    bb.write_byte(65)
    bb.write_byte(66)
    bb.set_byte(1, 90)
    pilot b0 = bb.byte_at(0)
    pilot b1 = bb.byte_at(1)
    bb.release()
    say word_from_int(s10) + "|" + word_from_int(f10) + "|" + word_from_int(g_counter) + "|" + word_from_int(bw) + "|" + word_from_int(sar) + "|" + word_from_int(lshr_val) + "|" + word_from_int(wrap_add) + "|" + word_from_bool(rot_r == 0x0123456789ABCDEF) + "|" + word_from_int(d1) + "|" + word_from_int(r1) + "|" + word_from_bool(sc1) + "|" + word_from_bool(sc2) + "|" + word_from_bool(sc3) + "|" + word_from_bool(fcmp_ok) + "|" + fsum.to_fixed(1) + "|" + fprod.to_fixed(1) + "|" + fdiv.to_fixed(2) + "|" + word_from_int(b0) + "|" + word_from_int(b1)
}
""",
        encoding="utf-8",
    )
    sem_x64 = work / "sem_x64.exe"
    sem_llvm = work / "sem_llvm.exe"
    r_sx = run([str(installed), "build", str(sem_fk), "--O0", "-o", str(sem_x64)], work, x64_env)
    assert "irbuilder: x64pe" in r_sx.stdout, r_sx.stdout
    verify_pe_security(sem_x64)
    r_sl = run([str(installed), "build", str(sem_fk), "--O0", "-o", str(sem_llvm)], work, llvm_env)
    assert "irbuilder: x64pe" not in r_sl.stdout, r_sl.stdout
    out_x = run([str(sem_x64)], work, base_env).stdout.strip()
    out_l = run([str(sem_llvm)], work, base_env).stdout.strip()
    assert out_x == out_l, f"Semantics mismatch: x64={out_x!r} vs llvm={out_l!r}"
    print(f"PASS semantics parity vs LLVM (incl. 64-bit hex, lshr/rotate/wrapping, NaN, ByteBuffer): {out_x}", flush=True)

    # 3. Checked signed overflow trap + div-by-zero trap + >4 KB stack probe (zero Clang).
    ovf_fk = work / "ovf.fk"
    ovf_fk.write_text(
        'task add_it(a: int, b: int) -> int { give back a + b }\ntask main() { say word_from_int(add_it(9223372036854775807, 1)) }\n',
        encoding="utf-8",
    )
    ovf_exe = work / "ovf.exe"
    r_ovf = run([str(installed), "build", str(ovf_fk), "--O0", "-o", str(ovf_exe)], work, x64_env)
    assert "irbuilder: x64pe" in r_ovf.stdout
    rr_ovf = run([str(ovf_exe)], work, base_env, expect_ok=False)
    assert rr_ovf.returncode != 0 and "integer overflow in addition" in rr_ovf.stderr, rr_ovf.stderr

    div0_fk = work / "div0.fk"
    div0_fk.write_text(
        'task div_it(a: int, b: int) -> int { give back a / b }\ntask main() { say word_from_int(div_it(42, 0)) }\n',
        encoding="utf-8",
    )
    div0_exe = work / "div0.exe"
    r_d0 = run([str(installed), "build", str(div0_fk), "--O0", "-o", str(div0_exe)], work, x64_env)
    assert "irbuilder: x64pe" in r_d0.stdout
    rr_d0 = run([str(div0_exe)], work, base_env, expect_ok=False)
    assert rr_d0.returncode != 0 and "division by zero" in rr_d0.stderr, rr_d0.stderr

    bs_lines = ["task big_frame(x: int) -> int {"]
    for i in range(600):
        bs_lines.append(f"    pilot v{i}: int = x + {i}")
    bs_lines.append("    give back v0 + v299 + v599")
    bs_lines.append("}")
    bs_lines.append("task main() { say word_from_int(big_frame(10)) }")
    bs_fk = work / "big_stack.fk"
    bs_fk.write_text("\n".join(bs_lines) + "\n", encoding="utf-8")
    bs_exe = work / "big_stack.exe"
    r_bs = run([str(installed), "build", str(bs_fk), "--O0", "-o", str(bs_exe)], work, x64_env)
    assert "irbuilder: x64pe" in r_bs.stdout
    verify_pe_security(bs_exe)
    assert run([str(bs_exe)], work, base_env).stdout.strip() == str(10 + 309 + 609)
    print("PASS checked overflow trap, div-by-zero trap, and >4 KB Win64 stack probe (600 locals)", flush=True)

    # 4. Security tamper rejection: 1-byte PE flip, wrong runtime_api, unknown .sym line, broken ABI gate.
    fallback_env = dict(x64_env, FREAK_CLANG=clang)
    for label, pin in (("absent", None), ("malformed", "not-a-digest"), ("wrong", "0" * 64)):
        untrusted = dict(fallback_env)
        if pin is None:
            untrusted.pop("FREAK_X64PE_MANIFEST_SHA256")
        else:
            untrusted["FREAK_X64PE_MANIFEST_SHA256"] = pin
        out = work / f"pin_{label}.exe"
        res = run([str(installed), "build", str(hello_fk), "--O0", "-o", str(out)], work, untrusted)
        assert "irbuilder: x64pe" not in res.stdout, res.stdout
        assert run([str(out)], work, base_env).stdout.strip() == "X64PE_HELLO_OK"

    # 4a. 1-byte flip in freak_rt_noui_base.exe
    t1 = work / "tamper_pe"
    shutil.copytree(payload, t1)
    pe_bytes = bytearray((t1 / "runtime/freak_rt_noui_base.exe").read_bytes())
    pe_bytes[-17] ^= 0xFF
    (t1 / "runtime/freak_rt_noui_base.exe").write_bytes(bytes(pe_bytes))
    out_t1 = work / "t1.exe"
    rt1 = run([str(t1 / "bin/freak.exe"), "build", str(hello_fk), "--O0", "-o", str(out_t1)], work, fallback_env)
    assert "irbuilder: x64pe" not in rt1.stdout, rt1.stdout
    if has_irbuilder:
        assert "irbuilder: irbuilder" in rt1.stdout, rt1.stdout
    assert run([str(out_t1)], work, base_env).stdout.strip() == "X64PE_HELLO_OK"

    # 4b. Mismatched runtime_api in .sym
    t2 = work / "tamper_api"
    shutil.copytree(payload, t2)
    sym_p = t2 / "runtime/freak_rt_noui_base.sym"
    api_val = (t2 / "runtime/freak_runtime_api").read_text(encoding="utf-8").strip()
    sym_p.write_text(sym_p.read_text(encoding="utf-8").replace(api_val, api_val + "-tampered"), encoding="utf-8")
    out_t2 = work / "t2.exe"
    rt2 = run([str(t2 / "bin/freak.exe"), "build", str(hello_fk), "--O0", "-o", str(out_t2)], work, fallback_env)
    assert "irbuilder: x64pe" not in rt2.stdout, rt2.stdout
    assert run([str(out_t2)], work, base_env).stdout.strip() == "X64PE_HELLO_OK"

    # 4c. Unknown trailing line in .sym rejected (strict parser)
    t3 = work / "tamper_sym_line"
    shutil.copytree(payload, t3)
    sym3 = t3 / "runtime/freak_rt_noui_base.sym"
    sym3.write_bytes(sym3.read_bytes() + b"unexpected_field 1234\n")
    bad_schema_env = dict(fallback_env, FREAK_X64PE_MANIFEST_SHA256=hashlib.sha256(sym3.read_bytes()).hexdigest())
    out_t3 = work / "t3.exe"
    rt3 = run([str(t3 / "bin/freak.exe"), "build", str(hello_fk), "--O0", "-o", str(out_t3)], work, bad_schema_env)
    assert "irbuilder: x64pe" not in rt3.stdout, rt3.stdout
    assert run([str(out_t3)], work, base_env).stdout.strip() == "X64PE_HELLO_OK"

    # 4d. Broken ABI marker is STILL enforced even with an authentic base PE!
    t4 = work / "tamper_abi"
    shutil.copytree(payload, t4)
    (t4 / "runtime/freak_abi").write_text("freak-v3-abi-mismatch\n", encoding="utf-8")
    rt4 = run([str(t4 / "bin/freak.exe"), "build", str(hello_fk), "--O0", "-o", str(work / "t4.exe")], work, x64_env, expect_ok=False)
    assert rt4.returncode != 0 and "ABI MISMATCH" in (rt4.stdout + rt4.stderr), rt4.stdout + rt4.stderr
    print("PASS security tamper rejection (1-byte PE flip, runtime_api, unknown .sym line, ABI gate)", flush=True)

    # 5. Escape hatches & transparent fallbacks (O2, --llvm-text, --c, --size, FFI, UI).
    for label, flags, extra_env in (
        ("FREAK_FAST_X64=off", ["--O0"], {"FREAK_FAST_X64": "off"}),
        ("--O2", ["--O2"], {}),
        ("--llvm-text", ["--O0", "--llvm-text"], {}),
        ("FREAK_RUNTIME_BUNDLE=off", ["--O0"], {"FREAK_RUNTIME_BUNDLE": "off"}),
        ("--c", ["--c", "--O0"], {}),
    ):
        e = dict(fallback_env, **extra_env)
        out_eh = work / f"eh_{label.replace('=', '_').replace('-', '')}.exe"
        reh = run([str(installed), "build", str(hello_fk), *flags, "-o", str(out_eh)], work, e)
        assert "irbuilder: x64pe" not in reh.stdout, (label, reh.stdout)
        assert run([str(out_eh)], work, base_env).stdout.strip() == "X64PE_HELLO_OK", label

    # FFI fallback
    ffi_fk = work / "ffi_fb.fk"
    ffi_fk.write_text(
        'use std::ffi\nextern [C] { task abs(x: c_int) -> c_int }\ntask main() { say word_from_int(abs(0 - 42)) }\n',
        encoding="utf-8",
    )
    ffi_exe = work / "ffi_fb.exe"
    r_ffi = run([str(installed), "build", str(ffi_fk), "--O0", "-o", str(ffi_exe)], work, fallback_env)
    assert "irbuilder: x64pe" not in r_ffi.stdout, r_ffi.stdout
    assert run([str(ffi_exe)], work, base_env).stdout.strip() == "42"

    # UI fallback
    ui_fk = work / "ui_fb.fk"
    ui_fk.write_text('task main() {\n    ui::poll_events(0)\n    say "UI_FB_OK"\n}\n', encoding="utf-8")
    ui_exe = work / "ui_fb.exe"
    r_ui = run([str(installed), "build", str(ui_fk), "--O0", "-o", str(ui_exe)], work, fallback_env)
    assert "irbuilder: x64pe" not in r_ui.stdout, r_ui.stdout
    assert run([str(ui_exe)], work, base_env).stdout.strip() == "UI_FB_OK"
    print("PASS escape hatches & transparent fallbacks (FREAK_FAST_X64=off, O2, llvm-text, bundle=off, c, FFI, UI)", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("freak", type=Path)
    ap.add_argument("--clang", default="")
    ap.add_argument("--require-x64pe", action="store_true")
    args = ap.parse_args()

    freak = args.freak.resolve()
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    for key in ("FREAK_HOME", "FREAK_FAST_X64", "FREAK_X64PE_MANIFEST_SHA256"):
        env.pop(key, None)
    if args.require_x64pe and os.name != "nt":
        ap.error("--require-x64pe requires native Windows")

    with tempfile.TemporaryDirectory(prefix="freak-native-x64pe-") as td:
        work = Path(td).resolve()
        payload = work / "payload"
        installed = copy_payload(freak, payload)
        has_irbuilder, doctor_clang = inspect_doctor(installed, work, env)
        clang = args.clang or env.get("FREAK_CLANG") or doctor_clang or shutil.which("clang") or ""
        if args.clang:
            env["FREAK_CLANG"] = args.clang
        test_cross_platform_inert(installed, work, env, has_irbuilder)
        if os.name == "nt":
            eligible = can_build_mingw_base_pe(clang, work, env)
            if args.require_x64pe:
                assert eligible, f"--require-x64pe set but {clang} cannot build MinGW base PE"
            if eligible:
                test_windows_x64pe(installed, payload, work, env, clang, has_irbuilder)
            else:
                print(
                    f"INFO skipping live MinGW x64pe base-PE test on non-MinGW Windows Clang ({clang})",
                    flush=True,
                )

    print("V3.5 DIRECT WIN64 X64PE GATE: PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
