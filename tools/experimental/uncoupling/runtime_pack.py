#!/usr/bin/python3
"""Phase 2 local Linux runtime-pack verifier. The consumer never signs packs."""

from contextlib import contextmanager, ExitStack
from dataclasses import asdict, dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import threading


SCHEMA = "freak-authenticated-runtime-pack/1"
CACHE_LANE = "uncoupling-phase2-authenticated-runtime-pack/1"
SIGNATURE_CONTEXT = b"FREAK-RUNTIME-PACK-V1\n"
ED25519_SPKI_PREFIX = bytes.fromhex("302a300506032b6570032100")
PUBLIC_KEY_SIZE = len(ED25519_SPKI_PREFIX) + 32
SIGNATURE_SIZE = 64
MANIFEST_LIMIT = 16384
OBJECT_LIMIT = 32 * 1024 * 1024
LICENSE_LIMIT = 64 * 1024
SERIAL_LIMIT = 2**31 - 1
STRICT_SIGNATURE_POLICY = "ed25519-prime-order-v1"
STRICT_VERIFIER_FILE = "strict_ed25519_verifier.so"
STRICT_VERIFIER_LIMIT = 2 << 20
LAB_QUALIFICATION_SCHEMA = "phase2-elf-v2-strict-ed25519"
# Linux memfd_create(2) execution opt-in, for Python without this name yet.
_LINUX_MFD_EXEC = getattr(os, "MFD_EXEC", 0x0010)
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
OBJECTS = ("freak_llvm_runtime.o", "freak_runtime.o")
LICENSES = ("FREAK-LICENSE", "llhttp-LICENSE", "llhttp-LICENSE-MIT")
X86_64_TARGET = "x86_64-unknown-linux-gnu"
X86_64_ABI = "System V AMD64 GNU LP64"
PHASE1_BASE = "78fa79c1fca71275899ddabf44aef94b59d9764c"
FREAK_ABI = "freak-v3-abi-1"
RUNTIME_API = "freak-v3-runtime-api-8"
CODEGEN_CONTRACT = (
    ("llvm", "22.1.8"),
    ("format", "ELF64-LE-AMD64-ET_REL"),
    ("data_layout", "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"),
    ("relocation", "pic"),
    ("code_model", "LLVM target default"),
    ("lto", "off"),
    ("debug", "dwarf-g"),
    ("instrumentation", "none"),
    ("runtime_kind", "native-object"),
)


class PackError(Exception):
    """The pack was not admitted; never fall back to another pack or route."""


@dataclass(frozen=True, slots=True)
class PackRequest:
    target: str
    abi: str
    cpu: str
    cpu_features: str
    freak_abi: str
    runtime_api: str
    compiler_base: str
    profile: str
    feature: str
    sysroot_sha256: str


@dataclass(frozen=True, slots=True)
class PackTrust:
    public_key_der: bytes
    public_key_sha256: str
    required_pack_version: int


@dataclass(frozen=True, slots=True)
class Artifact:
    role: str
    path: str
    size: int
    sha256: str


def require(condition, message):
    if not condition:
        raise PackError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def valid_sha(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def canonical_json(doc):
    """ASCII; scalar integers; byte-sorted keys; no whitespace except final LF."""
    return (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("ascii")


def phase1_request(profile, sysroot_sha256):
    """Lab tuple for consumers; caller supplies the qualified sysroot identity."""
    return PackRequest(X86_64_TARGET, X86_64_ABI, "x86-64", "", FREAK_ABI, RUNTIME_API,
                       PHASE1_BASE, profile, "core", sysroot_sha256)


def sysroot_identity(sysroot_pins):
    """Digest the approved Phase 1 host pins['sysroot']; not a host qualification."""
    return sha256(canonical_json(sysroot_pins))


def _version(x):
    return type(x) is int and 1 <= x <= SERIAL_LIMIT


def _validate_request(request):
    require(type(request) is PackRequest, "invalid consumer qualification request")
    require(request.target == X86_64_TARGET and request.abi == X86_64_ABI and
            request.cpu == "x86-64" and request.cpu_features == "" and
            request.freak_abi == FREAK_ABI and request.runtime_api == RUNTIME_API and
            request.profile in ("O0", "O2", "O3") and request.feature == "core" and
            type(request.compiler_base) is str and
            re.fullmatch(r"[0-9a-f]{40}", request.compiler_base) is not None and
            valid_sha(request.sysroot_sha256), "unsupported consumer qualification tuple")


def _validate_trust(trust):
    require(type(trust) is PackTrust, "invalid out-of-band runtime-pack policy")
    require(valid_sha(trust.public_key_sha256) and
            hmac.compare_digest(admitted_key_fingerprint(trust.public_key_der), trust.public_key_sha256),
            "trusted runtime signing key pin mismatch")
    require(_version(trust.required_pack_version), "invalid pinned runtime-pack version")


def artifact_roles(profile):
    require(profile in ("O0", "O2", "O3"), "unknown runtime-pack optimization profile")
    return (
        ("llvm-runtime", f"runtime/{profile}/{OBJECTS[0]}"),
        ("core-runtime", f"runtime/{profile}/{OBJECTS[1]}"),
        ("freak-license", f"licenses/{LICENSES[0]}"),
        ("llhttp-license", f"licenses/{LICENSES[1]}"),
        ("llhttp-mit-license", f"licenses/{LICENSES[2]}"),
    )


def manifest_bytes(request, pack_version, records, producer_manifest_sha256):
    """Canonical producer serialization. The verifier applies the same strict schema."""
    _validate_request(request)
    return _manifest_bytes(request, pack_version, records, producer_manifest_sha256)


def _manifest_bytes(request, pack_version, records, producer_manifest_sha256, variant=None):
    doc = {
        "schema": SCHEMA if variant is None else variant.schema,
        "pack_version": pack_version,
        "qualification": asdict(request),
        "codegen_contract": dict(CODEGEN_CONTRACT),
        "producer_manifest_sha256": producer_manifest_sha256,
        "artifacts": [asdict(record) for record in records],
    }
    if variant is not None:
        doc["standalone"] = variant.qualification()
    _validate_manifest(doc, request, pack_version, variant)
    return canonical_json(doc)


def _absolute(path):
    path = Path(path).absolute()
    require(path.anchor == "/" and ".." not in path.parts, "invalid Linux pack or staging path")
    return path


def _open_directory(path, *, stage_parent=False):
    path = _absolute(path)
    fd = os.open("/", DIR_FLAGS)
    try:
        if stage_parent:
            _safe_stage_ancestor(fd)
        for part in path.parts[1:]:
            next_fd = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = next_fd
            if stage_parent:
                _safe_stage_ancestor(fd)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _safe_stage_ancestor(fd):
    info = os.fstat(fd)
    require(info.st_uid in (0, os.geteuid()) and
            (not info.st_mode & 0o022 or info.st_mode & stat.S_ISVTX),
            "staging parent must have trusted owned/protected ancestors")


@contextmanager
def _directory(path, *, stage_parent=False):
    fd = _open_directory(path, stage_parent=stage_parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _regular_at(root_fd, relative):
    # Path components are fixed by the schema below or by internal callers.
    parts = relative.split("/")
    require(all(p not in ("", ".", "..") for p in parts), "invalid relative pack path")
    try:
        with ExitStack() as stack:
            parent = root_fd
            for part in parts[:-1]:
                parent = os.open(part, DIR_FLAGS, dir_fd=parent)
                stack.callback(os.close, parent)
            fd = os.open(parts[-1], FILE_FLAGS, dir_fd=parent)
            stack.callback(os.close, fd)
            info = os.fstat(fd)
            require(stat.S_ISREG(info.st_mode), f"not a regular pack file: {relative}")
            yield fd, info
    except OSError as err:
        raise PackError(f"pack file unavailable: {relative}: {err.strerror}") from err


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _copy_or_hash(fd, before, limit, label, dest=None):
    require(0 < before.st_size <= limit, f"pack file exceeds size policy: {label}")
    digest = hashlib.sha256()
    prefix = b""
    total = 0
    while True:
        chunk = os.read(fd, min(1024 * 1024, before.st_size - total + 1))
        if not chunk:
            break
        total += len(chunk)
        require(total <= before.st_size, f"pack file changed during read: {label}")
        if len(prefix) < 64:
            prefix += chunk[:64 - len(prefix)]
        if dest is not None:
            dest.write(chunk)
        digest.update(chunk)
    require(total == before.st_size and _identity(os.fstat(fd)) == _identity(before),
            f"pack file changed during read: {label}")
    return total, digest.hexdigest(), prefix


def _read_bounded_at(root_fd, name, limit):
    with _regular_at(root_fd, name) as (fd, info):
        require(0 < info.st_size <= limit, f"pack file exceeds size policy: {name}")
        # Avoid short-read assumptions for intermediate reads on unusual filesystems.
        acc = bytearray()
        while len(acc) <= limit:
            chunk = os.read(fd, limit + 1 - len(acc))
            if not chunk:
                break
            acc.extend(chunk)
        require(len(acc) == info.st_size and _identity(os.fstat(fd)) == _identity(info),
                f"pack file changed during read: {name}")
        return bytes(acc)


def read_bounded_file(path, limit):
    """Read small regular explicit trustworthy policy files without path symlinks."""
    path = _absolute(path)
    with _directory(path.parent) as parent:
        return _read_bounded_at(parent, path.name, limit)


def _no_duplicate_keys(items):
    doc = {}
    for key, value in items:
        require(key not in doc, "duplicate key in signed runtime-pack manifest")
        doc[key] = value
    return doc


def _int(text):
    require(len(text) <= 10, "integer exceeds runtime-pack schema limits")
    return int(text)


def _reject_number(_):
    raise PackError("floating-point and non-finite numbers are forbidden in runtime-pack manifest")


def _parse_manifest(raw):
    try:
        doc = json.loads(raw.decode("ascii"), object_pairs_hook=_no_duplicate_keys, parse_int=_int,
                         parse_float=_reject_number, parse_constant=_reject_number)
        require(canonical_json(doc) == raw, "signed runtime-pack manifest is not canonical")
        return doc
    except (UnicodeError, ValueError, RecursionError) as err:
        raise PackError("malformed signed runtime-pack manifest") from err


LAB_QUALIFICATION_LIMIT = 1 << 20
_LAB_QUALIFICATION_KEYS = frozenset({
    "schema", "source_commit", "host", "compiler", "std", "runtime",
    "public_der", "public_sha256", "required_pack_version", "python",
    "strict_verifier", "modules",
})


def parse_lab_qualification(raw):
    """Parse only canonical lab configuration bytes, never authenticate them.

    The caller must be an authenticated loader and independently qualify the
    referenced inputs. No ordinary/R1.5 parser split is permitted.
    """
    require(type(raw) is bytes and 0 < len(raw) <= LAB_QUALIFICATION_LIMIT,
            "lab qualification exceeds size policy")
    doc = _parse_manifest(raw)
    require(type(doc) is dict and doc.keys() in (
                _LAB_QUALIFICATION_KEYS, _LAB_QUALIFICATION_KEYS | {"r15"})
            and doc["schema"] == LAB_QUALIFICATION_SCHEMA,
            "invalid local qualification")
    pin = doc["strict_verifier"]
    require(type(pin) is dict and pin.keys() == {"sha256", "size", "policy"} and
            valid_sha(pin["sha256"]) and type(pin["size"]) is int and
            0 < pin["size"] <= STRICT_VERIFIER_LIMIT and
            pin["policy"] == STRICT_SIGNATURE_POLICY, "invalid strict verifier qualification")
    return doc


def _validate_manifest(doc, request, version, variant=None):
    fields = {"schema", "pack_version", "qualification", "codegen_contract",
              "producer_manifest_sha256", "artifacts"}
    if variant is not None:
        fields.add("standalone")
    require(type(doc) is dict and set(doc) == fields and
            doc["schema"] == (SCHEMA if variant is None else variant.schema),
            "unsupported runtime-pack manifest schema")
    require(_version(version) and _version(doc["pack_version"]) and doc["pack_version"] == version,
            "runtime-pack version does not match the pinned policy")
    qualification = doc["qualification"]
    require(type(qualification) is dict and qualification.keys() == asdict(request).keys(),
            "runtime-pack qualification schema mismatch")
    for name, value in asdict(request).items():
        require(type(qualification[name]) is str and qualification[name] == value,
                f"runtime-pack qualification mismatch: {name}")
    require(doc["codegen_contract"] == dict(CODEGEN_CONTRACT), "runtime-pack codegen contract mismatch")
    require(valid_sha(doc["producer_manifest_sha256"]), "invalid producer provenance digest")
    expected = tuple((role, path, OBJECT_LIMIT if index < len(OBJECTS) else LICENSE_LIMIT)
                     for index, (role, path) in enumerate(artifact_roles(request.profile)))
    if variant is not None:
        require(doc["standalone"] == variant.qualification() and
                doc["producer_manifest_sha256"] == variant.producer_manifest_sha256,
                "standalone pack does not match the independent consumer pins")
        expected += variant.artifact_specs(request.profile)
    entries = doc["artifacts"]
    require(type(entries) is list and len(entries) == len(expected), "wrong runtime-pack artifact count")
    records = []
    for (role, path, limit), record in zip(expected, entries, strict=True):
        require(type(record) is dict and set(record) == {"role", "path", "size", "sha256"} and
                record["role"] == role and record["path"] == path,
                f"unexpected runtime-pack artifact identity or order: {role}")
        require(type(record["size"]) is int and 0 < record["size"] <= limit and valid_sha(record["sha256"]),
                f"invalid runtime-pack artifact size or digest: {role}")
        records.append(Artifact(**record))
    return tuple(records)


# Lab-only adapter bootstrap. An independently authenticated caller must
# supply the expected digest; this process-local guard is not a D0/S1 trust root.
_strict_lock = threading.Lock()
_strict_load_attempted = False
_strict_backend = None
_strict_resident = None


def initialize_strict_verifier(path, expected_digest):
    """Select exactly one authenticated native implementation or refuse."""
    global _strict_load_attempted, _strict_backend, _strict_resident
    require(valid_sha(expected_digest), "out-of-band strict verifier SHA-256 pin required")
    with _strict_lock:
        require(not _strict_load_attempted, "strict verifier reselection requires a fresh process")
        try:
            import ctypes
            import fcntl

            image = read_bounded_file(path, STRICT_VERIFIER_LIMIT)
            require(hmac.compare_digest(sha256(image), expected_digest), "strict verifier SHA-256 pin mismatch")
            fd = os.memfd_create("freak-lab-strict-ed25519", os.MFD_CLOEXEC |
                                 os.MFD_ALLOW_SEALING | _LINUX_MFD_EXEC)
            try:
                pending = memoryview(image)
                while pending:
                    n = os.write(fd, pending)
                    require(n > 0, "could not stage strict verifier")
                    pending = pending[n:]
                os.fchmod(fd, 0o500)
                seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
                fcntl.fcntl(fd, fcntl.F_ADD_SEALS, seals)
                require(fcntl.fcntl(fd, fcntl.F_GET_SEALS) & seals == seals, "could not seal strict verifier")
                with os.fdopen(os.dup(fd), "rb") as staged:
                    staged.seek(0)
                    final = staged.read(len(image) + 1)
                require(len(final) == len(image) and hmac.compare_digest(sha256(final), expected_digest),
                        "staged strict verifier changed")
                # The loader can cache object names. Never retry a dlopen/dlsym
                # attempt or release and recycle a successful mapping's name.
                _strict_load_attempted = True
                lib = ctypes.CDLL(f"/proc/self/fd/{fd}", mode=os.RTLD_NOW | os.RTLD_LOCAL)
                _strict_resident = (fd, lib)
                verify = lib.freak_lab_verify_ed25519
                verify.argtypes = [ctypes.c_char_p, ctypes.c_size_t] * 4
                verify.restype = ctypes.c_int
                admit = lib.freak_ed25519_public_key_admit
                admit.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
                admit.restype = ctypes.c_int
                _strict_backend = (os.getpid(), verify, admit)
            finally:
                if _strict_resident is None:
                    os.close(fd)
        except (OSError, AttributeError, ImportError) as err:
            raise PackError("pinned strict Ed25519 verifier unavailable") from err


def _strict_functions():
    backend = _strict_backend
    require(backend is not None and backend[0] == os.getpid(),
            "pinned strict Ed25519 verifier is not initialized")
    return backend[1:]


def admitted_key_fingerprint(der):
    """Use one strict point policy before the admitted key can gain an ID."""
    require(type(der) is bytes and len(der) == PUBLIC_KEY_SIZE and
            der.startswith(ED25519_SPKI_PREFIX), "trusted runtime key is not Ed25519 SPKI DER")
    _, admit = _strict_functions()
    status = admit(der, len(der))
    require(status != 1, "Ed25519 public key does not meet the strict point policy")
    require(status != 2, "invalid bounded Ed25519 public key input")
    require(status == 0, "native strict Ed25519 backend unavailable")
    return sha256(der)


def _authenticate(raw, signature, key_der, stage, context=SIGNATURE_CONTEXT):
    # Kept for the callers' authenticated staging API; no temporary files or
    # alternate crypto path. The exact immutable bytes are parsed after verify.
    del stage
    require(type(signature) is bytes and len(signature) == SIGNATURE_SIZE,
            "invalid Ed25519 signature length")
    require(all(type(x) is bytes for x in (raw, key_der, context)),
            "native verification requires immutable wire bytes")
    verify, _ = _strict_functions()
    status = verify(key_der, len(key_der), signature, len(signature),
                    context, len(context), raw, len(raw))
    require(status != 1, "runtime-pack Ed25519 signature verification failed")
    require(status != 2, "invalid bounded native verification input")
    require(status == 0, "native strict Ed25519 backend unavailable")


def _match(fd, info, record, *, staged=False, object_file=False, dest=None):
    if staged:
        require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o400 and info.st_nlink == 1,
                f"staged runtime-pack ownership/mode mismatch: {record.role}")
    require(info.st_size == record.size, f"runtime-pack size mismatch: {record.role}")
    _, digest, header = _copy_or_hash(fd, info, record.size, record.role, dest)
    require(hmac.compare_digest(digest, record.sha256), f"runtime-pack SHA-256 mismatch: {record.role}")
    if object_file:
        require(len(header) == 64 and header[:7] == b"\x7fELF\x02\x01\x01" and
                header[16:24] == b"\x01\x00\x3e\x00\x01\x00\x00\x00",
                f"runtime-pack object is not little-endian ELF64 AMD64 ET_REL: {record.role}")
    return _identity(info)


@dataclass(frozen=True, slots=True)
class VerifiedPack:
    request: PackRequest
    pack_version: int
    manifest_sha256: str
    public_key_sha256: str
    producer_manifest_sha256: str
    _artifacts: tuple[Artifact, ...]
    _stage: Path
    _staged_identities: tuple[tuple, ...]
    _variant: object = None

    @property
    def runtime_paths(self):
        """Link in this order; paths are live only inside the staging context."""
        return tuple(self._stage / r.path for r in self._artifacts[:len(OBJECTS)])

    @property
    def standalone_path(self):
        """One separately qualified R1.5 link input, or None for the core lane."""
        if self._variant is None:
            return None
        return self._stage / self._artifacts[len(artifact_roles(self.request.profile))].path

    def recheck(self):
        """Re-read every actual staged file and require the original file identities."""
        try:
            with _directory(self._stage) as root_fd:
                info = os.fstat(root_fd)
                require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o700,
                        "staged runtime-pack directory ownership/mode mismatch")
                for index, (record, identity) in enumerate(zip(self._artifacts, self._staged_identities, strict=True)):
                    with _regular_at(root_fd, record.path) as (fd, info):
                        require(_match(fd, info, record, staged=True, object_file=index < len(OBJECTS)) == identity,
                                f"staged runtime-pack file identity changed: {record.role}")
        except OSError as err:
            raise PackError(f"cannot open verified pack staging: {err.strerror}") from err

    def cache_identity(self):
        """JSON-ready pack component of a new cache namespace, not a cache receipt."""
        identity = {
            "lane": CACHE_LANE if self._variant is None else self._variant.cache_lane,
            "manifest_schema": SCHEMA if self._variant is None else self._variant.schema,
            "signature_policy": STRICT_SIGNATURE_POLICY,
            "pack_version": self.pack_version,
            "public_key_sha256": self.public_key_sha256,
            "manifest_sha256": self.manifest_sha256,
            "producer_manifest_sha256": self.producer_manifest_sha256,
            "qualification": asdict(self.request),
            "codegen_contract": dict(CODEGEN_CONTRACT),
            "artifacts": [asdict(record) for record in self._artifacts],
        }
        if self._variant is not None:
            identity["standalone"] = self._variant.qualification()
        return identity


def verify_and_stage(pack_root, request, trust, *, staging_parent=None):
    """Authenticate a qualified pack and yield staged immutable-by-policy snapshots.

    The consumer must keep the context open until it has linked from runtime_paths
    and call recheck when admitting a cache hit and immediately before linking. An
    OSError in the consumer's with body propagates as a consumer error, not PackError.
    """
    return _verify_and_stage(pack_root, request, trust, staging_parent=staging_parent)


@contextmanager
def _verify_and_stage(pack_root, request, trust, *, staging_parent=None, variant=None):
    _validate_request(request)
    _validate_trust(trust)
    parent = _absolute("/tmp" if staging_parent is None else staging_parent)
    with ExitStack() as stack:
        try:
            with _directory(parent, stage_parent=True):
                pass
            stage = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="freak-runtime-pack-", dir=parent)))
            stage.chmod(0o700)
            with _directory(pack_root) as source_fd:
                raw = _read_bounded_at(source_fd, "manifest.json", MANIFEST_LIMIT)
                signature = _read_bounded_at(source_fd, "manifest.sig", SIGNATURE_SIZE)
                _authenticate(raw, signature, trust.public_key_der, stage,
                              SIGNATURE_CONTEXT if variant is None else variant.signature_context)
                doc = _parse_manifest(raw)
                records = _validate_manifest(doc, request, trust.required_pack_version, variant)
                extra = {} if variant is None else variant.preflight(source_fd, records, request)
                (stage / "runtime").mkdir(mode=0o700)
                (stage / "runtime" / request.profile).mkdir(mode=0o700)
                (stage / "licenses").mkdir(mode=0o700)
                if extra:
                    (stage / "admission").mkdir(mode=0o700)
                identities = []
                for index, record in enumerate(records):
                    destination = stage / record.path
                    with destination.open("xb") as out:
                        if record.path in extra:
                            # These are the exact in-memory snapshots already re-admitted.
                            out.write(extra[record.path])
                        else:
                            with _regular_at(source_fd, record.path) as (source, info):
                                _match(source, info, record, object_file=index < len(OBJECTS), dest=out)
                        out.flush()
                        os.fchmod(out.fileno(), 0o400)
                    with _directory(stage) as stage_fd:
                        with _regular_at(stage_fd, record.path) as (fd, info):
                            identities.append(_match(fd, info, record, staged=True, object_file=index < len(OBJECTS)))
        except OSError as err:
            raise PackError(f"cannot read or stage runtime pack: {err.strerror}") from err
        staged = VerifiedPack(request, doc["pack_version"], sha256(raw), trust.public_key_sha256,
                              doc["producer_manifest_sha256"], records, stage, tuple(identities), variant)
        yield staged


def main(argv=None):
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Verify and stage a local Uncoupling Phase 2 x86-64 core runtime pack")
    parser.add_argument("pack", type=Path)
    parser.add_argument("--profile", choices=("O0", "O2", "O3"), required=True)
    parser.add_argument("--sysroot-sha256", required=True)
    parser.add_argument("--public-key-der", type=Path, required=True)
    parser.add_argument("--public-key-sha256", required=True)
    parser.add_argument("--pack-version", type=int, required=True)
    parser.add_argument("--strict-verifier", type=Path, required=True)
    parser.add_argument("--strict-verifier-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        initialize_strict_verifier(args.strict_verifier, args.strict_verifier_sha256)
        key_der = read_bounded_file(args.public_key_der, PUBLIC_KEY_SIZE)
        trust = PackTrust(key_der, args.public_key_sha256, args.pack_version)
        request = phase1_request(args.profile, args.sysroot_sha256)
        with verify_and_stage(args.pack, request, trust) as verified:
            verified.recheck()
            print(canonical_json(verified.cache_identity()).decode("ascii"), end="")
    except (PackError, OSError) as err:
        print(f"runtime-pack rejected: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
