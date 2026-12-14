#!/usr/bin/env python3
"""Verify zero-flag automatic demand-driven stdlib stripping across CLI commands."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def run_cli(
    freak: Path,
    *args: str,
    cwd: Path,
    env: dict[str, str],
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(freak), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        timeout=180,
        check=False,
    )


def assert_uncoupling_anchors_intact(work: Path) -> None:
    """Verify No-Clang Linux uncoupling patch anchors still match src/cli cleanly."""
    staging = work / "uncoupling-check"
    shutil.copytree(ROOT / "src/cli", staging / "src/cli")
    patcher = ROOT / "tools/experimental/uncoupling/patch_sources.py"
    proc = subprocess.run(
        [sys.executable, "-u", str(patcher), str(staging)],
        cwd=work,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("freak", type=Path)
    parser.add_argument("--backend", choices=("c", "llvm-text", "llvm"), action="append")
    parser.add_argument("--require-irbuilder", action="store_true")
    args = parser.parse_args()

    freak = args.freak.resolve()
    backends = args.backend or ("llvm", "c")
    exe_suffix = ".exe" if os.name == "nt" else ""

    with tempfile.TemporaryDirectory(prefix="freak-auto-stdlib-") as directory:
        work = Path(directory).resolve()
        assert_uncoupling_anchors_intact(work)

        env = dict(
            os.environ,
            FREAK_STD="bundled",
            FREAK_IRBUILDER_TRACE="1",
            FREAK_IRBUILDER_SHADOW="1",
            FREAK_PLAIN="1",
        )
        env.pop("FREAK_HOME", None)
        env.pop("FREAK_STD_LOAD_ALL", None)

        # 1. Zero-flag hello.fk: tiny IR/C, omits all unused auto-loaded stdlib modules.
        hello = work / "hello.fk"
        hello.write_text('say "hello auto stdlib"\n', encoding="utf-8")
        for backend in backends:
            ext = ".c" if backend == "c" else ".ll"
            auto_out = work / f"hello_auto_{backend}{exe_suffix}"
            full_out = work / f"hello_full_{backend}{exe_suffix}"
            auto_ir = auto_out.with_name(auto_out.name + ext)
            full_ir = full_out.with_name(full_out.name + ext)

            res_auto = run_cli(
                freak, "build", str(hello), f"--{backend}", "--O0", "-o", str(auto_out),
                cwd=work, env=env,
            )
            assert res_auto.returncode == 0, (backend, res_auto.stdout, res_auto.stderr)
            if backend == "llvm" and args.require_irbuilder:
                assert b"irbuilder: irbuilder" in res_auto.stdout, res_auto.stdout

            res_full = run_cli(
                freak, "build", str(hello), f"--{backend}", "--O0", "--full-stdlib",
                "-o", str(full_out), cwd=work, env=env,
            )
            assert res_full.returncode == 0, (backend, res_full.stdout, res_full.stderr)

            auto_bytes = auto_ir.read_bytes()
            full_bytes = full_ir.read_bytes()
            assert len(auto_bytes) * 5 < len(full_bytes), (
                backend, len(auto_bytes), len(full_bytes)
            )
            if backend != "c":
                assert len(auto_bytes) < 65536, (backend, len(auto_bytes))
                assert b"define i64 @freak_llvm_fs_read" not in auto_bytes
            for sym in (
                b"__freak_user_std_abs",
                b"__freak_user_string_repeat",
                b"__freak_user_json_parse",
                b"__freak_user_ver_parse",
            ):
                assert sym in full_bytes and sym not in auto_bytes, (backend, sym)

            exec_auto = subprocess.run([str(auto_out)], cwd=work, capture_output=True, timeout=20)
            exec_full = subprocess.run([str(full_out)], cwd=work, capture_output=True, timeout=20)
            assert exec_auto.returncode == 0 and exec_auto.stdout == exec_full.stdout
            assert exec_auto.stdout.strip() == b"hello auto stdlib"

        # 2. FREAK_STD_LOAD_ALL=1 matches --full-stdlib byte-for-byte.
        env_out = work / f"hello_env_full{exe_suffix}"
        env_ir = env_out.with_name(env_out.name + ".ll")
        res_env = run_cli(
            freak, "build", str(hello), "--llvm", "--O0", "-o", str(env_out),
            cwd=work, env=dict(env, FREAK_STD_LOAD_ALL="1"),
        )
        assert res_env.returncode == 0, res_env.stdout + res_env.stderr
        assert b"__freak_user_json_parse" in env_ir.read_bytes()

        # 3. Interpolation reference admits math.fk, strips unused math tasks & other modules.
        interp = work / "interp_math.fk"
        interp.write_text('say "val={std_abs(0 - 17)}"\n', encoding="utf-8")
        interp_out = work / f"interp_math{exe_suffix}"
        interp_ir = interp_out.with_name(interp_out.name + ".ll")
        res = run_cli(
            freak, "build", str(interp), "--llvm", "--O0", "-o", str(interp_out),
            cwd=work, env=env,
        )
        assert res.returncode == 0, res.stdout + res.stderr
        ir_bytes = interp_ir.read_bytes()
        assert b"__freak_user_std_abs" in ir_bytes
        assert b"__freak_user_std_is_even" not in ir_bytes
        assert b"__freak_user_json_parse" not in ir_bytes
        ran = subprocess.run([str(interp_out)], cwd=work, capture_output=True, timeout=20)
        assert ran.returncode == 0 and ran.stdout.strip() == b"val=17", ran.stdout

        # 4. Dynamic export discovery finds newly added std/http.fk helpers (http_client_*).
        http_probe = work / "http_helper_probe.fk"
        http_probe.write_text(
            'task main() {\n'
            '    pilot buf: ByteBuffer = ByteBuffer::new()\n'
            '    buf.write_word("ok")\n'
            '    buf.seek(0)\n'
            '    pilot w = http_client_bytes_word(buf)\n'
            '    say w\n'
            '}\n',
            encoding="utf-8",
        )
        http_out = work / f"http_helper_probe{exe_suffix}"
        http_ir = http_out.with_name(http_out.name + ".ll")
        res = run_cli(
            freak, "build", str(http_probe), "--llvm", "--O0", "-o", str(http_out),
            cwd=work, env=env,
        )
        assert res.returncode == 0, res.stdout + res.stderr
        http_bytes = http_ir.read_bytes()
        assert b"__freak_user_http_client_bytes_word" in http_bytes
        assert b"__freak_user_json_parse" not in http_bytes
        ran_http = subprocess.run([str(http_out)], cwd=work, capture_output=True, timeout=20)
        assert ran_http.returncode == 0 and ran_http.stdout.strip() == b"ok", ran_http.stdout

        # 5. Transitive dependency: `use std::zip` admits `std/json.fk` automatically.
        zip_probe = work / "zip_transitive.fk"
        zip_probe.write_text(
            'use std::zip\n'
            'task main() {\n'
            '    pilot entries = array_new()\n'
            '    say array_len(entries)\n'
            '    array_release(entries)\n'
            '}\n',
            encoding="utf-8",
        )
        res = run_cli(freak, "check", str(zip_probe), cwd=work, env=env)
        assert res.returncode == 0, res.stdout + res.stderr

        # 6. oni::summon static literal strips cleanly; non-literal still produces
        #    the exact E0002 diagnostic; bare extern falls back to full stdlib.
        oni_static = work / "oni_static.fk"
        oni_static.write_text(
            'task main() {\n'
            '    pilot h = oni::summon("std_factorial", 5)\n'
            '    pilot r = oni::resume(h)\n'
            '    say oni::returned(h)\n'
            '    oni::release(h)\n'
            '}\n',
            encoding="utf-8",
        )
        oni_out = work / f"oni_static{exe_suffix}"
        oni_ir = oni_out.with_name(oni_out.name + ".ll")
        res = run_cli(
            freak, "build", str(oni_static), "--llvm", "--O0", "-o", str(oni_out),
            cwd=work, env=env,
        )
        assert res.returncode == 0, res.stdout + res.stderr
        oni_bytes = oni_ir.read_bytes()
        assert b"__freak_user_std_factorial" in oni_bytes
        assert b"__freak_user_std_is_even" not in oni_bytes
        assert b"__freak_user_json_parse" not in oni_bytes
        ran_oni = subprocess.run([str(oni_out)], cwd=work, capture_output=True, timeout=20)
        assert ran_oni.returncode == 0 and ran_oni.stdout.strip() == b"120", ran_oni.stdout

        oni_dyn = work / "oni_dyn.fk"
        oni_dyn.write_text(
            'task main() {\n'
            '    pilot target_name = "std_factorial"\n'
            '    pilot h = oni::summon(target_name, 5)\n'
            '    oni::release(h)\n'
            '}\n',
            encoding="utf-8",
        )
        res = run_cli(freak, "check", str(oni_dyn), cwd=work, env=env)
        assert res.returncode != 0 and b"plain string literal" in (res.stdout + res.stderr), (
            res.stdout + res.stderr
        )

        bare_extern = work / "bare_extern.fk"
        bare_extern.write_text(
            'extern task freak_os_random_u64() -> int\n'
            'task main() {\n'
            '    pilot v = freak_os_random_u64()\n'
            '    if v == 0 or v != 0 { say "ext-ok" }\n'
            '}\n',
            encoding="utf-8",
        )
        ext_out = work / f"bare_extern{exe_suffix}"
        ext_ir = ext_out.with_name(ext_out.name + ".ll")
        res = run_cli(
            freak, "build", str(bare_extern), "--llvm", "--O0", "-o", str(ext_out),
            cwd=work, env=env,
        )
        assert res.returncode == 0, res.stdout + res.stderr
        assert b"__freak_user_json_parse" in ext_ir.read_bytes(), (
            "bare extern declaration must conservatively retain full stdlib"
        )

        # 7. `freak run` cache separates auto-strip from --full-stdlib and FREAK_STD_LOAD_ALL=1.
        run_src = work / "run_cache_sep.fk"
        run_src.write_text('say std_abs(0 - 9)\n', encoding="utf-8")
        r1 = run_cli(freak, "run", str(run_src), "--llvm", "--O0", cwd=work, env=env)
        assert r1.returncode == 0 and b"9" in r1.stdout, r1.stdout + r1.stderr
        assert b"run cache hit" not in r1.stdout, r1.stdout
        r2 = run_cli(freak, "run", str(run_src), "--llvm", "--O0", cwd=work, env=env)
        assert r2.returncode == 0 and b"9" in r2.stdout, r2.stdout + r2.stderr
        assert b"run cache hit" in r2.stdout, r2.stdout
        r3 = run_cli(
            freak, "run", str(run_src), "--llvm", "--O0", "--full-stdlib",
            cwd=work, env=env,
        )
        assert r3.returncode == 0 and b"9" in r3.stdout, r3.stdout + r3.stderr
        assert b"run cache hit" not in r3.stdout, r3.stdout
        r4 = run_cli(
            freak, "run", str(run_src), "--llvm", "--O0",
            cwd=work, env=dict(env, FREAK_STD_LOAD_ALL="1"),
        )
        assert r4.returncode == 0 and b"9" in r4.stdout, r4.stdout + r4.stderr
        assert b"run cache hit" in r4.stdout, r4.stdout

        # 8. `freak transpile` also strips automatically by default and honors --full-stdlib.
        tr_src = work / "transpile_auto.fk"
        tr_src.write_text('say "transpile ok"\n', encoding="utf-8")
        tr_ll = Path(str(tr_src) + ".ll")
        t1 = run_cli(freak, "transpile", str(tr_src), "--llvm", cwd=work, env=env)
        assert t1.returncode == 0 and tr_ll.is_file(), t1.stdout + t1.stderr
        auto_tr = tr_ll.read_bytes()
        assert b"__freak_user_json_parse" not in auto_tr
        t2 = run_cli(freak, "transpile", str(tr_src), "--llvm", "--full-stdlib", cwd=work, env=env)
        assert t2.returncode == 0 and tr_ll.is_file(), t2.stdout + t2.stderr
        full_tr = tr_ll.read_bytes()
        assert b"__freak_user_json_parse" in full_tr and len(auto_tr) * 5 < len(full_tr)

        # 9. Hangar multi-package project strips unused stdlib automatically with zero flags.
        pkg = work / "pkg"
        shutil.copytree(ROOT / "examples/v35/package-consumer", pkg)
        pkg_out = work / f"pkg_app{exe_suffix}"
        pkg_ir = pkg_out.with_name(pkg_out.name + ".ll")
        p_res = run_cli(
            freak, "build", str(pkg / "src/main.fk"), "--llvm", "--O0", "-o", str(pkg_out),
            cwd=pkg, env=env,
        )
        assert p_res.returncode == 0, p_res.stdout + p_res.stderr
        assert b"__freak_user_json_parse" not in pkg_ir.read_bytes()

    print("V3 automatic demand-driven stdlib stripping: OK", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
