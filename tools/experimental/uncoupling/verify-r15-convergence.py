"""Cross-stack test: qualify real standalone outputs, then run them without Clang."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

from namespace_support import mount_list, prefix

HERE = Path(__file__).resolve().parent
PROFILES = ("0", "2", "3")
ROUTES = {"embedded-llvm": ("llvm", "a"), "native-irbuilder": ("irbuilder", "o")}
ENV = {"PATH": "", "LC_ALL": "C", "LANG": "C", "NO_COLOR": "1", "FREAK_PLAIN": "1",
       "FREAK_STD": "bundled", "FREAK_IRBUILDER_TRACE": "1", "FREAK_EXPERIMENTAL_ELF": "phase2"}
SYMBOL = "r2f_bb_bswap64"
FIXTURE = """use std::convert::{int_to_hex}

task main() {
    pilot wire: ByteBuffer = ByteBuffer::with_capacity(9)
    wire.write_byte(165)
    wire.write_int_be(-9223372036854775808)
    wire.seek(0)
    say int_to_hex(wire.read_byte())
    say int_to_hex(wire.read_byte())
    wire.seek(1)
    say int_to_hex(wire.read_int_be())
    say wire.position()
    say wire.status()
    wire.release()
}
"""
EXPECTED = "a5\n80\n-8000000000000000\n9\n0\n"


def invoke(cmd, cwd, env=None, timeout=100):
    p = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f"{cmd[0]} exited {p.returncode}:\n{p.stdout}\n{p.stderr}")
    return p.stdout, p.stderr


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n",
                    encoding="utf-8")


def candidate(source, compiler, revision, helper, directory, backend, opt):
    directory.mkdir(mode=0o700, parents=True)
    (directory / "bytebuffer.fk").write_bytes(source.read_bytes())
    route, suffix = ROUTES[backend]
    artifact = directory / ("standalone." + suffix)
    raw, _ = invoke([compiler, "runtime", "compile", "--backend", route, "-O" + opt,
                     "--report", "-o", artifact, "bytebuffer.fk"], directory,
                    {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "NO_COLOR": "1"})
    detail = json.loads(raw)
    write_json(directory / "plan.json", detail["plan"])
    write_json(directory / "receipt.json", detail["receipt"])
    write_json(directory / "provenance.json", {
        "schema": "freak-runtime2freak-r15-producer/1",
        "compiler_commit": revision, "compiler_sha256": digest(compiler),
        "admitter_sha256": digest(helper / "admit.py"),
        "coordinator_sha256": digest(helper / "runtime_library.py"),
        "backend": backend, "tool_sha256": None, "profile": "O" + opt,
        "target": "x86_64-unknown-linux-gnu", "sources": {"bytebuffer.o": digest(source)},
    })
    return {p.name: digest(p) for p in (artifact, *(directory / f for f in
             ("plan.json", "receipt.json", "provenance.json")))}


def check_no_driver(install, work):
    wrapped = prefix(install, work, ENV, mount_list(install))
    probe = ("import os,shutil; tools=('clang','clang++','clang-19','clang-cl','cc','gcc','g++','as');"
             "assert not any(shutil.which(x) or os.path.lexists('/usr/bin/'+x)"
             " or os.path.lexists('/bin/'+x) for x in tools)")
    invoke([*wrapped, "/usr/bin/python3", "-I", "-c", probe], work)


def check_run(reference, selected, project, route, opt):
    project.mkdir(mode=0o700, parents=True)
    (project / "probe.fk").write_text(FIXTURE, encoding="utf-8")
    artifact = project / "probe.phase2"
    receipt = project / "probe.phase2.freak-phase2-receipt"
    link_proof = project / "probe.phase2.link.json"
    fingerprints = []
    for install in (reference, selected, reference):
        wrapped = prefix(install, project, ENV, mount_list(install))
        for warm in (False, True):
            before = (digest(artifact), digest(receipt), artifact.stat().st_ino) if warm else None
            raw, err = invoke([*wrapped, install / "bin/freak", "run", "probe.fk", route,
                               "--opt=" + opt, "--lto=off"], project)
            assert ("run cache hit" in raw) == warm and "\n" + EXPECTED in raw, (raw, err)
            record = json.loads(receipt.read_text())
            proof = json.loads(link_proof.read_text())
            sha = digest(artifact)
            assert record["artifact"]["sha256"] == proof["artifact"]["sha256"] == sha
            assert record["link_proof"] == digest(link_proof)
            if warm:
                assert (sha, digest(receipt), artifact.stat().st_ino) == before
            assert invoke([*wrapped, artifact], project) == (EXPECTED, "")
        symbols, _ = invoke(["/usr/bin/readelf", "-Ws", artifact], project)
        defined = [x for x in symbols.splitlines() if x.rstrip().endswith(" " + SYMBOL) and " UND " not in x]
        assert bool(defined) == (install == selected), defined
        disassembly, _ = invoke(["/usr/bin/objdump", "-d", artifact], project)
        calls = [x for x in disassembly.splitlines() if re.search(r"\bcallq?\b[^<]*<" + SYMBOL + r">", x)]
        assert bool(calls) == (install == selected), calls
        fingerprints.append(record["fingerprint"])
    assert fingerprints[0] == fingerprints[2] != fingerprints[1], fingerprints
    print(route, "O" + opt, "verified provider calls and cache misses/hits", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "reference", "lld", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("revision")
    args = parser.parse_args()
    source, reference, lld = (getattr(args, key).resolve(strict=True)
                              for key in ("source", "reference", "lld"))
    output = args.output.resolve()
    output.mkdir(mode=0o700)
    leaf = source / "freakc/runtime/experimental/bytebuffer_swap64.fk"
    helper = reference / "runtime/runtime2freak"
    checker = helper / "admit.py"
    assert re.fullmatch(r"[a-f0-9]{40}", args.revision)
    check_no_driver(reference, output)
    evidence = {}
    for backend in ROUTES:
        library = output / backend
        selected = library / "install"
        profile_flags = []
        for opt in PROFILES:
            first, second = (library / root / ("O" + opt) for root in ("first", "independent root"))
            a = candidate(leaf, reference / "bin/freak", args.revision, helper, first, backend, opt)
            b = candidate(leaf, reference / "bin/freak", args.revision, helper, second, backend, opt)
            assert a == b, (backend, opt, a, b)
            evidence[backend + "/O" + opt] = a
            profile_flags += ["--r15-profile", "O" + opt + "=" + str(first)]
        # Exclude only the old qualified pack; std, runtime helpers and compiler are identical.
        shutil.copytree(reference, selected, ignore=lambda path, names:
                        {"phase2"} if Path(path) == reference else set())
        invoke([sys.executable, "-B", HERE / "prepare-ci-install.py", source, selected, lld,
                args.revision, "--r15-admitter", checker, "--r15-flavor", "bytebuffer",
                *profile_flags], output, timeout=240)
        check_no_driver(selected, output)
        for opt in PROFILES:
            for route in ("--llvm-text", "--llvm"):
                check_run(reference, selected, library / ("O" + opt + route), route, opt)
    write_json(output / "two-root-artifacts.json", evidence)


if __name__ == "__main__":
    main()
