#!/usr/bin/env python3
"""Verify byte-for-byte parity between native in-process R2F driver and reference Python coordinator."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "freakc/runtime/experimental"
REF_SCRIPT = ROOT / "freakc/runtime/runtime2freak/runtime_library.py"
GCC = "/usr/bin/gcc"


def install_payload(parent: Path, compiler: Path) -> Path:
    home = parent / "installed"
    exe = home / "bin/freak"
    exe.parent.mkdir(parents=True)
    shutil.copy2(compiler, exe)
    manifest = ROOT / "packaging/distribution-files.manifest"
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            source, name = line.split("|")
            destination = home / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / source, destination)
    return exe


def make_dag_modules(out_dir: Path, count: int) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for i in range(count):
        name = f"m{i:02d}"
        lines = []
        if i > 0:
            lines.append(f"extern task r2f_fn_{i - 1:02d}(x: int) -> int")
        if i >= 2:
            lines.append("extern task r2f_fn_00(x: int) -> int")
        lines.append(f"task r2f_fn_{i:02d}(x: int) -> int {{")
        if i == 0:
            lines.append("    give back (x ^ 19) + 3")
        elif i == 1:
            lines.append("    pilot a = r2f_fn_00(x)")
            lines.append("    give back a + (x << 1) + 5")
        else:
            lines.append(f"    pilot a = r2f_fn_{i - 1:02d}(x)")
            lines.append(f"    pilot b = r2f_fn_00(x ^ {i})")
            lines.append(f"    give back (a + b) ^ {i * 7 + 1}")
        lines.append("}")
        path = out_dir / f"{name}.fk"
        path.write_text("\n".join(lines) + "\n", encoding="ascii")
        paths.append(path)
    return paths


def run_cmd(argv: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=180, check=False)


def compare_once(work: Path, cli: Path, ref_cli: Path, env: dict[str, str],
                 sources: list[Path], out_name: str, backend: str, opt: str,
                 driver: str, railgun_driver: str | None = None) -> bytes:
    native_dir = work / "native"
    ref_dir = work / "ref"
    native_dir.mkdir(parents=True, exist_ok=True)
    ref_dir.mkdir(parents=True, exist_ok=True)

    common = ["--report", "--backend", backend, "-O" + opt, "-o", out_name]
    if backend == "llvm-text":
        common += ["--llvm-driver", driver]
    elif backend == "railgun":
        assert railgun_driver is not None
        common += ["--railgun-driver", railgun_driver]
    src_args = [str(p) for p in sources]

    compile_env = {**env, "FREAK_CLANG": "/no/external/clang"} if backend in ("llvm", "irbuilder") else env
    p_native = run_cmd([str(cli), "runtime", "compile", *common, *src_args], native_dir, compile_env)
    assert p_native.returncode == 0, ("native failed", backend, opt, out_name, p_native.stdout, p_native.stderr)
    assert p_native.stderr == "", ("unexpected native stderr", p_native.stderr)

    p_ref = run_cmd(["/usr/bin/python3", "-I", "-S", "-B", str(REF_SCRIPT), str(ref_cli), *common, *src_args],
                    ref_dir, compile_env)
    assert p_ref.returncode == 0, ("ref failed", backend, opt, out_name, p_ref.stdout, p_ref.stderr)

    assert p_native.stdout == p_ref.stdout, (
        "report JSON mismatch", backend, opt, out_name, p_native.stdout, p_ref.stdout
    )
    assert {p.name for p in native_dir.iterdir()} == {out_name}, list(native_dir.iterdir())
    assert {p.name for p in ref_dir.iterdir()} == {out_name}, list(ref_dir.iterdir())

    native_bytes = (native_dir / out_name).read_bytes()
    ref_bytes = (ref_dir / out_name).read_bytes()
    assert native_bytes == ref_bytes, (
        "artifact byte mismatch", backend, opt, out_name,
        hashlib.sha256(native_bytes).hexdigest(), hashlib.sha256(ref_bytes).hexdigest(),
    )
    return native_bytes


def verify_dag32_oracle(work: Path, archive_path: Path, env: dict[str, str]) -> None:
    work.mkdir(parents=True, exist_ok=True)
    mask = (1 << 64) - 1

    def s64(v: int) -> int:
        v &= mask
        return v - (1 << 64) if v >= (1 << 63) else v

    expected = []
    for x in (0, 1, 7, 42, -5):
        f0 = lambda xv: s64((xv ^ 19) + 3)
        acc = s64(f0(x) + s64(x << 1) + 5)
        for i in range(2, 32):
            acc = s64(s64(acc + f0(s64(x ^ i))) ^ (i * 7 + 1))
        expected.append(acc)

    c_src = work / "dag32_oracle.c"
    c_src.write_text(
        "#include <stdint.h>\n#include <stdio.h>\n"
        "extern int64_t r2f_fn_31(int64_t);\n"
        "int main(void) {\n"
        f"    const int64_t xs[5] = {{0, 1, 7, 42, -5}};\n"
        f"    const int64_t want[5] = {{{', '.join(f'INT64_C({v})' for v in expected)}}};\n"
        "    for (int i = 0; i < 5; i++) {\n"
        "        if (r2f_fn_31(xs[i]) != want[i]) return i + 1;\n"
        "    }\n"
        "    puts(\"DAG32_ORACLE_OK\");\n"
        "    return 0;\n"
        "}\n",
        encoding="ascii",
    )
    exe = work / "dag32_oracle"
    p_cc = run_cmd([GCC, "-std=c11", "-O2", "-Werror", str(c_src), str(archive_path), "-o", str(exe)], work, env)
    assert p_cc.returncode == 0, (p_cc.stdout, p_cc.stderr)
    p_run = run_cmd([str(exe)], work, env)
    assert p_run.returncode == 0 and p_run.stdout.strip() == "DAG32_ORACLE_OK", (p_run.stdout, p_run.stderr)


def verify_loop_vec_oracle(work: Path, obj_path: Path, env: dict[str, str]) -> None:
    work.mkdir(parents=True, exist_ok=True)
    want = sum(i ^ 17 for i in range(1000))
    c_src = work / "loop_vec_oracle.c"
    c_src.write_text(
        "#include <stdint.h>\n#include <stdio.h>\n"
        "extern int64_t r2f_loop_vec(int64_t);\n"
        "int main(void) {\n"
        f"    if (r2f_loop_vec(1000) != INT64_C({want})) return 1;\n"
        "    if (r2f_loop_vec(0) != 0) return 2;\n"
        "    puts(\"LOOP_VEC_ORACLE_OK\");\n"
        "    return 0;\n"
        "}\n",
        encoding="ascii",
    )
    exe = work / "loop_vec_oracle"
    p_cc = run_cmd([GCC, "-std=c11", "-O2", "-Werror", str(c_src), str(obj_path), "-o", str(exe)], work, env)
    assert p_cc.returncode == 0, (p_cc.stdout, p_cc.stderr)
    p_run = run_cmd([str(exe)], work, env)
    assert p_run.returncode == 0 and p_run.stdout.strip() == "LOOP_VEC_ORACLE_OK", (p_run.stdout, p_run.stderr)


def verify_dead_imp_oracle(work: Path, archive_path: Path, env: dict[str, str]) -> None:
    work.mkdir(parents=True, exist_ok=True)
    c_src = work / "dead_imp_oracle.c"
    c_src.write_text(
        "#include <stdint.h>\n#include <stdio.h>\n"
        "extern int64_t r2f_dead_call(int64_t);\n"
        "int main(void) {\n"
        "    if (r2f_dead_call(5) != 12) return 1;\n"
        "    if (r2f_dead_call(-7) != 0) return 2;\n"
        "    puts(\"DEAD_IMP_ORACLE_OK\");\n"
        "    return 0;\n"
        "}\n",
        encoding="ascii",
    )
    exe = work / "dead_imp_oracle"
    p_cc = run_cmd([GCC, "-std=c11", "-O2", "-Werror", str(c_src), str(archive_path), "-o", str(exe)], work, env)
    assert p_cc.returncode == 0, (p_cc.stdout, p_cc.stderr)
    p_run = run_cmd([str(exe)], work, env)
    assert p_run.returncode == 0 and p_run.stdout.strip() == "DEAD_IMP_ORACLE_OK", (p_run.stdout, p_run.stderr)


def check_strace_zero_children(work: Path, cli: Path, env: dict[str, str],
                               sources: list[Path], backend: str, tracer: Path) -> None:
    out_dir = work / f"strace-{backend}"
    out_dir.mkdir(parents=True, exist_ok=True)
    trace = out_dir / "trace.log"
    out_a = out_dir / "dag16.a"
    cmd = [str(tracer), "-qq", "-f", "-e", "trace=execve,execveat", "-o", str(trace),
           str(cli), "runtime", "compile", "--backend", backend, "-O2", "-o", str(out_a),
           *(str(p) for p in sources)]
    p = run_cmd(cmd, out_dir, {**env, "FREAK_CLANG": "/no/external/clang"})
    assert p.returncode == 0, (backend, p.stdout, p.stderr)
    calls = [line for line in trace.read_text(encoding="utf-8", errors="replace").splitlines() if "execve" in line]
    assert len(calls) == 1 and " = 0" in calls[0], (backend, calls)
    print(f"strace {backend} 16-module: verified exactly 1 execve (0 child processes)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True, type=Path)
    parser.add_argument("--llvm-driver", required=True, type=Path)
    parser.add_argument("--railgun-driver", type=Path, default=None)
    parser.add_argument("--embedded", action="store_true")
    parser.add_argument("--expect-no-embedded", action="store_true")
    parser.add_argument("--strace", type=Path)
    args = parser.parse_args()

    driver = str(args.llvm_driver.resolve(strict=True))
    railgun_driver = str(args.railgun_driver.resolve(strict=True)) if args.railgun_driver is not None else None
    with tempfile.TemporaryDirectory(prefix="r2f-native-parity-") as tmp:
        root = Path(tmp)
        cli = install_payload(root, args.cli.resolve(strict=True))
        home = root / "home"
        home.mkdir()
        env = dict(PATH="/usr/bin:/bin", LANG="C", LC_ALL="C", HOME=str(home), NO_COLOR="1", FREAK_PLAIN="1")

        exp_dir = root / "exp"
        exp_dir.mkdir()
        bb_path = exp_dir / "bytebuffer.fk"
        sc_path = exp_dir / "scalar_ops.fk"
        u8_path = exp_dir / "utf8_scalar.fk"
        shutil.copyfile(EXP / "bytebuffer_swap64.fk", bb_path)
        shutil.copyfile(EXP / "scalar_ops.fk", sc_path)
        shutil.copyfile(EXP / "utf8_scalar.fk", u8_path)
        exp3 = [bb_path, sc_path, u8_path]
        loop_vec_path = exp_dir / "loop_vec.fk"
        loop_vec_path.write_text(
            "task r2f_loop_vec(n: int) -> int {\n"
            "    pilot mut s = 0\n"
            "    repeat n times with i {\n"
            "        s += i ^ 17\n"
            "    }\n"
            "    give back s\n"
            "}\n",
            encoding="ascii",
        )
        tag_path = exp_dir / "tag.fk"
        tag_path.write_text(
            "task r2f_tag(x: int) -> int {\n"
            "    give back x * 3 + 1\n"
            "}\n",
            encoding="ascii",
        )
        dead_imp_path = exp_dir / "dead_imp.fk"
        dead_imp_path.write_text(
            "extern task r2f_tag(x: int) -> int\n"
            "task r2f_dead_call(x: int) -> int {\n"
            "    if false {\n"
            "        give back r2f_tag(x)\n"
            "    }\n"
            "    give back x + 7\n"
            "}\n",
            encoding="ascii",
        )
        dag16 = make_dag_modules(root / "dag16", 16)
        dag32 = make_dag_modules(root / "dag32", 32)
        backends = ["c", "llvm-text"]
        if args.embedded:
            backends += ["llvm", "irbuilder"]
        if railgun_driver is not None:
            backends.append("railgun")

        if args.expect_no_embedded:
            for name in ("llvm", "irbuilder"):
                p = run_cmd([str(cli), "runtime", "compile", "--backend", name, "-o", "disabled.o",
                             str(bb_path)], root, env)
                assert p.returncode == 2 and p.stdout == "" and "standalone embedded LLVM is unavailable" in p.stderr, (
                    name, p.returncode, p.stdout, p.stderr
                )
            print("non-embedded build cleanly refuses llvm/irbuilder with exit 2 and empty stdout", flush=True)

        # Fail-closed --backend railgun / --railgun-driver validation on both drivers.
        for label, argv_tail, expected_msg in (
            ("missing railgun driver", ["--backend", "railgun", "-o", "rg.o", str(bb_path)],
             "--backend railgun requires --railgun-driver"),
            ("relative railgun driver", ["--backend", "railgun", "--railgun-driver", "relative/railgun",
                                         "-o", "rg.o", str(bb_path)],
             "--railgun-driver must be an absolute path"),
            ("railgun driver on c backend", ["--backend", "c", "--railgun-driver", "/bin/true",
                                             "-o", "rg.o", str(bb_path)],
             "--backend railgun requires --railgun-driver"),
        ):
            p_nat = run_cmd([str(cli), "runtime", "compile", *argv_tail], root, env)
            assert p_nat.returncode == 2 and expected_msg in p_nat.stderr, (label, "native", p_nat.returncode, p_nat.stdout, p_nat.stderr)
            p_py = run_cmd(["/usr/bin/python3", "-I", "-S", "-B", str(REF_SCRIPT), str(cli), *argv_tail], root, env)
            assert p_py.returncode == 2 and expected_msg in p_py.stderr, (label, "python", p_py.returncode, p_py.stdout, p_py.stderr)
        print("railgun driver fail-closed validation passed on native and Python drivers", flush=True)

        # Dead import with no provider must still be refused before codegen.
        p_miss = run_cmd([str(cli), "runtime", "compile", "--backend", "c", "-O2", "-o", "miss.o",
                          str(dead_imp_path)], root, env)
        assert p_miss.returncode == 2 and "unresolved declared import: r2f_tag" in p_miss.stderr, (
            p_miss.returncode, p_miss.stdout, p_miss.stderr
        )

        for backend in backends:
            for opt in ("0", "2", "3"):
                compare_once(root / f"m1-{backend}-O{opt}", cli, cli, env,
                             [bb_path], "bytebuffer.o", backend, opt, driver, railgun_driver)
                compare_once(root / f"lv-{backend}-O{opt}", cli, cli, env,
                             [loop_vec_path], "loop_vec.o", backend, opt, driver, railgun_driver)
                compare_once(root / f"dead-{backend}-O{opt}", cli, cli, env,
                             [tag_path, dead_imp_path], "dead.a", backend, opt, driver, railgun_driver)
                first = compare_once(root / f"m3-{backend}-O{opt}-a", cli, cli, env,
                                     exp3, "exp3.a", backend, opt, driver, railgun_driver)
                second = compare_once(root / f"m3-{backend}-O{opt}-b", cli, cli, env,
                                      list(reversed(exp3)), "exp3.a", backend, opt, driver, railgun_driver)
                assert first == second, (backend, opt, "order-dependent archive")
            compare_once(root / f"m16-{backend}-O2", cli, cli, env, dag16, "dag16.a", backend, "2", driver, railgun_driver)
            compare_once(root / f"m32-{backend}-O2", cli, cli, env, dag32, "dag32.a", backend, "2", driver, railgun_driver)
            print(f"{backend}: 100% byte-identical .o/.a and JSON report across 1/3/16/32 modules + loop_vec/dead_imp", flush=True)

        oracle_backend = "irbuilder" if args.embedded else "c"
        verify_dag32_oracle(root / "oracle", root / f"m32-{oracle_backend}-O2/native/dag32.a", env)
        verify_loop_vec_oracle(root / "oracle-lv", root / f"lv-{oracle_backend}-O3/native/loop_vec.o", env)
        verify_dead_imp_oracle(root / "oracle-dead", root / f"dead-{oracle_backend}-O3/native/dead.a", env)
        print(f"DAG32 + loop_vec(-O3) + dead_imp(-O3) C oracles passed ({oracle_backend})", flush=True)

        if railgun_driver is not None:
            verify_dag32_oracle(root / "oracle-rg", root / "m32-railgun-O2/native/dag32.a", env)
            verify_loop_vec_oracle(root / "oracle-rg-lv", root / "lv-railgun-O3/native/loop_vec.o", env)
            verify_dead_imp_oracle(root / "oracle-rg-dead", root / "dead-railgun-O3/native/dead.a", env)
            verify_loop_vec_oracle(root / "oracle-rg-lv0", root / "lv-railgun-O0/native/loop_vec.o", env)
            print("DAG32 + loop_vec(-O0/-O3) + dead_imp(-O3) C oracles passed (railgun)", flush=True)

        if args.strace and args.embedded:
            for backend in ("llvm", "irbuilder"):
                check_strace_zero_children(root, cli, env, dag16, backend, args.strace)

    print("Native R2F driver parity checks passed.", flush=True)


if __name__ == "__main__":
    main()
