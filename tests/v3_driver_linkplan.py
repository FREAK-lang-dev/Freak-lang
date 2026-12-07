#!/usr/bin/env python3
"""Verify Wave 2 consolidated Clang preflight, authenticated linkplan-v1,
direct ld.lld linking, and selective Win32 UI runtime linking."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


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


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def build_win_bundle(clang: str, runtime: Path, env: dict[str, str]) -> None:
    common = ["-w", "-D_CRT_SECURE_NO_WARNINGS", "-I", str(runtime)]
    jobs = [
        ("freak_runtime.c", "freak_runtime.obj", ["-O0"]),
        ("freak_runtime.c", "freak_runtime_o2.obj", ["-O2"]),
        ("freak_llvm_runtime.c", "freak_llvm_runtime.obj", ["-O0", "-DFREAK_HAS_UI"]),
        ("freak_llvm_runtime.c", "freak_llvm_runtime_o2.obj", ["-O2", "-DFREAK_HAS_UI"]),
        ("freak_llvm_runtime.c", "freak_llvm_runtime_noui.obj", ["-O0"]),
        ("freak_llvm_runtime.c", "freak_llvm_runtime_noui_o2.obj", ["-O2"]),
        ("ui/win32_backend.c", "freak_ui_win32.obj", ["-O2"]),
    ]
    for src_rel, obj_name, extra in jobs:
        run(
            [clang, "-c", str(runtime / src_rel), *common, *extra, "-o", str(runtime / obj_name)],
            cwd=runtime,
            env=env,
        )


def test_cross_platform(installed: Path, work: Path, base_env: dict[str, str]) -> None:
    exe_ext = ".exe" if os.name == "nt" else ""
    src = work / "hello.fk"
    src.write_text('task main() {\r\n    say "WAVE2_OK"\r\n}\r\n', encoding="utf-8")

    # 1. Single-probe build across IRBuilder (--llvm), --llvm-text, and --c at O0 and O2.
    for label, flags in (
        ("llvm-o0", ["--O0"]),
        ("llvm-o2", ["--O2"]),
        ("llvm-text-o0", ["--llvm-text", "--O0"]),
        ("c-o0", ["--c", "--O0"]),
    ):
        out = work / f"hello_{label}{exe_ext}"
        res = run([str(installed), "build", str(src), *flags, "-o", str(out)], work, base_env)
        assert out.is_file(), f"{label} did not produce {out}\n{res.stdout}\n{res.stderr}"
        ran = run([str(out)], work, base_env)
        assert ran.stdout.strip() == "WAVE2_OK", (label, ran.stdout)
    print("PASS cross-platform single-probe builds (llvm O0/O2, llvm-text, c)", flush=True)

    # 2. Missing explicit FREAK_CLANG retains exact override-missing diagnostic.
    missing_env = dict(base_env)
    missing_clang = str(work / ("no-such-clang" + exe_ext))
    missing_env["FREAK_CLANG"] = missing_clang
    neg = run(
        [str(installed), "build", str(src), "--O0", "-o", str(work / f"fail{exe_ext}")],
        work,
        missing_env,
        expect_ok=False,
    )
    diag = neg.stdout + neg.stderr
    assert neg.returncode != 0 and "FREAK_CLANG is set to" in diag and "does not exist" in diag, diag
    print("PASS missing FREAK_CLANG preserves override-missing diagnostic", flush=True)

    # 3. Escape hatches work cleanly everywhere.
    for env_key in ("FREAK_DIRECT_LINK", "FREAK_TOOLCHAIN_CACHE", "FREAK_RUNTIME_BUNDLE"):
        hatched = dict(base_env)
        hatched[env_key] = "off"
        out = work / f"hatch_{env_key.lower()}{exe_ext}"
        run([str(installed), "build", str(src), "--O0", "-o", str(out)], work, hatched)
        ran = run([str(out)], work, hatched)
        assert ran.stdout.strip() == "WAVE2_OK", (env_key, ran.stdout)
    print("PASS escape hatches (FREAK_DIRECT_LINK, FREAK_TOOLCHAIN_CACHE, FREAK_RUNTIME_BUNDLE)", flush=True)


def test_windows_linkplan_and_direct_lld(
    installed: Path, payload: Path, work: Path, base_env: dict[str, str], clang: str
) -> None:
    runtime = payload / "runtime"
    build_win_bundle(clang, runtime, base_env)

    cache_home = work / "localappdata"
    cache_home.mkdir(parents=True, exist_ok=True)
    env = dict(base_env)
    env["LOCALAPPDATA"] = str(cache_home)
    env["FREAK_CLANG"] = clang

    src = work / "console.fk"
    src.write_text('task main() {\n    say "DIRECT_LLD_OK"\n}\n', encoding="utf-8")

    # 1. Cold build populates authenticated linkplan-v1 record and links directly with ld.lld.
    out0 = work / "console_cold.exe"
    r_cold = run([str(installed), "build", str(src), "--O0", "-o", str(out0)], work, env)
    assert "Linking packaged Windows runtime objects (direct lld)" in r_cold.stdout, r_cold.stdout
    assert run([str(out0)], work, env).stdout.strip() == "DIRECT_LLD_OK"

    lp_root = cache_home / "freak" / "cache" / "linkplan-v1"
    records = list(lp_root.glob("*/record"))
    assert len(records) == 1, f"Expected 1 linkplan-v1 record, found {records}"
    rec_path = records[0]
    original_lines = rec_path.read_text(encoding="utf-8").splitlines()
    assert len(original_lines) == 13, f"Expected 13 fields, got {len(original_lines)}: {original_lines}"
    assert original_lines[0] == "freak-linkplan-v1", original_lines[0]
    assert original_lines[9].lower().endswith("ld.lld.exe"), original_lines[9]
    print("PASS cold Windows build populates authenticated 13-field linkplan-v1", flush=True)

    # 2. Warm O0 and O2 builds hit linkplan-v1 and link directly with ld.lld.
    for opt in ("0", "2"):
        out_w = work / f"console_warm_o{opt}.exe"
        rw = run([str(installed), "build", str(src), f"--O{opt}", "-o", str(out_w)], work, env)
        assert "Linking packaged Windows runtime objects (direct lld)" in rw.stdout, rw.stdout
        assert run([str(out_w)], work, env).stdout.strip() == "DIRECT_LLD_OK"
    print("PASS warm Windows O0/O2 direct ld.lld linking", flush=True)

    # 3. FREAK_DIRECT_LINK=off forces Clang driver link; FREAK_RUNTIME_BUNDLE=off forces source link.
    env_nodirect = dict(env, FREAK_DIRECT_LINK="off")
    out_nd = work / "console_nodirect.exe"
    r_nd = run([str(installed), "build", str(src), "--O0", "-o", str(out_nd)], work, env_nodirect)
    assert "Linking packaged Windows runtime objects" in r_nd.stdout, r_nd.stdout
    assert "(direct lld)" not in r_nd.stdout, r_nd.stdout
    assert run([str(out_nd)], work, env_nodirect).stdout.strip() == "DIRECT_LLD_OK"

    env_nobundle = dict(env, FREAK_RUNTIME_BUNDLE="off")
    out_nb = work / "console_nobundle.exe"
    r_nb = run([str(installed), "build", str(src), "--O0", "-o", str(out_nb)], work, env_nobundle)
    assert "Compiling native binary" in r_nb.stdout, r_nb.stdout
    assert "Linking packaged Windows runtime objects" not in r_nb.stdout, r_nb.stdout
    assert run([str(out_nb)], work, env_nobundle).stdout.strip() == "DIRECT_LLD_OK"
    print("PASS FREAK_DIRECT_LINK=off and FREAK_RUNTIME_BUNDLE=off kill switches", flush=True)

    # 4. Non-UI console builds with noui bundle do NOT link freak_ui_win32.obj!
    ui_obj = runtime / "freak_ui_win32.obj"
    saved_ui = ui_obj.read_bytes()
    try:
        ui_obj.write_bytes(b"NOT A VALID COFF OBJECT")
        out_noui = work / "console_noui.exe"
        r_noui = run([str(installed), "build", str(src), "--O0", "-o", str(out_noui)], work, env)
        assert "Linking packaged Windows runtime objects (direct lld)" in r_noui.stdout, r_noui.stdout
        assert run([str(out_noui)], work, env).stdout.strip() == "DIRECT_LLD_OK"
    finally:
        ui_obj.write_bytes(saved_ui)
    print("PASS selective Win32 UI linking omits freak_ui_win32.obj for console apps", flush=True)

    # 5. Native FFI extern [C] bypasses direct ld.lld cleanly and links via Clang.
    ffi_src = work / "ffi_probe.fk"
    ffi_src.write_text(
        'use std::ffi\nextern [C] { task abs(v: c_int) -> c_int }\ntask main() { say abs(0 - 77) }\n',
        encoding="utf-8",
    )
    out_ffi = work / "ffi_probe.exe"
    r_ffi = run([str(installed), "build", str(ffi_src), "--O0", "-o", str(out_ffi)], work, env)
    assert run([str(out_ffi)], work, env).stdout.strip() == "77"
    print("PASS native FFI extern [C] links and runs cleanly", flush=True)

    # 6. Poison-rejection tests: tamper with cached linkplan-v1 record in 5 distinct ways.
    # Every poisoned record must fail closed (rejected by cli_lp_try_load_cache -> clean live re-probe).
    cmd_exe = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "cmd.exe"
    cmd_sha = sha256_file(cmd_exe) if cmd_exe.is_file() else "0" * 64

    poison_cases: list[tuple[str, list[str]]] = []
    # (a) Tampered ld.lld SHA-256
    c1 = list(original_lines)
    c1[10] = ("0" if c1[10][0] != "0" else "1") + c1[10][1:]
    poison_cases.append(("tampered-lld-sha256", c1))
    # (b) Injected linker script -T evil.ld in prefix
    c2 = list(original_lines)
    c2[11] = c2[11] + "\t-T\tevil.ld"
    poison_cases.append(("injected-linker-script", c2))
    # (c) Injected response file @C:/evil.rsp in suffix
    c3 = list(original_lines)
    c3[12] = c3[12] + "\t@C:/evil.rsp"
    poison_cases.append(("injected-response-file", c3))
    # (d) Foreign executable (cmd.exe with valid SHA-256!) as linker
    c4 = list(original_lines)
    c4[9] = str(cmd_exe)
    c4[10] = cmd_sha
    poison_cases.append(("foreign-linker-exe", c4))
    # (e) Tampered .cfg closure SHA-256 (if cfg exists) or injected trailing field
    c5 = list(original_lines)
    if c5[5]:
        c5[6] = ("0" if c5[6][0] != "0" else "1") + c5[6][1:]
    else:
        c5[6] = "a" * 64
    poison_cases.append(("tampered-cfg-closure-sha256", c5))

    for label, bad_lines in poison_cases:
        # Also set bad cc1_spec to prove the poisoned record was NOT accepted.
        bad_lines = list(bad_lines)
        bad_lines[8] = "invalid-poison-triple;poison-cpu;;pic"
        rec_path.write_text("\n".join(bad_lines) + "\n", encoding="utf-8")
        out_p = work / f"poison_{label}.exe"
        rp = run([str(installed), "build", str(src), "--O0", "-o", str(out_p)], work, env)
        # If the poisoned cc1_spec had been trusted, IRBuilder would have failed/stumbled!
        assert "IRBuilder stumbled" not in rp.stdout and "IRBuilder stumbled" not in rp.stderr, (
            label,
            rp.stdout,
            rp.stderr,
        )
        assert run([str(out_p)], work, env).stdout.strip() == "DIRECT_LLD_OK", label
        print(f"  PASS poison rejected: {label}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("freak", type=Path)
    ap.add_argument("--clang", default="")
    args = ap.parse_args()

    freak = args.freak.resolve()
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    env.pop("FREAK_HOME", None)
    clang = args.clang or env.get("FREAK_CLANG") or shutil.which("clang") or ""

    with tempfile.TemporaryDirectory(prefix="freak-driver-linkplan-") as td:
        work = Path(td).resolve()
        payload = work / "payload"
        installed = copy_payload(freak, payload)
        test_cross_platform(installed, work, env)
        if os.name == "nt":
            assert clang, "Windows linkplan test requires Clang (pass --clang or set FREAK_CLANG/PATH)"
            test_windows_linkplan_and_direct_lld(installed, payload, work, env, clang)

    print("V3.5 DRIVER LINKPLAN & DIRECT LINK GATE: PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
