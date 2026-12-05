"""Generate and validate disposable CI packs. This is not a release producer."""
import argparse
from dataclasses import asdict
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from lab_pack import ephemeral_lab_key
import elf_planner as planner
import runtime_pack as pack
import runtime_pack_r15 as r15

HERE = Path(__file__).resolve().parent
GCC = "/usr/bin/gcc"
ENV = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "LANG": "C", "SOURCE_DATE_EPOCH": "0"}
WORKER = "freak-phase2-worker"


def checked(args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, env=ENV, text=True, timeout=100).strip()


def r15_evidence(directory, profile, flavor, request, checker, checker_digest, core, runtime_src):
    candidates = tuple(
        (kind, directory / Path(r15.artifact_specs(profile, kind)[0][1]).name)
        for kind in ("object", "archive"))
    available = [(kind, path) for kind, path in candidates if os.path.lexists(path)]
    pack.require(len(available) == 1, "R1.5 candidate directory must contain exactly one standalone.o or standalone.a")
    kind, binary = available[0]
    specs = r15.artifact_specs(profile, kind)
    artifact = pack.read_bounded_file(binary, specs[0][2])
    plan, receipt, standalone = (
        r15.canonical_candidate(pack.read_bounded_file(directory / Path(path).name, limit))
        for _, path, limit in specs[1:]
    )
    standalone_doc = json.loads(standalone)
    provenance = pack.canonical_json({"schema": r15.CORE_PRODUCER_SCHEMA, "core": core,
                                      "standalone": standalone_doc})
    pin = r15.admit_snapshots(flavor, kind, request, checker, checker_digest,
                             artifact, plan, receipt, provenance)
    if flavor == "bytebuffer":
        approved = runtime_src / "experimental/bytebuffer_swap64.fk"
        pack.require(pack.sha256(pack.read_bounded_file(approved, 128 << 10)) ==
                     standalone_doc["sources"]["bytebuffer.o"], "ByteBuffer producer and installed source differ")
    return pin, tuple(zip(specs, (artifact, plan, receipt, provenance), strict=True))


def build_lab(source, install, lld, revision, *, candidates=None, admit_path=None, flavor=None):
    assert re.fullmatch(r"[a-f0-9]{40}", revision)
    os.umask(0o077)
    payload = install / "phase2"
    payload.mkdir(mode=0o700)
    module_names = [WORKER, "runtime_pack.py", "elf_planner.py"]
    if candidates:
        module_names += ["runtime_pack_r15.py", "r15_admit.py"]
    for name in module_names:
        if name == "r15_admit.py":
            (payload / name).write_bytes(pack.read_bounded_file(admit_path, 1 << 20))
        else:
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
    for name, path in re.findall(r"^\s*(\S+) => (.+) \(0x[0-9a-f]+\)\s*$", output, re.M):
        if name != elf_loader:
            closure[name] = pin(path)
    assert "libc.so.6" in closure, output
    host = {"sysroot": sysroot, "lld": dict(worker.examine(qualified_lld),
                                           loader_dependencies=closure)}
    print(checked([qualified_lld, "--version"]), flush=True)
    rt = source / "freakc/runtime"
    pack.require((rt / "freak_abi").read_text().strip() == pack.FREAK_ABI,
                 "runtime source ABI does not match the pack ABI")
    pack.require((rt / "freak_runtime_api").read_text().strip() == pack.RUNTIME_API,
                 "runtime source API does not match the pack API")
    licenses = (source / "LICENSE", source / "third_party/llhttp/LICENSE",
                source / "third_party/llhttp/LICENSE-MIT")
    gcc_version = checked([GCC, "-dumpfullversion"])
    if candidates:
        checker_pin = worker.examine(payload / "r15_admit.py")
        checker = worker.load_pinned_module(payload / "r15_admit.py", checker_pin)
        gcc_digest = worker.examine(Path(GCC).resolve(strict=True))["sha256"]
    r15_pins = {}
    with ephemeral_lab_key() as key:
        for profile in sorted(candidates) if candidates else ("O0", "O2", "O3"):
            dest = payload / (("pack-r15-" if candidates else "pack-") + profile)
            records = []
            provenance = {"revision": revision, "gcc": gcc_version, "runtime": {}}
            for index, (role, relative) in enumerate(pack.artifact_roles(profile)):
                artifact = dest / relative
                artifact.parent.mkdir(parents=True, exist_ok=True)
                if index < len(pack.OBJECTS):
                    unit = rt / artifact.with_suffix(".c").name
                    flags = ["-" + profile, "-g", "-m64", "-march=x86-64", "-mtune=generic",
                             "-fPIC", "-fno-lto", "-D_CRT_SECURE_NO_WARNINGS"]
                    if candidates and flavor == "bytebuffer" and role == "core-runtime":
                        flags.append(r15.BYTEBUFFER_MACRO)
                    invocation = [GCC, "-c", *flags, f"-ffile-prefix-map={source}=/freak", "-I", str(rt),
                                  unit, "-o", artifact]
                    subprocess.run(invocation, cwd=source, env=ENV, check=True, timeout=100)
                    source_digest = pack.sha256(unit.read_bytes())
                    if candidates:
                        provenance["runtime"][role] = dict(source_sha256=source_digest, flags=flags)
                        if flavor == "bytebuffer" and role == "core-runtime":
                            undefined = checked(["/usr/bin/nm", "--undefined-only", "--format=posix", artifact])
                            pack.require(re.search(r"^r2f_bb_bswap64 U(?: |$)", undefined, re.M),
                                         "ByteBuffer core runtime did not select the strong R1.5 provider reference")
                    else:
                        provenance["runtime"][role] = source_digest
                else:
                    shutil.copyfile(licenses[index - len(pack.OBJECTS)], artifact)
                artifact.chmod(0o400)
                records.append(pack.Artifact(role, relative, **worker.examine(artifact)))
            request = pack.PackRequest(pack.X86_64_TARGET, pack.X86_64_ABI, "x86-64", "",
                                       pack.FREAK_ABI, pack.RUNTIME_API, revision, profile, "core",
                                       pack.sysroot_identity(sysroot))
            if candidates:
                provenance["gcc_sha256"] = gcc_digest
                pin, snapshots = r15_evidence(candidates[profile], profile, flavor, request,
                                               checker, checker_pin["sha256"], provenance, rt)
                for (role, relative, _), raw in snapshots:
                    artifact = dest / relative
                    artifact.parent.mkdir(parents=True, exist_ok=True)
                    with artifact.open("xb") as file:
                        file.write(raw)
                    artifact.chmod(0o400)
                    records.append(pack.Artifact(role, relative, len(raw), pack.sha256(raw)))
                manifest = r15.manifest_bytes(request, 1, records, pin)
                signature = key.sign(manifest, signature_context=r15.SIGNATURE_CONTEXT)
                verifier = r15.verify_and_stage(dest, request, key.trust(), pin, checker=checker,
                                                checker_sha256=checker_pin["sha256"])
                r15_pins[profile] = asdict(pin)
            else:
                manifest = pack.manifest_bytes(request, 1, records,
                                               pack.sha256(pack.canonical_json(provenance)))
                signature = key.sign(manifest)
                verifier = pack.verify_and_stage(dest, request, key.trust())
            for name, raw in (("manifest.json", manifest), ("manifest.sig", signature)):
                path = dest / name
                path.write_bytes(raw)
                path.chmod(0o400)
            with verifier as staged:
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
            "modules": {n: worker.examine(payload / n) for n in module_names},
        }
        if candidates:
            config["r15"] = r15_pins
        worker.atomic(payload / "lab-qualification.json", worker.enc(config))
        (payload / "lab-qualification.json").chmod(0o400)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("install", type=Path)
    parser.add_argument("lld", type=Path)
    parser.add_argument("revision")
    parser.add_argument("--r15-profile", action="append", default=[], metavar="O2=DIR",
                        help="qualify one exact R1.5 candidate for a profile; repeat for additional profiles")
    parser.add_argument("--r15-admitter", type=Path, help="exact reviewed R1.5 admit.py source")
    parser.add_argument("--r15-flavor", choices=("additive", "bytebuffer"))
    args = parser.parse_args()
    candidates = {}
    for spec in args.r15_profile:
        profile, marker, directory = spec.partition("=")
        if marker != "=" or profile not in ("O0", "O2", "O3") or profile in candidates or not directory:
            parser.error("expected a unique O0/O2/O3=DIR for each R1.5 profile")
        candidates[profile] = Path(directory).absolute()
    if bool(candidates) != bool(args.r15_admitter) or bool(candidates) != bool(args.r15_flavor):
        parser.error("--r15-profile, --r15-admitter and --r15-flavor are required together")
    try:
        build_lab(args.source.resolve(), args.install.resolve(), args.lld.resolve(strict=True), args.revision,
                  candidates=candidates, admit_path=args.r15_admitter, flavor=args.r15_flavor)
    except (OSError, pack.PackError, subprocess.SubprocessError) as err:
        parser.exit(2, f"runtime-pack lab installer: {err}\n")
