#!/usr/bin/env python3
"""Exercise the installed public ABI-1 compiler entry point on harmless inputs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GCC = "/usr/bin/gcc"
SOURCES = {
    "provider": "task r2f_tag(p: opaque_const_ptr) -> int { give back 42 }\n",
    "forward": "extern task r2f_tag(p: opaque_const_ptr) -> int\n"
               "task r2f_forward(p: opaque_const_ptr) -> int { give back r2f_tag(p) }\n",
    "scalar": "task r2f_scalar(n: int) -> int { give back n ^ 7 }\n",
}
C_ORACLE = """
#include <stdint.h>
#include <stdio.h>
extern int64_t r2f_forward(const void *);
extern int64_t r2f_scalar(int64_t);
int main(void) {
    const unsigned char x = 1, y = 2;
    if (r2f_forward(0) != 42 || r2f_forward(&x) != 42 || r2f_forward(&y) != 42)
        return 2;
    if (r2f_scalar(INT64_C(0x123456789ab3)) != INT64_C(0x123456789ab4)
        || r2f_scalar(0) != 7)
        return 3;
    puts("foreign C consumer verified");
    return 0;
}
"""


def run(argv, cwd, env, *, reject=None):
    cmd = [str(x) for x in argv]
    proc = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=100, check=False, text=True)
    if reject is None:
        assert proc.returncode == 0, (cmd, proc.stdout, proc.stderr)
    else:
        assert proc.returncode != 0 and reject in (proc.stdout + proc.stderr), (
            cmd, reject, proc.stdout, proc.stderr)
    return proc.stdout


def install_payload(parent, compiler):
    home = parent / "relocated compiler"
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


def put(root, sources):
    root.mkdir(mode=0o700)
    out = []
    for name, body in sources.items():
        path = root / (name + ".fk")
        path.write_text(body, encoding="ascii")
        out.append(path.name)
    return out


def fresh_output(root, cli, env, backend, opt, driver, *, reverse=False):
    items = dict(reversed(list(SOURCES.items()))) if reverse else SOURCES
    source_files = put(root, items)
    argv = [cli, "runtime", "compile", "--report", "--backend", backend, "-O" + opt, "-o", "lib r2f.a"]
    if backend == "llvm-text":
        argv += ["--llvm-driver", driver]
    archive = root / "lib r2f.a"
    # For embedded backends a hostile/broken app toolchain selection cannot
    # redirect standalone codegen or turn this run into an external fallback.
    compile_env = {**env, "FREAK_CLANG": "/no/external/clang"} if backend in ("llvm", "irbuilder") else env
    report = json.loads(run([*argv, *source_files], root, compile_env))
    modules = {m["object"]: m for m in report["plan"]["modules"]}
    assert modules["forward.o"]["imports"] == {"r2f_tag": {"provider": "provider.o", "abi": "i64(opaque-const*)"}}
    assert modules["provider.o"]["exports"] == {"r2f_tag": "i64(opaque-const*)"}
    assert modules["scalar.o"]["exports"] == {"r2f_scalar": "i64(i64)"}
    data = archive.read_bytes()
    receipt = report["receipt"]
    assert receipt["archive_sha256"] == hashlib.sha256(data).hexdigest()
    admitted = {m["object"]: m["dependencies"] for m in receipt["objects"]}
    assert admitted == {"forward.o": ["provider.o"], "provider.o": [], "scalar.o": []}
    assert set(root.iterdir()) == {archive, *(root / name for name in source_files)}
    (root / "oracle.c").write_text(C_ORACLE, encoding="ascii")
    run([GCC, "-std=c11", "-O2", "-Werror", "oracle.c", archive, "-o", "oracle"], root, env)
    assert run([root / "oracle"], root, env) == "foreign C consumer verified\n"
    return data, report


def reject_archive(root, cli, env, sources, fragment):
    inputs = put(root, sources)
    assert not run([cli, "runtime", "compile", "-o", "never.a", "--report", *inputs],
                   root, env, reject=fragment)
    assert not (root / "never.a").exists()
    assert len(list(root.iterdir())) == len(inputs)
    print(f"refused {root.name} with no publication", flush=True)


def object_checks(root, cli, env):
    put(root, {"scalar": SOURCES["scalar"]})
    command = [cli, "runtime", "compile", "-o", "scalar.o", "scalar.fk"]
    # Two compilers compete for one new output. Only one can publish.
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: subprocess.run(command, cwd=root, env=env, timeout=100,
                                                         capture_output=True, text=True), range(2)))
    assert sorted(p.returncode for p in results) == [0, 2], results
    assert "output already exists" in next(p.stderr for p in results if p.returncode)
    out = root / "scalar.o"
    data = out.read_bytes()
    assert data.startswith(b"\x7fELF\x02")
    (root / "one.c").write_text("#include <stdint.h>\nextern int64_t r2f_scalar(int64_t);\n"
                                "int main(void) { return r2f_scalar(5) == 2 ? 0 : 1; }\n")
    run([GCC, "one.c", out, "-o", "one"], root, env)
    run([root / "one"], root, env)
    run(command, root, env, reject="output already exists")
    assert out.read_bytes() == data
    (root / "dont-follow.o").symlink_to(root / "absent")
    run([cli, "runtime", "compile", "-o", "dont-follow.o", "scalar.fk"],
        root, env, reject="output already exists")
    assert not (root / "absent").exists() and (root / "dont-follow.o").is_symlink()
    run([cli, "runtime", "compile", "-o", "different.o", "--backend", "llvm-text", "scalar.fk"],
        root, env, reject="requires --llvm-driver")
    run([cli, "runtime", "compile", "-o", "different.o", "--compiler", "/fake", "scalar.fk"],
        root, env, reject="unrecognized arguments")
    (root / "symlink.fk").symlink_to(root / "scalar.fk")
    run([cli, "runtime", "compile", "-o", "different.o", "symlink.fk"], root, env, reject="symlink.fk")
    assert not (root / "different.o").exists()
    print("linked standalone object; verified raced, existing and symlink destinations", flush=True)


def preflight_precedes_driver(root, cli, env):
    sources = put(root, {"forward": SOURCES["forward"]})
    marker = root / "driver-ran"
    driver = root / "trusted-driver"
    # Keep the marker outside the producer work dir: that dir is temporary.
    driver.write_text("#!/bin/sh\ntouch -- " + shlex.quote(str(marker)) + "\nexit 1\n")
    driver.chmod(0o700)
    run([cli, "runtime", "compile", "--backend", "llvm-text", "--llvm-driver", driver,
         "-o", "never.a", *sources], root, env, reject="unresolved declared import")
    assert not marker.exists() and not (root / "never.a").exists()
    print("typed graph refusal preceded external driver invocation", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", required=True, type=Path)
    parser.add_argument("--llvm-driver", required=True, type=Path)
    parser.add_argument("--matrix", action="store_true", help="also test -O0 and -O3")
    parser.add_argument("--embedded", action="store_true", help="exercise embedded LLVM and native IRBuilder too")
    parser.add_argument("--expect-no-embedded", action="store_true", help="check the default build rejects embedded options")
    args = parser.parse_args()
    driver = args.llvm_driver.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="r2f-public-") as path:
        root = Path(path)
        cli = install_payload(root, args.cli.resolve(strict=True))
        home = root / "user home"
        home.mkdir()
        # A caller's Python injection, PATH and default FREAK payload are not a
        # source of compiler helpers. The selected fallback driver is absolute.
        (root / "admit.py").write_text("raise RuntimeError('untrusted cwd import')")
        env = dict(PATH="/usr/bin:/bin", LANG="C", LC_ALL="C", HOME=str(home), NO_COLOR="1",
                   PYTHONPATH=str(root), FREAK_CLANG=str(driver), FREAK_PLAIN="1")
        assert "runtime compile" in run([cli, "--help"], root, env)
        assert "--backend" in run([cli, "runtime", "compile", "--help"], root, env)
        run([cli, "runtime", "compile", "--help"], root, {**env, "FREAK_HOME": str(root)},
            reject="standalone support files are missing")
        backends = ("c", "llvm-text", "llvm", "irbuilder") if args.embedded else ("c", "llvm-text")
        if args.expect_no_embedded:
            (root / "plain.fk").write_text(SOURCES["scalar"])
            for name in ("llvm", "irbuilder"):
                run([cli, "runtime", "compile", "--backend", name, "-o", "disabled.o", "plain.fk"],
                    root, env, reject="standalone embedded LLVM is unavailable")
                assert not (root / "disabled.o").exists()
        for backend in backends:
            for opt in (("0", "2", "3") if args.matrix else ("2",)):
                first = fresh_output(root / f"clean first {backend}-{opt}", cli, env, backend, opt, driver)
                second = fresh_output(root / f"clean second {backend}-{opt}", cli, env,
                                      backend, opt, driver, reverse=True)
                assert first == second, (backend, opt)
                print(f"{backend} -O{opt}: linked C consumer and reproduced exact archive and report", flush=True)
        object_checks(root / "single object", cli, env)
        for label, inputs, reason in (
            ("unresolved", {"forward": SOURCES["forward"]}, "unresolved declared import"),
            ("duplicate", {"one": SOURCES["provider"], "two": SOURCES["provider"]}, "duplicate export"),
            ("wrong-pointer-abi", {"provider": SOURCES["provider"],
                                   "forward": SOURCES["forward"].replace("opaque_const_ptr", "int")}, "ABI mismatch"),
            ("pointer-return", {"bad": "task r2f_bad(p: opaque_const_ptr) -> opaque_const_ptr { give back p }"},
             "borrowed parameter only"),
            ("startup", {"bad": "task main() {}"}, "ASCII r2f_ identifiers"),
            ("dependency-cycle", {
                "one": "extern task r2f_two(x: int) -> int\n"
                       "task r2f_one(x: int) -> int { give back r2f_two(x) }\n",
                "two": "extern task r2f_one(x: int) -> int\n"
                       "task r2f_two(x: int) -> int { give back r2f_one(x) }\n",
            }, "dependency cycle"),
        ):
            reject_archive(root / label, cli, env, inputs, reason)
        preflight_precedes_driver(root / "driver preflight", cli, env)
        (root / "app.fk").write_text('task main() { say "ordinary path" }\n')
        # Ordinary app builds must work with a pre-existing runtime directory
        # that intentionally does not ship standalone Python helpers.
        normal_cli = install_payload(root / "ordinary", cli)
        for name in ("admit.py", "runtime_library.py"):
            (normal_cli.parents[1] / "runtime/runtime2freak" / name).unlink()
        normal = run([normal_cli, "run", "app.fk", "--c"], root, env)
        assert "ordinary path" in normal and not (root / "app.fk.r2f-abi").exists()
        print("ordinary application built and ran without standalone helpers", flush=True)


if __name__ == "__main__":
    main()
