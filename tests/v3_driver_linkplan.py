#!/usr/bin/env python3
"""Verify Wave 2 consolidated Clang preflight, authenticated linkplan-v1,
direct ld.lld linking, selective Win32 UI linking, and security invariants."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
RECORD_SCHEMA = "freak-linkplan-v1"
EXPECTED_RECORD_FIELDS = 14
HASH_FILE_LIMIT = 64 * 1024 * 1024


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


PACKAGED_LINK = "Linking packaged Windows runtime objects"
DIRECT_LINK = PACKAGED_LINK + " (direct lld)"


def assert_packaged_link(result: subprocess.CompletedProcess[str]) -> None:
    output = result.stdout
    assert PACKAGED_LINK in output, output
    assert "retrying with runtime sources" not in output and "Compiling native binary" not in output, output


def assert_direct_link(result: subprocess.CompletedProcess[str]) -> None:
    assert_packaged_link(result)
    assert DIRECT_LINK in result.stdout and result.stdout.count(PACKAGED_LINK) == 1, result.stdout


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def linkplan_record_digest(fields_0_to_12: list[str]) -> str:
    body = "\n".join(fields_0_to_12) + "\n"
    return hashlib.sha256((f"{RECORD_SCHEMA}|record|{body}").encode("utf-8")).hexdigest()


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


def build_win_bundle(clang: str, runtime: Path, env: dict[str, str], extended: bool = True) -> None:
    common = ["-w", "-D_CRT_SECURE_NO_WARNINGS", "-I", str(runtime)]
    jobs = [
        ("freak_runtime.c", "freak_runtime.obj", ["-O0"]),
        ("freak_llvm_runtime.c", "freak_llvm_runtime.obj", ["-O0", "-DFREAK_HAS_UI"]),
        ("ui/win32_backend.c", "freak_ui_win32.obj", ["-O2"]),
    ]
    if extended:
        jobs.extend(
            [
                ("freak_runtime.c", "freak_runtime_o2.obj", ["-O2"]),
                ("freak_llvm_runtime.c", "freak_llvm_runtime_o2.obj", ["-O2", "-DFREAK_HAS_UI"]),
                ("freak_llvm_runtime.c", "freak_llvm_runtime_noui.obj", ["-O0"]),
                ("freak_llvm_runtime.c", "freak_llvm_runtime_noui_o2.obj", ["-O2"]),
            ]
        )
    for src_rel, obj_name, extra in jobs:
        run(
            [clang, "-c", str(runtime / src_rel), *common, *extra, "-o", str(runtime / obj_name)],
            cwd=runtime,
            env=env,
        )


def remove_win_bundle_objs(runtime: Path) -> None:
    for p in runtime.glob("*.obj"):
        p.unlink()
    for p in runtime.glob("*.o"):
        p.unlink()


def inspect_doctor(installed: Path, work: Path, base_env: dict[str, str]) -> tuple[bool, str]:
    doc = run([str(installed), "doctor", "--json"], work, base_env, expect_ok=False)
    try:
        data = json.loads(doc.stdout)
    except json.JSONDecodeError:
        return ("in-process IRBuilder" in (doc.stdout + doc.stderr), "")
    checks = data.get("checks", {})
    ib = checks.get("irbuilder", {})
    cl = checks.get("clang", {})
    return (bool(ib.get("linked")), str(cl.get("executable") or ""))


def detect_mingw_direct_lld(clang: str, work: Path, env: dict[str, str]) -> bool:
    if os.name != "nt" or not clang:
        return False
    clang_path = Path(clang)
    if not clang_path.is_file():
        return False
    if clang_path.stat().st_size > HASH_FILE_LIMIT:
        return False
    probe = run(
        [clang, "-###", "-g", "-x", "c", "-O0", "nul", "-o", "freak-probe.exe"],
        work,
        env,
        expect_ok=False,
    )
    text = probe.stdout + probe.stderr
    return "ld.lld" in text.lower() and '"i386pep"' in text


def test_cross_platform(installed: Path, work: Path, base_env: dict[str, str], has_irbuilder: bool) -> None:
    exe_ext = ".exe" if os.name == "nt" else ""
    src = work / "hello.fk"
    src.write_text('task main() {\r\n    say "WAVE2_OK"\r\n}\r\n', encoding="utf-8")

    # 1. Single-probe build across IRBuilder (--llvm), --llvm-text, and --c at O0 and O2.
    trace_env = dict(base_env, FREAK_IRBUILDER_TRACE="1")
    for label, flags, expect_ib in (
        ("llvm-o0", ["--O0"], True),
        ("llvm-o2", ["--O2"], True),
        ("llvm-text-o0", ["--llvm-text", "--O0"], False),
        ("c-o0", ["--c", "--O0"], False),
    ):
        out = work / f"hello_{label}{exe_ext}"
        res = run([str(installed), "build", str(src), *flags, "-o", str(out)], work, trace_env)
        assert out.is_file(), f"{label} did not produce {out}\n{res.stdout}\n{res.stderr}"
        if has_irbuilder and expect_ib:
            assert "irbuilder: irbuilder" in res.stdout, (label, res.stdout)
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

    # 4. freak run cache separation across FREAK_DIRECT_LINK=off and FREAK_RUNTIME_BUNDLE=off.
    run_dir = work / "run_sep"
    run_dir.mkdir(parents=True, exist_ok=True)
    run_src = run_dir / "app.fk"
    run_src.write_text('task main() {\n    say "RUN_SEP_OK"\n}\n', encoding="utf-8")
    run_default = dict(base_env)
    run_default.pop("FREAK_DIRECT_LINK", None)
    run_default.pop("FREAK_RUNTIME_BUNDLE", None)
    r1 = run([str(installed), "run", str(run_src), "--O0"], run_dir, run_default)
    assert "RUN_SEP_OK" in r1.stdout, r1.stdout
    cache_sidecar = run_dir / f"app{exe_ext}.freak-run-cache"
    assert cache_sidecar.is_file(), f"missing run cache sidecar {cache_sidecar}"
    fp_default = cache_sidecar.read_text(encoding="utf-8").strip()

    r2 = run([str(installed), "run", str(run_src), "--O0"], run_dir, dict(run_default, FREAK_DIRECT_LINK="off"))
    assert "RUN_SEP_OK" in r2.stdout, r2.stdout
    fp_nodirect = cache_sidecar.read_text(encoding="utf-8").strip()
    assert fp_nodirect != fp_default, "FREAK_DIRECT_LINK=off must separate freak run cache fingerprint"
    print("PASS freak run cache separation for FREAK_DIRECT_LINK=off", flush=True)


def test_windows_universal(
    installed: Path, payload: Path, work: Path, base_env: dict[str, str], clang: str
) -> None:
    # 1. P0-1 regression: FREAK_CLANG with embedded quote + cmd metacharacters must never execute a shell.
    inj_dir = work / "p0_injection"
    inj_dir.mkdir(parents=True, exist_ok=True)
    canary = inj_dir / "pwned.txt"
    inj_src = inj_dir / "hello.fk"
    inj_src.write_text('task main() { say "NO_SHELL" }\n', encoding="utf-8")
    inj_env = dict(base_env)
    inj_env["FREAK_CLANG"] = 'nope" & echo PWNED>pwned.txt & rem '
    inj = run(
        [str(installed), "build", str(inj_src), "--O0", "-o", str(inj_dir / "out.exe")],
        inj_dir,
        inj_env,
        expect_ok=False,
    )
    assert inj.returncode != 0, f"expected failure for injected FREAK_CLANG\n{inj.stdout}\n{inj.stderr}"
    assert not canary.exists(), f"P0-1 regression: cmd.exe executed FREAK_CLANG metacharacters and created {canary}"
    print("PASS Windows P0-1 FREAK_CLANG metacharacter injection blocked (shell-free)", flush=True)

    # 2. Standard 3-file release bundle (no _noui / _o2) works for both --llvm and --c.
    runtime = payload / "runtime"
    remove_win_bundle_objs(runtime)
    build_win_bundle(clang, runtime, base_env, extended=False)
    env = dict(base_env, FREAK_CLANG=clang)
    src = work / "std3.fk"
    src.write_text('task main() { say "STD3_OK" }\n', encoding="utf-8")
    for label, flags in (("llvm", ["--O0"]), ("c", ["--c", "--O0"])):
        out = work / f"std3_{label}.exe"
        r = run([str(installed), "build", str(src), *flags, "-o", str(out)], work, env)
        assert_packaged_link(r)
        assert run([str(out)], work, env).stdout.strip() == "STD3_OK", label
    print("PASS Windows standard 3-file release bundle (--llvm and --c)", flush=True)

    # 3. Positive UI builds (`use std::ui`, bare `ui::`, and whitespace-separated `ui ::`
    # across both `--llvm` and `--c`) link freak_ui_win32.obj even when the 7-file noui
    # bundle is installed.
    build_win_bundle(clang, runtime, base_env, extended=True)
    ui_env = dict(env, FREAK_IRBUILDER_TRACE="1")
    for label, code in (
        ("use-std-ui", 'use std::ui\ntask main() {\n    ui::poll_events(0)\n    say "UI_USE_OK"\n}\n'),
        ("bare-ui", 'task main() {\n    ui::poll_events(0)\n    say "UI_BARE_OK"\n}\n'),
        ("bare-ui-ws", 'task main() {\n    ui :: poll_events(0)\n    say "UI_WS_OK"\n}\n'),
        ("bare-ui-comment", 'task main() {\n    ui -- gap\n      :: poll_events(0)\n    say "UI_CMT_OK"\n}\n'),
        ("interp-ui", 'task main() {\n    say "{ui::poll_events(0)}_UI_INTERP_OK"\n}\n'),
        ("interp-ui-ws", 'task main() {\n    say "{ui :: poll_events(0)}_UI_INTERP_WS_OK"\n}\n'),
        ("extern-freak-ui", 'use std::ffi\nextern [C] { task freak_ui_poll_events(wait_ms: c_isize) -> c_isize }\ntask main() {\n    pilot _ = freak_ui_poll_events(0)\n    say "UI_EXTERN_OK"\n}\n'),
        ("aliased-extern-ui", 'use std::ffi\nextern [C] { @link_name("freak_ui_poll_events") task poll(wait_ms: c_isize) -> c_isize }\ntask main() {\n    pilot _ = poll(0)\n    say "UI_EXTERN_OK"\n}\n'),
    ):
        ui_src = work / f"{label}.fk"
        ui_src.write_text(code, encoding="utf-8")
        for backend, flags in (("llvm", ["--O0"]), ("c", ["--c", "--O0"])):
            out_ui = work / f"{label}_{backend}.exe"
            r_ui = run([str(installed), "build", str(ui_src), *flags, "-o", str(out_ui)], work, ui_env)
            assert_packaged_link(r_ui)
            assert any(line.startswith("linkplan: Win32 UI runtime ") and line.endswith("freak_ui_win32.obj")
                       for line in r_ui.stdout.splitlines()), (label, backend, r_ui.stdout)
            assert run([str(out_ui)], work, env).stdout.strip().endswith("_OK"), (label, backend, r_ui.stdout)
    print("PASS Windows positive UI builds (use std::ui, bare ui::, whitespace ui ::, interpolation, and extern freak_ui_* across --llvm/--c)", flush=True)


def test_windows_synthetic_fallback_and_cfg(
    installed: Path, payload: Path, work: Path, base_env: dict[str, str], clang: str
) -> None:
    """Test direct ld.lld silent fallback (P2-1) and .cfg edit in-place refresh (P1-4)
    using a tiny compiled C toolchain shim beside real clang."""
    shim_tc = work / "shim_tc"
    shim_bin = shim_tc / "bin"
    shim_lib = shim_tc / "lib"
    shim_bin.mkdir(parents=True, exist_ok=True)
    shim_lib.mkdir(parents=True, exist_ok=True)
    # Create a real empty archive/object placeholder inside shim_tc/lib for token validation.
    crt_obj = shim_lib / "crt2.o"
    crt_obj.write_bytes(b"\x00" * 64)
    cfg_main = shim_bin / "x86_64-w64-windows-gnu.cfg"
    cfg_inc = shim_bin / "common inc.cfg"
    cfg_inc.write_text("# comment\n-fuse-ld=lld\n", encoding="utf-8")
    # Exercise P1-3: quoted include with space + inline # inside quoted arg!
    cfg_main.write_text('"-DFOO=a # b" "@./common inc.cfg"\n', encoding="utf-8")

    # Failing ld.lld.exe: exits 1 cleanly without printing anything.
    ld_c = work / "shim_lld.c"
    ld_c.write_text("int main(void) { return 1; }\n", encoding="utf-8")
    shim_lld = shim_bin / "ld.lld.exe"
    run([clang, "-O0", str(ld_c), "-o", str(shim_lld)], work, base_env)

    # Probe real clang's cc1 spec once so shim clang prints an authentic cc1 line.
    real_probe = run(
        [clang, "-###", "-c", "-x", "c", "-O0", "nul", "-o", "nul"],
        work,
        base_env,
    )
    cc1_triple = "x86_64-w64-windows-gnu"
    cc1_cpu = "x86-64"
    for line in (real_probe.stdout + "\n" + real_probe.stderr).splitlines():
        if '"-cc1"' in line and '"-triple"' in line:
            parts = line.split('"')
            for idx in range(len(parts) - 2):
                if parts[idx] == "-triple":
                    cc1_triple = parts[idx + 2]
                if parts[idx] == "-target-cpu":
                    cc1_cpu = parts[idx + 2]
            break

    shim_clang = shim_bin / "clang.exe"
    shim_clang_c = work / "shim_clang.c"
    shim_clang_c.write_text(
        r'''#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <process.h>

int main(int argc, char **argv) {
    int is_probe = 0;
    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "-###") == 0) is_probe = 1;
    }
    if (is_probe) {
        const char *hi_cfg = getenv("SHIM_CFG_HI");
        FILE *fhi = hi_cfg ? fopen(hi_cfg, "rb") : NULL;
        fprintf(stderr, "clang version 22.1.0\n");
        if (fhi) {
            fclose(fhi);
            fprintf(stderr, "Configuration file: %s\n", hi_cfg);
        } else {
            fprintf(stderr, "Configuration file: %s\n", getenv("SHIM_CFG_MAIN"));
        }
        const char *extra_l = getenv("SHIM_EXTRA_L");
        fprintf(stderr, " \"%s\" \"-cc1\" \"-triple\" \"%s\" \"-target-cpu\" \"%s\" \"-mrelocation-model\" \"pic\" \"-o\" \"C:\\\\temp\\\\probe.o\"\n",
                getenv("SHIM_CLANG_SELF"), getenv("SHIM_TRIPLE"), getenv("SHIM_CPU"));
        if (extra_l && extra_l[0]) {
            fprintf(stderr, " \"%s\" \"-m\" \"i386pep\" \"-L%s\" \"-L%s\" \"%s\" \"C:\\\\temp\\\\probe.o\" \"-o\" \"freak-linkplan-probe.exe\" \"-lmingw32\"\n",
                    getenv("SHIM_LLD_SELF"), getenv("SHIM_LIB_DIR"), extra_l, getenv("SHIM_CRT_OBJ"));
        } else {
            fprintf(stderr, " \"%s\" \"-m\" \"i386pep\" \"-L%s\" \"%s\" \"C:\\\\temp\\\\probe.o\" \"-o\" \"freak-linkplan-probe.exe\" \"-lmingw32\"\n",
                    getenv("SHIM_LLD_SELF"), getenv("SHIM_LIB_DIR"), getenv("SHIM_CRT_OBJ"));
        }
        return 0;
    }
    const char *real_clang = getenv("SHIM_REAL_CLANG");
    const char **new_argv = (const char **)malloc((size_t)(argc + 1) * sizeof(char *));
    char **owned = (char **)malloc((size_t)argc * sizeof(char *));
    for (int i = 0; i < argc; ++i) {
        const char *s = (i == 0) ? real_clang : argv[i];
        size_t len = strlen(s);
        int need_q = (len == 0);
        for (size_t k = 0; k < len && !need_q; ++k) {
            if (s[k] == ' ' || s[k] == '\t' || s[k] == '"') need_q = 1;
        }
        if (!need_q) {
            owned[i] = NULL;
            new_argv[i] = s;
        } else {
            char *buf = (char *)malloc(len * 2 + 4);
            size_t pos = 0;
            buf[pos++] = '"';
            size_t bs = 0;
            for (size_t k = 0; k < len; ++k) {
                if (s[k] == '\\') {
                    bs++;
                } else if (s[k] == '"') {
                    for (size_t b = 0; b < bs * 2 + 1; ++b) buf[pos++] = '\\';
                    buf[pos++] = '"';
                    bs = 0;
                } else {
                    for (size_t b = 0; b < bs; ++b) buf[pos++] = '\\';
                    bs = 0;
                    buf[pos++] = s[k];
                }
            }
            for (size_t b = 0; b < bs * 2; ++b) buf[pos++] = '\\';
            buf[pos++] = '"';
            buf[pos] = '\0';
            owned[i] = buf;
            new_argv[i] = buf;
        }
    }
    new_argv[argc] = NULL;
    int rc = (int)_spawnv(_P_WAIT, real_clang, (const char *const *)new_argv);
    for (int i = 0; i < argc; ++i) free(owned[i]);
    free(owned);
    free(new_argv);
    return rc;
}
''',
        encoding="utf-8",
    )
    run([clang, "-O0", str(shim_clang_c), "-o", str(shim_clang)], work, base_env)

    cache_home = work / "shim_localappdata"
    cache_home.mkdir(parents=True, exist_ok=True)
    shim_env = dict(base_env)
    shim_env["LOCALAPPDATA"] = str(cache_home)
    shim_env["FREAK_CLANG"] = str(shim_clang)
    shim_env["SHIM_REAL_CLANG"] = clang
    shim_env["SHIM_CLANG_SELF"] = shim_clang.as_posix()
    shim_env["SHIM_LLD_SELF"] = shim_lld.as_posix()
    shim_env["SHIM_CFG_MAIN"] = str(cfg_main)
    cfg_hi = shim_bin / "x86_64-w64-windows-gnu-clang.cfg"
    shim_env["SHIM_CFG_HI"] = str(cfg_hi)
    opt_absent_lib = shim_tc / "opt_absent_lib"
    shim_env["SHIM_EXTRA_L"] = opt_absent_lib.as_posix()
    shim_env["SHIM_LIB_DIR"] = shim_lib.as_posix()
    shim_env["SHIM_CRT_OBJ"] = crt_obj.as_posix()
    shim_env["SHIM_TRIPLE"] = cc1_triple
    shim_env["SHIM_CPU"] = cc1_cpu

    src = work / "shim_app.fk"
    src.write_text('task main() { say "FALLBACK_OK" }\n', encoding="utf-8")
    out1 = work / "shim_app1.exe"
    r1 = run([str(installed), "build", str(src), "--O0", "-o", str(out1)], work, shim_env)
    # Direct ld.lld ran (and exited 1), then fell back silently to Clang with ZERO MISSION FAILED!
    assert "Linking packaged Windows runtime objects (direct lld)" in r1.stdout, r1.stdout
    assert PACKAGED_LINK in r1.stdout.splitlines(), r1.stdout
    assert_packaged_link(r1)
    assert "MISSION FAILED" not in r1.stdout and "MISSION FAILED" not in r1.stderr, (r1.stdout, r1.stderr)
    assert run([str(out1)], work, base_env).stdout.strip() == "FALLBACK_OK"

    # Verify linkplan-v1 record was written (proving P1-3 parsed "@./common inc.cfg" + inline '#'!).
    lp_root = cache_home / "freak" / "cache" / "linkplan-v1"
    recs = list(lp_root.glob("*/record"))
    assert len(recs) == 1, f"expected 1 shim linkplan-v1 record, found {recs}"
    rec1 = recs[0].read_text(encoding="utf-8").splitlines()
    assert len(rec1) == EXPECTED_RECORD_FIELDS, rec1
    cfg_sha_before = rec1[6]
    assert len(cfg_sha_before) == 64, cfg_sha_before

    # P1-4 + P1-3 regression: edit the quoted included .cfg file and rebuild.
    # The cache entry must invalidate AND refresh atomically in place (not stay wedged)!
    cfg_inc.write_text("# comment edited\n-fuse-ld=lld\n", encoding="utf-8")
    out2 = work / "shim_app2.exe"
    run([str(installed), "build", str(src), "--O0", "-o", str(out2)], work, shim_env)
    assert run([str(out2)], work, base_env).stdout.strip() == "FALLBACK_OK"
    rec2 = recs[0].read_text(encoding="utf-8").splitlines()
    assert len(rec2) == EXPECTED_RECORD_FIELDS, rec2
    assert rec2[6] != cfg_sha_before, "P1-3/P1-4 regression: editing included .cfg did not refresh linkplan-v1 record"
    # Higher-priority config selection regression: add <triple>-clang.cfg beside the
    # original config WITHOUT touching the original file; cache must invalidate and
    # switch to the higher-priority config in place!
    cfg_hi.write_text("# higher-priority target+driver config\n-fuse-ld=lld\n", encoding="utf-8")
    out3 = work / "shim_app3.exe"
    run([str(installed), "build", str(src), "--O0", "-o", str(out3)], work, shim_env)
    assert run([str(out3)], work, base_env).stdout.strip() == "FALLBACK_OK"
    rec3 = recs[0].read_text(encoding="utf-8").splitlines()
    assert len(rec3) == EXPECTED_RECORD_FIELDS, rec3
    assert "x86_64-w64-windows-gnu-clang.cfg" in rec3[5].lower(), (
        f"Config-selection regression: adding higher-priority .cfg did not invalidate linkplan-v1!\nREC3={rec3}"
    )
    assert rec3[6] != rec2[6], "Config-selection regression: cfg_sha did not update for higher-priority .cfg"
    # Absent -L preservation + escape rejection regression:
    # 1. Verify opt_absent_lib was PRESERVED in r_prefix (not silently omitted).
    assert "opt_absent_lib" in rec3[11].lower(), (
        f"Absent -L regression: missing search dir was silently dropped from prefix!\nREC3={rec3}"
    )
    # 2. Populate opt_absent_lib inside shim_tc -> still valid & passed to ld.lld.
    opt_absent_lib.mkdir(parents=True, exist_ok=True)
    out4 = work / "shim_app4.exe"
    r4 = run([str(installed), "build", str(src), "--O0", "-o", str(out4)], work, shim_env)
    assert "Linking packaged Windows runtime objects (direct lld)" in r4.stdout, r4.stdout
    assert run([str(out4)], work, base_env).stdout.strip() == "FALLBACK_OK"
    # 3. Relative -L (cwd-dependent) must NOT produce a cached direct-lld plan!
    rel_cache = work / "shim_rel_localappdata"
    rel_cache.mkdir(parents=True, exist_ok=True)
    rel_env = dict(shim_env, LOCALAPPDATA=str(rel_cache), SHIM_EXTRA_L="rel_libs")
    out5 = work / "shim_app5.exe"
    r5 = run([str(installed), "build", str(src), "--O0", "-o", str(out5)], work, rel_env)
    assert "(direct lld)" not in r5.stdout, f"cwd-relative -L must not use direct lld:\n{r5.stdout}"
    assert run([str(out5)], work, base_env).stdout.strip() == "FALLBACK_OK"
    # 4. Warm-cache junction-retargeting regression: preserve original -L<junction> in the
    # cached plan, accept live retargeting inside tc_root, and fail closed when retargeted
    # outside tc_root.
    lib_v1 = shim_tc / "lib_v1"
    lib_v2 = shim_tc / "lib_v2"
    lib_out = work / "outside_lib"
    lib_v1.mkdir(parents=True, exist_ok=True)
    lib_v2.mkdir(parents=True, exist_ok=True)
    lib_out.mkdir(parents=True, exist_ok=True)
    lib_junc = shim_tc / "lib_junc"
    mk_lj = run(["cmd", "/c", "mklink", "/J", str(lib_junc), str(lib_v1)], work, base_env, expect_ok=False)
    if mk_lj.returncode == 0 and lib_junc.is_dir():
        try:
            lj_cache = work / "shim_lj_localappdata"
            lj_cache.mkdir(parents=True, exist_ok=True)
            lj_env = dict(shim_env, LOCALAPPDATA=str(lj_cache), SHIM_EXTRA_L=lib_junc.as_posix(),
                          FREAK_IRBUILDER_TRACE="1")
            out6 = work / "shim_app6.exe"
            r6 = run([str(installed), "build", str(src), "--O0", "-o", str(out6)], work, lj_env)
            assert "Linking packaged Windows runtime objects (direct lld)" in r6.stdout, r6.stdout
            lj_recs = list((lj_cache / "freak" / "cache" / "linkplan-v1").glob("*/record"))
            assert len(lj_recs) == 1, lj_recs
            lj_rec = lj_recs[0].read_text(encoding="utf-8").splitlines()
            assert "lib_junc" in lj_rec[11].lower() and "lib_v1" not in lj_rec[11].lower(), (
                f"Junction path regression: cached plan replaced original junction with target!\nREC={lj_rec}"
            )
            # Retarget junction to lib_v2 (inside shim_tc): direct lld stays valid and uses lib_junc -> lib_v2.
            os.rmdir(lib_junc)
            run(["cmd", "/c", "mklink", "/J", str(lib_junc), str(lib_v2)], work, base_env)
            out7 = work / "shim_app7.exe"
            r7 = run([str(installed), "build", str(src), "--O0", "-o", str(out7)], work, lj_env)
            assert DIRECT_LINK in r7.stdout and "linkplan: cache hit" in r7.stdout, r7.stdout
            assert_packaged_link(r7)
            # Retarget junction OUTSIDE shim_tc: live validation must reject direct lld and fall back cleanly.
            os.rmdir(lib_junc)
            run(["cmd", "/c", "mklink", "/J", str(lib_junc), str(lib_out)], work, base_env)
            out8 = work / "shim_app8.exe"
            r8 = run([str(installed), "build", str(src), "--O0", "-o", str(out8)], work, lj_env)
            assert "(direct lld)" not in r8.stdout, f"Out-of-tree retargeted junction must reject direct lld:\n{r8.stdout}"
            assert run([str(out8)], work, base_env).stdout.strip() == "FALLBACK_OK"
        finally:
            try:
                os.rmdir(lib_junc)
            except OSError as exc:
                print(f"INFO lib_junc cleanup deferred to TemporaryDirectory: {exc}", flush=True)
    print("PASS direct ld.lld silent fallback, quoted .cfg closure, higher-priority .cfg, absent -L, cwd-relative -L, and junction retargeting", flush=True)


def test_windows_mingw_linkplan_and_direct_lld(
    installed: Path, payload: Path, work: Path, base_env: dict[str, str], clang: str, has_irbuilder: bool
) -> None:
    runtime = payload / "runtime"
    build_win_bundle(clang, runtime, base_env, extended=True)

    cache_home = work / "localappdata"
    cache_home.mkdir(parents=True, exist_ok=True)
    env = dict(base_env)
    env["LOCALAPPDATA"] = str(cache_home)
    env["FREAK_CLANG"] = clang
    env["FREAK_IRBUILDER_TRACE"] = "1"

    src = work / "console.fk"
    src.write_text('task main() {\n    say "DIRECT_LLD_OK"\n}\n', encoding="utf-8")

    # 1. Cold build populates authenticated 14-field linkplan-v1 record and links directly with ld.lld.
    out0 = work / "console_cold.exe"
    r_cold = run([str(installed), "build", str(src), "--O0", "-o", str(out0)], work, env)
    assert_direct_link(r_cold)
    if has_irbuilder:
        assert "irbuilder: irbuilder" in r_cold.stdout, r_cold.stdout
    assert run([str(out0)], work, env).stdout.strip() == "DIRECT_LLD_OK"

    lp_root = cache_home / "freak" / "cache" / "linkplan-v1"
    records = list(lp_root.glob("*/record"))
    assert len(records) == 1, f"Expected 1 linkplan-v1 record, found {records}"
    rec_path = records[0]
    original_lines = rec_path.read_text(encoding="utf-8").splitlines()
    assert len(original_lines) == EXPECTED_RECORD_FIELDS, (
        f"Expected {EXPECTED_RECORD_FIELDS} fields, got {len(original_lines)}: {original_lines}"
    )
    assert original_lines[0] == RECORD_SCHEMA, original_lines[0]
    assert original_lines[9].lower().endswith("ld.lld.exe"), original_lines[9]
    assert original_lines[13] == linkplan_record_digest(original_lines[:13]), "record self-integrity digest mismatch"
    print("PASS cold Windows build populates authenticated 14-field linkplan-v1", flush=True)

    # 2. Prime the O2 key separately, then test both warm keys.
    assert_direct_link(run([str(installed), "build", str(src), "--O2", "-o",
                            str(work / "console_prime_o2.exe")], work, env))
    for opt in ("0", "2"):
        out_w = work / f"console_warm_o{opt}.exe"
        rw = run([str(installed), "build", str(src), f"--O{opt}", "-o", str(out_w)], work, env)
        assert_direct_link(rw)
        assert "linkplan: cache hit" in rw.stdout, rw.stdout
        assert run([str(out_w)], work, env).stdout.strip() == "DIRECT_LLD_OK"
    print("PASS warm Windows O0/O2 direct ld.lld linking", flush=True)

    # 3. P3-2: Concurrent parallel warm builds read linkplan-v1 with zero lock contention.
    def par_build(idx: int) -> None:
        out_p = work / f"par_{idx}.exe"
        rp = run([str(installed), "build", str(src), "--O0", "-o", str(out_p)], work, env)
        assert_direct_link(rp)
        assert "linkplan: cache hit" in rp.stdout, (idx, rp.stdout)
        assert run([str(out_p)], work, env).stdout.strip() == "DIRECT_LLD_OK"

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(par_build, range(4)))
    print("PASS 4-way parallel warm linkplan-v1 reads (zero ownership.lock contention)", flush=True)

    # 4. Kill switches: FREAK_DIRECT_LINK=off and FREAK_RUNTIME_BUNDLE=off.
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

    # 5. Non-UI console builds (including a string literal containing "ui::disabled")
    # with the noui bundle succeed directly via ld.lld without linking freak_ui_win32.obj
    # or falling back to runtime sources.
    ui_obj = runtime / "freak_ui_win32.obj"
    saved_ui = ui_obj.read_bytes()
    str_ui_src = work / "console_str_ui.fk"
    str_ui_src.write_text('task main() {\n    say "ui::disabled"\n}\n', encoding="utf-8")
    try:
        ui_obj.write_bytes(b"NOT A VALID COFF OBJECT")
        for label, fk_src, expected_out in (
            ("console", src, "DIRECT_LLD_OK"),
            ("str-literal-ui", str_ui_src, "ui::disabled"),
        ):
            out_noui = work / f"console_noui_{label}.exe"
            r_noui = run([str(installed), "build", str(fk_src), "--O0", "-o", str(out_noui)], work, env)
            assert "Linking packaged Windows runtime objects (direct lld)" in r_noui.stdout, (label, r_noui.stdout)
            assert r_noui.stdout.count("Linking packaged Windows runtime objects") == 1, (label, r_noui.stdout)
            assert "retrying with runtime sources" not in r_noui.stdout, (label, r_noui.stdout)
            assert "Compiling native binary" not in r_noui.stdout, (label, r_noui.stdout)
            assert run([str(out_noui)], work, env).stdout.strip() == expected_out, label
    finally:
        ui_obj.write_bytes(saved_ui)
    print("PASS selective Win32 UI linking omits freak_ui_win32.obj without fallback (incl. string literal 'ui::disabled')", flush=True)

    # 6. Real FFI link= / --lib-dir bypasses direct ld.lld cleanly and links via Clang driver.
    ffi_dir = work / "ffi_lib"
    ffi_dir.mkdir(parents=True, exist_ok=True)
    ffi_c = ffi_dir / "wave2ffi.c"
    ffi_c.write_text("int wave2_add42(int x) { return x + 42; }\n", encoding="utf-8")
    ffi_obj = ffi_dir / "wave2ffi.o"
    run([clang, "-c", "-O0", str(ffi_c), "-o", str(ffi_obj)], ffi_dir, env)
    llvm_ar = Path(clang).parent / "llvm-ar.exe"
    assert llvm_ar.is_file(), f"missing llvm-ar.exe next to {clang}"
    ffi_archive = ffi_dir / "libwave2ffi.a"
    run([str(llvm_ar), "rcs", str(ffi_archive), str(ffi_obj)], ffi_dir, env)
    ffi_src = work / "ffi_probe.fk"
    ffi_src.write_text(
        'use std::ffi\nextern [C, link="wave2ffi"] { task wave2_add42(v: c_int) -> c_int }\ntask main() { say wave2_add42(35) }\n',
        encoding="utf-8",
    )
    out_ffi = work / "ffi_probe.exe"
    r_ffi = run(
        [str(installed), "build", str(ffi_src), "--O0", f"--lib-dir={ffi_dir}", "-o", str(out_ffi)],
        work,
        env,
    )
    assert "Linking packaged Windows runtime objects" in r_ffi.stdout, r_ffi.stdout
    assert "(direct lld)" not in r_ffi.stdout, f"FFI link= build must bypass direct lld:\n{r_ffi.stdout}"
    assert run([str(out_ffi)], work, env).stdout.strip() == "77"
    print("PASS native FFI extern [C, link=...] bypasses direct ld.lld and links via Clang", flush=True)

    # 7. P1-1 Scoop-style NTFS junction test: clang accessed through a junction must still
    # canonicalize -L directories inside real tc_root and link directly with ld.lld.
    real_tc_root = Path(clang).resolve().parent.parent
    junc_dir = work / "scoop_current"
    mkj = run(["cmd", "/c", "mklink", "/J", str(junc_dir), str(real_tc_root)], work, env, expect_ok=False)
    if mkj.returncode == 0 and (junc_dir / "bin" / "clang.exe").is_file():
        try:
            junc_cache = work / "junc_localappdata"
            junc_cache.mkdir(parents=True, exist_ok=True)
            junc_env = dict(env, LOCALAPPDATA=str(junc_cache), FREAK_CLANG=str(junc_dir / "bin" / "clang.exe"))
            out_junc = work / "console_junc.exe"
            rj = run([str(installed), "build", str(src), "--O0", "-o", str(out_junc)], work, junc_env)
            assert "Linking packaged Windows runtime objects (direct lld)" in rj.stdout, rj.stdout
            assert run([str(out_junc)], work, junc_env).stdout.strip() == "DIRECT_LLD_OK"
            print("PASS P1-1 Scoop-style NTFS junction canonicalizes -L inside tc_root", flush=True)
        finally:
            try:
                os.rmdir(junc_dir)
            except OSError as exc:
                print(f"INFO junction cleanup deferred to TemporaryDirectory: {exc}", flush=True)

    # 8. Comprehensive poison-rejection tests (incl. P1-2 sibling .exe, cc1_spec-only, cleared .cfg,
    # and P1-4 in-place refresh verification).
    cmd_exe = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "cmd.exe"
    cmd_sha = sha256_file(cmd_exe) if cmd_exe.is_file() else "0" * 64
    sibling_exe = Path(clang).resolve()  # clang.exe lives in the exact same bin/ dir as ld.lld.exe!
    sibling_sha = sha256_file(sibling_exe)

    poison_cases: list[tuple[str, list[str], bool]] = []
    # (a) Tampered ld.lld SHA-256 (with recomputed record digest to test live binary hash!)
    c1 = list(original_lines[:13])
    c1[10] = ("0" if c1[10][0] != "0" else "1") + c1[10][1:]
    c1[8] = "invalid-poison-triple;poison-cpu;;pic"
    poison_cases.append(("tampered-lld-sha256", c1, True))
    # (b) Injected linker script -T evil.ld in prefix (recomputed digest -> token allowlist rejects)
    c2 = list(original_lines[:13])
    c2[11] = c2[11] + "\t-T\tevil.ld"
    poison_cases.append(("injected-linker-script", c2, True))
    # (c) Injected response file @C:/evil.rsp in suffix (recomputed digest -> token allowlist rejects)
    c3 = list(original_lines[:13])
    c3[12] = c3[12] + "\t@C:/evil.rsp"
    poison_cases.append(("injected-response-file", c3, True))
    # (d) Foreign executable (cmd.exe with valid SHA-256) as linker
    c4 = list(original_lines[:13])
    c4[9] = str(cmd_exe)
    c4[10] = cmd_sha
    poison_cases.append(("foreign-linker-exe", c4, True))
    # (e) P1-2: Sibling .exe in clang's own bin/ dir with valid SHA-256 & valid record digest!
    c5 = list(original_lines[:13])
    c5[9] = str(sibling_exe)
    c5[10] = sibling_sha
    poison_cases.append(("sibling-exe-as-linker", c5, True))
    # (f) P1-2: Mutated ONLY r_cc1_spec without touching any binary hash (record digest rejects)
    c6 = list(original_lines[:13])
    c6[8] = "invalid-poison-triple;poison-cpu;;pic"
    poison_cases.append(("tampered-cc1-spec-only", c6, False))
    # (g) P1-2: Cleared r_cfg_files & r_cfg_sha even with recomputed record digest (default-cfg check rejects)
    if original_lines[5]:
        c7 = list(original_lines[:13])
        c7[5] = ""
        c7[6] = ""
        poison_cases.append(("cleared-cfg-fields", c7, True))
    # (h) Tampered .cfg closure SHA-256 with recomputed record digest (live .cfg hash rejects)
    c8 = list(original_lines[:13])
    if c8[5]:
        c8[6] = ("0" if c8[6][0] != "0" else "1") + c8[6][1:]
    else:
        c8[6] = "a" * 64
    poison_cases.append(("tampered-cfg-closure-sha256", c8, True))

    for label, bad_payload, recompute_rec_sha in poison_cases:
        rec_sha = linkplan_record_digest(bad_payload) if recompute_rec_sha else original_lines[13]
        rec_path.write_text("\n".join(bad_payload + [rec_sha]) + "\n", encoding="utf-8")
        out_p = work / f"poison_{label}.exe"
        rp = run([str(installed), "build", str(src), "--O0", "-o", str(out_p)], work, env)
        if has_irbuilder:
            assert "irbuilder: irbuilder" in rp.stdout, (label, rp.stdout)
        assert "IRBuilder stumbled" not in rp.stdout and "IRBuilder stumbled" not in rp.stderr, (
            label,
            rp.stdout,
            rp.stderr,
        )
        assert run([str(out_p)], work, env).stdout.strip() == "DIRECT_LLD_OK", label
        # P1-4: Verify the poisoned record was automatically refreshed in place!
        refreshed = rec_path.read_text(encoding="utf-8").splitlines()
        assert refreshed == original_lines, (
            f"P1-4 regression: {label} did not refresh stale record in place!\nGOT: {refreshed}\nEXP: {original_lines}"
        )
        print(f"  PASS poison rejected + refreshed in place: {label}", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("freak", type=Path)
    ap.add_argument("--clang", default="")
    ap.add_argument("--require-direct-lld", action="store_true")
    args = ap.parse_args()

    if args.require_direct_lld and os.name != "nt":
        ap.error("--require-direct-lld requires Windows")
    clang_override = ""
    if args.clang:
        if os.path.dirname(args.clang):
            candidate = Path(args.clang).resolve()
            clang_override = str(candidate) if candidate.is_file() else ""
        else:
            clang_override = shutil.which(args.clang) or ""
            if clang_override:
                clang_override = str(Path(clang_override).resolve())
        if not clang_override:
            ap.error(f"--clang does not name an available executable: {args.clang}")
    freak = args.freak.resolve()
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    env.pop("FREAK_HOME", None)
    if clang_override:
        env["FREAK_CLANG"] = clang_override
    with tempfile.TemporaryDirectory(prefix="freak-driver-linkplan-") as td:
        work = Path(td).resolve()
        payload = work / "payload"
        installed = copy_payload(freak, payload)
        has_irbuilder, doctor_clang = inspect_doctor(installed, work, env)
        clang = clang_override or env.get("FREAK_CLANG") or doctor_clang or shutil.which("clang") or ""
        test_cross_platform(installed, work, env, has_irbuilder)
        if os.name == "nt":
            assert clang, "Windows linkplan test requires Clang (pass --clang or set FREAK_CLANG/PATH)"
            test_windows_universal(installed, payload, work, env, clang)
            test_windows_synthetic_fallback_and_cfg(installed, payload, work, env, clang)
            is_mingw = detect_mingw_direct_lld(clang, work, env)
            if args.require_direct_lld:
                assert is_mingw, f"--require-direct-lld set but {clang} is not <=64 MiB MinGW ld.lld"
            if is_mingw:
                test_windows_mingw_linkplan_and_direct_lld(installed, payload, work, env, clang, has_irbuilder)
            else:
                print(
                    f"INFO skipping live MinGW direct-lld tests on non-MinGW/oversized Windows Clang ({clang})",
                    flush=True,
                )

    print("V3.5 DRIVER LINKPLAN & DIRECT LINK GATE: PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
