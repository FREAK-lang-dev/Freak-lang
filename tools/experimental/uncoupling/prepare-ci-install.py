"""Generate and validate disposable CI packs. This is not a release producer."""
import argparse
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess

from lab_pack import ephemeral_lab_key
import elf_planner as planner
import runtime_pack as pack

HERE = Path(__file__).resolve().parent
GCC = "/usr/bin/gcc"
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "LANG": "C", "SOURCE_DATE_EPOCH": "0"}
WORKER = "freak-phase2-worker"


def checked(args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, env=ENV, text=True, timeout=100).strip()


def build_lab(source, install, lld, revision):
    assert re.fullmatch(r"[a-f0-9]{40}", revision)
    os.umask(0o077)
    payload = install / "phase2"
    payload.mkdir(mode=0o700)
    for name in (WORKER, "runtime_pack.py", "elf_planner.py"):
        shutil.copyfile(HERE / name, payload / name)
    (payload / WORKER).chmod(0o500)
    qualified_lld = payload / "ld.lld"
    shutil.copyfile(lld, qualified_lld)
    qualified_lld.chmod(0o500)
    loader = importlib.machinery.SourceFileLoader("phase2_ci_worker", str(payload / WORKER))
    worker = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(worker)

    def pin(path):
        path = Path(os.path.abspath(path))
        real = path.resolve(strict=True)
        return dict(path=str(path), resolved=str(real), **worker.examine(real))

    elf_loader = planner.LOADER
    role_names = set(planner.RUNTIME_ROLES) - {"ld.lld", *planner.ENGINE}
    sysroot = {}
    for role in sorted(role_names):
        if role == Path(elf_loader).name:
            path = elf_loader
        else:
            path = checked([GCC, "-print-file-name=" + role])
            if not Path(path).is_absolute():
                raise SystemExit("test host lacks absolute sysroot role: " + role)
        sysroot[role] = pin(path)
    closure = {}
    output = checked([elf_loader, "--list", qualified_lld])
    for name, path in re.findall(r"^\s*(\S+) => (\S+) \(", output, re.M):
        if name != elf_loader:
            closure[name] = pin(path)
    assert "libc.so.6" in closure, output
    host = {"sysroot": sysroot, "lld": dict(worker.examine(qualified_lld),
                                           loader_dependencies=closure)}
    print(checked([qualified_lld, "--version"]), flush=True)
    rt = source / "freakc/runtime"
    assert (rt / "freak_abi").read_text().strip() == pack.FREAK_ABI
    assert (rt / "freak_runtime_api").read_text().strip() == pack.RUNTIME_API
    licenses = (source / "LICENSE", source / "third_party/llhttp/LICENSE",
                source / "third_party/llhttp/LICENSE-MIT")
    gcc_version = checked([GCC, "-dumpfullversion"])
    with ephemeral_lab_key() as key:
        for profile in ("O0", "O2", "O3"):
            dest = payload / ("pack-" + profile)
            records = []
            provenance = {"revision": revision, "gcc": gcc_version, "runtime": {}}
            for index, (role, relative) in enumerate(pack.artifact_roles(profile)):
                artifact = dest / relative
                artifact.parent.mkdir(parents=True, exist_ok=True)
                if index < len(pack.OBJECTS):
                    unit = rt / artifact.with_suffix(".c").name
                    flags = ["-" + profile, "-g", "-m64", "-march=x86-64", "-mtune=generic",
                             "-fPIC", "-fno-lto", "-D_CRT_SECURE_NO_WARNINGS",
                             f"-ffile-prefix-map={source}=/freak", "-I", str(rt)]
                    subprocess.run([GCC, "-c", *flags, unit, "-o", artifact], cwd=source,
                                   env=ENV, check=True, timeout=100)
                    provenance["runtime"][role] = pack.sha256(unit.read_bytes())
                else:
                    shutil.copyfile(licenses[index - len(pack.OBJECTS)], artifact)
                artifact.chmod(0o400)
                records.append(pack.Artifact(role, relative, **worker.examine(artifact)))
            request = pack.PackRequest(pack.X86_64_TARGET, pack.X86_64_ABI, "x86-64", "",
                                       pack.FREAK_ABI, pack.RUNTIME_API, revision, profile, "core",
                                       pack.sysroot_identity(sysroot))
            manifest = pack.manifest_bytes(request, 1, records,
                                           pack.sha256(pack.canonical_json(provenance)))
            for name, raw in (("manifest.json", manifest), ("manifest.sig", key.sign(manifest))):
                path = dest / name
                path.write_bytes(raw)
                path.chmod(0o400)
            with pack.verify_and_stage(dest, request, key.trust()) as staged:
                staged.recheck()
        trust = key.trust()
        config = {
            "schema": worker.LANE, "source_commit": revision, "host": host,
            "compiler": worker.examine(install / "bin/freak"),
            "std": worker.tree(install / "std"), "runtime": worker.tree(install / "runtime"),
            "public_der": trust.public_key_der.hex(), "public_sha256": trust.public_key_sha256,
            "required_pack_version": trust.required_pack_version,
            "python": worker.examine(Path("/usr/bin/python3").resolve()),
            "openssl": worker.examine(Path("/usr/bin/openssl").resolve()),
            "modules": {n: worker.examine(payload / n)
                        for n in (WORKER, "runtime_pack.py", "elf_planner.py")},
        }
        worker.atomic(payload / "lab-qualification.json", worker.enc(config))
        (payload / "lab-qualification.json").chmod(0o400)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("install", type=Path)
    parser.add_argument("lld", type=Path)
    parser.add_argument("revision")
    args = parser.parse_args()
    build_lab(args.source.resolve(), args.install.resolve(),
              args.lld.resolve(strict=True), args.revision)
