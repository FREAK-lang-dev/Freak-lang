#!/usr/bin/env python3
"""Verify automatic and explicit selective stdlib lowering with an installed native CLI."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
FLAG = "--selective-stdlib"
FULL_FLAG = "--full-stdlib"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("freak", type=Path)
    parser.add_argument("--backend", choices=("c", "llvm-text", "llvm"), action="append")
    parser.add_argument("--require-irbuilder", action="store_true")
    parser.add_argument("--smoke", action="store_true", help="Run the short installed-payload CI checks")
    args = parser.parse_args()
    freak = args.freak.resolve()
    backends = args.backend or ("c", "llvm-text", "llvm")
    with tempfile.TemporaryDirectory(prefix="freak-selective-stdlib-") as directory:
        work = Path(directory).resolve()
        payload = work / "payload"
        shutil.copytree(ROOT / "freakc/runtime", payload / "runtime")
        shutil.copytree(ROOT / "third_party/llhttp", payload / "runtime/third_party/llhttp")
        shutil.copytree(ROOT / "std", payload / "std")
        installed = payload / "bin" / ("freak.exe" if os.name == "nt" else "freak")
        installed.parent.mkdir()
        shutil.copy2(freak, installed)
        llvm_dll = freak.parent.parent / "runtime" / "LLVM-C.dll"
        if os.name == "nt" and llvm_dll.is_file():
            shutil.copy2(llvm_dll, payload / "runtime" / "LLVM-C.dll")
        env = dict(os.environ, FREAK_STD="bundled", FREAK_IRBUILDER_TRACE="1",
                   FREAK_IRBUILDER_SHADOW="1", FREAK_PLAIN="1")
        env.pop("FREAK_HOME", None)
        env.pop("FREAK_STD_LOAD_ALL", None)
        source = work / "entry.fk"
        output = work / ("app.exe" if os.name == "nt" else "app")

        def invoke(*arguments, cwd=work, extra_env=None):
            run_env = env if extra_env is None else dict(env, **extra_env)
            return subprocess.run([str(installed), *arguments], cwd=cwd, env=run_env,
                                  capture_output=True, timeout=180)

        def build(backend, entry, mode):
            options = [FULL_FLAG] if mode == "full" else ([FLAG] if mode == "selective" else [])
            extension = ".c" if backend == "c" else ".ll"
            artifact = output.with_name(output.name + extension)
            artifact.unlink(missing_ok=True)
            result = invoke("build", str(entry), "--" + backend, "--O0", "-o",
                            str(output), *options, cwd=entry.parent)
            return result, artifact

        def compare(backend, entry, retained=(), omitted=(), fallback=False):
            outcomes = {}
            artifacts = {}
            for mode in ("full", "default", "selective"):
                result, artifact = build(backend, entry, mode)
                assert result.returncode == 0, (entry, backend, mode, result.stdout, result.stderr)
                if backend == "llvm" and args.require_irbuilder:
                    assert b"irbuilder: irbuilder" in result.stdout, result.stdout
                binary = subprocess.run([str(output)], cwd=entry.parent, capture_output=True,
                                        timeout=20)
                assert binary.returncode == 0, (entry, backend, mode, binary.stdout, binary.stderr)
                outcomes[mode] = (binary.stdout, binary.stderr)
                artifacts[mode] = artifact.read_bytes()
            assert outcomes["default"] == outcomes["full"] == outcomes["selective"], (
                entry, backend, outcomes)
            baseline = artifacts["full"]
            default = artifacts["default"]
            selective = artifacts["selective"]
            assert default == selective, (entry, backend, "default auto-strip diverged from --selective-stdlib")
            if fallback:
                assert default == baseline, (entry, backend, "fallback changed the artifact")
            else:
                assert len(default) < len(baseline), (entry, backend, len(default), len(baseline))
            for symbol in retained:
                assert symbol in baseline and symbol in default, (entry, backend, symbol)
            for symbol in omitted:
                assert symbol in baseline and symbol not in default, (entry, backend, symbol)
            return outcomes["default"][0]

        package = work / "diamond"
        shutil.copytree(ROOT / "examples/v35/package-consumer", package)
        for backend in backends:
            source.write_text(
                'pilot parsed = json_parse("[42]")\n'
                'task main() {\n'
                '    say json_get_int(json_arr_get(parsed, 0))\n'
                '    pilot handle = oni::summon("std_factorial", 5)\n'
                '    pilot resumed = oni::resume(handle)\n'
                '    say oni::returned(handle)\n'
                '    oni::release(handle)\n'
                '}\n', encoding="utf-8")
            stdout = compare(backend, source,
                             retained=(b"__freak_user_json_parse", b"__freak_user_std_factorial"),
                             omitted=(b"__freak_user_json_stringify", b"__freak_user_std_is_even"))
            assert stdout.splitlines() == [b"42", b"120"], (backend, stdout)
            if args.smoke:
                print(f"{backend}: automatic default, implicit JSON initializer, and callable address", flush=True)
                continue

            source.write_text('use std::string::{string_repeat as echo}\nsay echo("x", 3)\n',
                              encoding="utf-8")
            stdout = compare(backend, source, retained=(b"__freak_user_string_reverse",),
                             omitted=(b"__freak_user_json_parse",))
            assert stdout.splitlines() == [b"xxx"], (backend, stdout)

            compare(backend, package / "src/main.fk", omitted=(b"__freak_user_json_parse",))

            source.write_text(
                'use std::ffi\nextern [C] { task abs(value: c_int) -> c_int }\n'
                'say abs(0 - 42)\n', encoding="utf-8")
            stdout = compare(backend, source, fallback=True)
            assert stdout.splitlines() == [b"42"], (backend, stdout)

            source.write_text(
                'use std::ffi\npilot message = ffi::last_error()\nsay "ffi"\n',
                encoding="utf-8")
            stdout = compare(backend, source, fallback=True)
            assert stdout.splitlines() == [b"ffi"], (backend, stdout)

            math = payload / "std/math.fk"
            original = math.read_text(encoding="utf-8")
            math.write_text(original + '\ntask unused_std_error() { missing_std_dependency() }\n',
                            encoding="utf-8")
            # Unreferenced math.fk is skipped by automatic demand-driven admission,
            # while --full-stdlib still loads and diagnoses it.
            source.write_text('say "hello"\n', encoding="utf-8")
            full_broken, full_artifact = build(backend, source, "full")
            full_diag = full_broken.stdout + full_broken.stderr
            assert full_broken.returncode != 0 and not full_artifact.exists(), full_diag
            assert b"missing_std_dependency" in full_diag and b"math.fk" in full_diag, full_diag
            for mode in ("default", "selective"):
                ok_res, _ = build(backend, source, mode)
                assert ok_res.returncode == 0, (backend, mode, ok_res.stdout, ok_res.stderr)

            # Once user code references math.fk, the admitted module is still fully
            # checked before per-task selective lowering runs.
            source.write_text('say std_abs(0 - 1)\n', encoding="utf-8")
            for mode in ("full", "default", "selective"):
                result, artifact = build(backend, source, mode)
                diagnostics = result.stdout + result.stderr
                assert result.returncode != 0 and not artifact.exists(), diagnostics
                assert b"missing_std_dependency" in diagnostics and b"math.fk" in diagnostics, diagnostics
            math.write_text(original, encoding="utf-8")
            print(f"{backend}: implicit JSON, callable address, alias, package, FFI and diagnostics", flush=True)

        if "c" in backends and sys.platform.startswith("linux"):
            # Native references need no extern declaration in the FREAK source.
            runtime = payload / "runtime/freak_runtime.c"
            with runtime.open("a", encoding="utf-8") as handle:
                handle.write(
                    "\nextern int64_t __freak_user_std_factorial(int64_t);\n"
                    "__attribute__((constructor)) static void selective_test_init(void) {\n"
                    "    if (__freak_user_std_factorial(4) != 24) abort();\n"
                    "}\n"
                )
            env["FREAK_HOME"] = str(payload)
            source.write_text('say "custom runtime"\n', encoding="utf-8")
            stdout = compare("c", source, retained=(b"__freak_user_std_factorial",), fallback=True)
            assert stdout.splitlines() == [b"custom runtime"], stdout
            print("c: custom FREAK_HOME constructor retains implicit standard task", flush=True)

        rejected = invoke("run", str(source), FLAG)
        assert rejected.returncode != 0 and b"only valid for build" in rejected.stdout, rejected.stdout
        conflict = invoke("build", str(source), FLAG, FULL_FLAG)
        assert conflict.returncode != 0 and b"cannot be combined" in conflict.stdout, conflict.stdout


if __name__ == "__main__":
    main()
