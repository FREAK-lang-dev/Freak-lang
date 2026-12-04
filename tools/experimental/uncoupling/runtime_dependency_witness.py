"""One-shot consumed dependency witness for the fixed, protected Linux lab.

The existing signed core pack remains the authority for runtime objects. Only
this consumer creates an in-process witness. Its exported facts are observations,
never an admission credential. No production trust anchor is installed here.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import stat
import struct
import subprocess

import elf_planner as plan
import runtime_pack as pack

SCHEMA = "freak-runtime-consumed-dependencies-lab/1"
MARKER = "Authenticated dependency witness."
LOADER = "/lib64/ld-linux-x86-64.so.2"
ENV = {"LANG": "C", "LC_ALL": "C", "PATH": ""}
CLI_ENV = {**ENV, "HOME": "/tmp", "TMPDIR": "/tmp", "FREAK_EXPERIMENTAL_ELF": "phase2",
           "FREAK_STD": "bundled", "FREAK_IRBUILDER_TRACE": "1", "NO_COLOR": "1"}
_ISSUER = object()


def _closure_mount():
    # The approved fixture's launcher copies sealed input descriptors into a
    # private tmpfs. RO flag/type is a guard, not a proof of who built the mount.
    roots = [r.split(" - ", 1) for r in Path("/proc/self/mountinfo").read_text().splitlines()
             if r.split()[4] == "/"]
    pack.require(len(roots) == 1 and roots[0][1].split()[0] == "tmpfs"
                 and os.statvfs("/").f_flag & os.ST_RDONLY,
                 "consumed dependency lab requires a protected read-only tmpfs root")
    ns = os.stat("/proc/self/ns/mnt")
    return ns.st_dev, ns.st_ino


def _immutable(p):
    p = Path(p).resolve(strict=True)
    info = p.stat()
    pack.require(p.is_absolute() and os.statvfs(p).f_flag & os.ST_RDONLY
                 and info.st_dev == Path("/").stat().st_dev and stat.S_ISREG(info.st_mode),
                 "dependency does not resolve in the read-only lab view")
    return p


def _row(path):
    with _immutable(path).open("rb") as f:
        before = os.fstat(f.fileno())
        pack.require(0 < before.st_size <= plan.MAX_BYTES, "protected dependency exceeds byte limit")
        digest = hashlib.file_digest(f, "sha256").hexdigest()
        after = os.fstat(f.fileno())
    pack.require((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)
                 == (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),
                 "protected dependency changed during the read")
    return {"size": before.st_size, "sha256": digest}


def _pin(item):
    path = _immutable(item["path"])
    pack.require(str(path) == item["resolved"] and _row(path) == {k:item[k] for k in ("size", "sha256")},
                 "observed sysroot or loader input does not match lab qualification")
    return path


def _invoke(argv, *, env=ENV, trace=False):
    result = subprocess.run([str(x) for x in argv], capture_output=True, check=False,
                            stdin=subprocess.DEVNULL, env={**env, **({"LD_DEBUG":"libs,files"} if trace else {})},
                            timeout=45)
    pack.require(result.returncode == 0, "protected lab consumer subprocess failed")
    return result


def _trace(result):
    rows = {_immutable(p) for p in re.findall(rb"calling init:\s+(/\S+)", result.stderr)
            for p in (os.fsdecode(p),)}
    pack.require(bool(rows), "qualified consumer reported no loader initializations")
    return rows


def _interp(path):
    with path.open("rb") as f:
        h = f.read(64)
        pack.require(len(h) == 64 and h[:7] == b"\x7fELF\x02\x01\x01"
                     and struct.unpack_from("<H", h, 18)[0] == 62, "expected little-endian ELF64 AMD64")
        offset, = struct.unpack_from("<Q", h, 32)
        width, count = struct.unpack_from("<HH", h, 54)
        pack.require(width == 56 and 0 < count < 128, "invalid ELF program headers")
        values = []
        for i in range(count):
            f.seek(offset + i * width)
            typ, _, off, _, _, length, _, _ = struct.unpack("<IIQQQQQQ", f.read(width))
            if typ == 3:
                pack.require(1 < length < 256, "unsupported ELF interpreter")
                f.seek(off)
                data = f.read(length)
                pack.require(data[-1:] == b"\x00" and b"\x00" not in data[:-1], "invalid interpreter path")
                values.append(os.fsdecode(data[:-1]))
        pack.require(values == [LOADER], "compiler, linker or application interpreter is outside the lab contract")
        return _immutable(LOADER)


@dataclass(frozen=True, slots=True, init=False)
class ConsumedDependencies:
    _issuer: object
    _lifetime: object
    _mount: tuple
    _staged: pack.VerifiedPack
    inventory: bytes
    compiler_sha256: str
    native_sha256: str
    output_sha256: str

    @property
    def digest(self):
        return pack.sha256(self.inventory)

    def verify(self, staged, *, manifest_sha, compiler_sha, lane, profile, expected):
        pack.require(getattr(self, "_issuer", None) is _ISSUER and self._lifetime.open
                     and self._mount == _closure_mount(), "dependency evidence is not a live protected-lab witness")
        pack.require(staged is self._staged and lane == "core-c" and profile == "O0"
                     and self.native_sha256 == manifest_sha == staged.manifest_sha256
                     and self.compiler_sha256 == compiler_sha and self.digest == expected,
                     "observed dependency closure does not match signed release binding")
        staged.recheck()


@dataclass(slots=True)
class _Lifetime:
    open: bool = True


@contextmanager
def consume_lab_core(install, qualification_digest):
    """Run a bounded native LLVM lab workload, yielding original pack and live witness.

    Only broker-launched lab code should call this API. Sealed contents and the
    tested bootstrap namespace, Python verifier and kernel are assumptions.
    Application sources/artifacts and mutable production launches are not covered.
    """
    import json
    mount = _closure_mount()
    install = Path(install).resolve(strict=True)
    work = Path.cwd()
    pack.require(work == Path("/work") and stat.S_IMODE(work.stat().st_mode) == 0o700
                 and not os.getenv("PATH") and not Path("/etc/ld.so.cache").exists()
                 and not Path("/etc/ld.so.preload").exists(), "unexpected protected lab environment")
    pack.require(not any(k.startswith(("LD_", "DYLD_")) for k in os.environ),
                 "ambient loader selectors are not allowed in the lab")
    pack.require(not any((Path(d)/n).exists() for d in ("/bin","/usr/bin","/usr/local/bin")
                         for n in ("clang","clang++","gcc","g++","cc","c++")),
                 "host compiler paths are not part of this dependency lab")
    phase2 = install / "phase2"
    config_path = _immutable(phase2 / "lab-qualification.json")
    raw_config = pack.read_bounded_file(config_path, pack.LAB_QUALIFICATION_LIMIT)
    pack.require(pack.valid_sha(qualification_digest) and pack.sha256(raw_config) == qualification_digest,
                 "unsupported lab qualification anchor")
    cfg = pack.parse_lab_qualification(raw_config)
    verifier = _immutable(phase2 / pack.STRICT_VERIFIER_FILE)
    verifier_pin = _row(verifier)
    pack.require(verifier_pin == {k: cfg["strict_verifier"][k] for k in ("size", "sha256")},
                 "strict verifier does not match lab qualification")
    pack.initialize_strict_verifier(verifier, cfg["strict_verifier"]["sha256"])
    host = cfg["host"]
    pack.require("r15" not in cfg, "R1.5 runtime variants are not qualified in this dependency lab")
    compiler = _immutable(install / "bin/freak")
    linker = _immutable(phase2 / "ld.lld")
    compiler_pin = _row(compiler)
    linker_pin = _row(linker)
    pack.require(compiler_pin == cfg["compiler"] and linker_pin == {k:host["lld"][k] for k in ("size","sha256")},
                 "compiler or linker does not match lab qualification")
    roots = {role:_pin(row) for role,row in host["sysroot"].items()}
    support = {role:_pin(row) for role,row in host["lld"]["loader_dependencies"].items()}
    loader = roots["ld-linux-x86-64.so.2"]
    pack.require(_interp(compiler) == _interp(linker) == loader, "lab interpreter mismatch")
    compiler_trace = _trace(_invoke([compiler,"--version"],trace=True))
    compiler_support = {"libc.so.6":roots["libc.so.6"],"libm.so.6":roots["libm.so.6"],"libz.so.1":support["libz.so.1"]}
    pack.require(compiler_trace == {loader,*compiler_support.values()},
                 "compiler initializations differ from the qualified loader closure")
    request = pack.PackRequest(pack.X86_64_TARGET, pack.X86_64_ABI,"x86-64","",pack.FREAK_ABI,pack.RUNTIME_API,
                               cfg["source_commit"],"O0","core",pack.sysroot_identity(host["sysroot"]))
    trust = pack.PackTrust(bytes.fromhex(cfg["public_der"]),cfg["public_sha256"],cfg["required_pack_version"])
    pack_root = phase2 / "pack-O0"
    manifest = pack.read_bounded_file(_immutable(pack_root/"manifest.json"),pack.MANIFEST_LIMIT)
    with pack.verify_and_stage(pack_root,request,trust,staging_parent=work) as staged:
        names = staged.cache_identity()["artifacts"][:len(pack.OBJECTS)]
        runtime = {Path(r["path"]).name:_immutable(pack_root/r["path"]) for r in names}
        pack.require(all(_row(runtime[Path(r["path"]).name]) == {k:r[k] for k in ("size","sha256")} for r in names),
                     "read-only runtime objects do not match signed native pack")
        source = work / "dependency_probe.fk"
        with source.open("x", encoding="ascii") as f:
            f.write(f'task main() {{ say "{MARKER}" }}\n')
        native = _invoke([compiler,"build",source.name,"--llvm","--opt=0","--lto=off"],env=CLI_ENV)
        pack.require(b"irbuilder: irbuilder" in native.stdout, "the native embedded compiler was not used")
        compiled = work / "dependency_probe.phase2"
        app_object = work / "dependency_probe.phase2.obj.ib.o"
        inputs = {role:plan.bind(p) for role,p in {**roots,**runtime,"ld.lld":linker}.items()}
        replay = work / "dependency_replay"
        linked = plan.build_plan([plan.inspect_relocatable(app_object)],inputs,
                                 runtime_pack_id=staged.manifest_sha256,output=replay)
        linked.verify()
        staged.recheck()
        paths = ":".join(sorted({str(p.parent) for p in support.values()}))
        link_run = _invoke([loader,"--inhibit-cache","--library-path",paths,*linked.argv],trace=True)
        observed = _trace(link_run)
        pack.require(observed == {loader,*support.values()}, "actual linker loaders differ from qualified closure")
        actual = linked.verify_output()
        linked.verify()
        staged.recheck()
        pack.require(plan.bind(compiled).sha256 == actual.sha256 and _interp(replay)==loader,
                     "independent protected link did not reproduce the stock native executable")
        launch = _invoke([replay],trace=True)
        app_obs = _trace(launch)
        pack.require(loader in app_obs and app_obs <= {loader,*roots.values(),*support.values()}
                     and launch.stdout == (MARKER+"\n").encode() and plan.bind(replay).sha256 == actual.sha256,
                     "protected replay executable or its loader did not match the ordinary oracle")
        inv = {"schema": SCHEMA,"target":request.target,"profile":"O0","route":"native-irbuilder",
               "compiler":compiler_pin,"compiler_source":cfg["source_commit"],"loader":_row(loader),
               "strict_verifier":{**verifier_pin, "policy":pack.STRICT_SIGNATURE_POLICY},
               "compiler_loader_support":{k:_row(p) for k,p in compiler_support.items()},
               "linker":linker_pin,"linker_loader_support":{k:_row(p) for k,p in support.items()},
               "sysroot":{k:_row(p) for k,p in roots.items()},
               "runtime":{r["role"]:_row(runtime[Path(r["path"]).name]) for r in names},
               "pack_manifest_sha256":staged.manifest_sha256}
        life = _Lifetime()
        witness = object.__new__(ConsumedDependencies)
        for k,v in {"_issuer":_ISSUER,"_lifetime":life,"_mount":mount,"_staged":staged,
                    "inventory":pack.canonical_json(inv),"compiler_sha256":compiler_pin["sha256"],
                    "native_sha256":staged.manifest_sha256,"output_sha256":actual.sha256}.items():
            object.__setattr__(witness,k,v)
        try:
            yield staged, manifest, witness, {"protected_replay_identical":True,
                  "compiler_version_loader_initializations":len(compiler_trace),
                  "actual_linker_initializations":len(observed),
                  "actual_direct_app_initializations":len(app_obs),"app_stdout":launch.stdout.decode()}
        finally:
            life.open = False
