"""Authenticated R1.5 add-on for the experimental Linux x64 core pack.

Only trusted installation qualification chooses this verifier, its key, the
exact admission implementation, and all input digests. Plan types still come
from the qualified producer, not from claims inferred from ELF.
"""

from dataclasses import asdict, dataclass
import hmac
import json
import re

import runtime_pack as pack

SCHEMA = "freak-authenticated-runtime-pack-r15/1"
CACHE_LANE = "uncoupling-phase2-authenticated-runtime-pack-r15/1"
SIGNATURE_CONTEXT = b"FREAK-RUNTIME-PACK-R15-V1\n"
PRODUCER_SCHEMA = "freak-runtime2freak-r15-producer/1"
CORE_PRODUCER_SCHEMA = "freak-runtime2freak-r15-pack-producer/1"
PLAN_LIMIT = 256 << 10
RECEIPT_LIMIT = 64 << 10
PROVENANCE_LIMIT = 64 << 10
OBJECT_LIMIT = 1 << 20
ARCHIVE_LIMIT = 8 << 20
BYTEBUFFER_MACRO = "-DFREAK_RUNTIME2FREAK_BYTEBUFFER=1"
COMMIT = re.compile(r"[a-f0-9]{40}\Z")
_HEADER = 60


@dataclass(frozen=True, slots=True)
class Pin:
    flavor: str
    kind: str
    admitted_plan_sha256: str
    receipt_sha256: str
    artifact_sha256: str
    producer_manifest_sha256: str


def validate_pin(pin):
    pack.require(type(pin) is Pin and pin.flavor in ("additive", "bytebuffer") and
                 pin.kind in ("object", "archive") and
                 all(pack.valid_sha(digest) for digest in (
                     pin.admitted_plan_sha256, pin.receipt_sha256, pin.artifact_sha256,
                     pin.producer_manifest_sha256)), "unsupported R1.5 consumer pins")


def _archive_objects(raw, module_names):
    """Extract only the admitted short-name members, then recheck with R1.5.

    This walks bounded binary snapshots in memory; no extraction to disk and
    no tool invocation. R1.5 owns full member, determinism and index checks.
    """
    pack.require(8 <= len(raw) <= ARCHIVE_LIMIT and raw.startswith(b"!<arch>\n"),
                 "R1.5 link input must be a bounded regular archive")
    pos, objects, count = 8, {}, 0
    while pos < len(raw):
        header = raw[pos:pos + _HEADER]
        size_field = header[48:58].rstrip(b" ")
        pack.require(len(header) == _HEADER and size_field.isdigit(),
                     "invalid R1.5 archive member length")
        start, size = pos + _HEADER, int(size_field)
        stop = start + size
        pack.require(0 < size and stop + size % 2 <= len(raw), "R1.5 archive member exceeds its input")
        name = header[:16].rstrip(b" ")
        if count == 0:
            pack.require(name == b"/", "missing R1.5 archive index")
        else:
            pack.require(count <= len(module_names) and
                         name == module_names[count - 1].encode("ascii") + b"/" and size <= OBJECT_LIMIT,
                         "R1.5 archive member does not match the admitted module order")
            objects[module_names[count - 1]] = raw[start:stop]
        pos, count = stop + size % 2, count + 1
    pack.require(tuple(objects) == tuple(module_names), "incomplete R1.5 archive member set")
    return objects


def _validate_producer(doc, request, flavor, plan, checker_sha256):
    pack.require(type(doc) is dict and set(doc) == {"schema", "compiler_commit", "compiler_sha256",
                 "admitter_sha256", "coordinator_sha256", "backend", "tool_sha256", "profile",
                 "target", "sources"} and doc["schema"] == PRODUCER_SCHEMA,
                 "invalid R1.5 standalone producer provenance schema")
    pack.require(type(doc["compiler_commit"]) is str and COMMIT.fullmatch(doc["compiler_commit"]) and
                 all(pack.valid_sha(doc[field]) for field in ("compiler_sha256", "admitter_sha256",
                                                              "coordinator_sha256")) and
                 doc["admitter_sha256"] == checker_sha256 and
                 doc["profile"] == request.profile and doc["target"] == request.target,
                 "R1.5 producer compiler, admission, profile or target mismatch")
    pack.require((doc["backend"] in ("embedded-llvm", "native-irbuilder") and doc["tool_sha256"] is None) or
                 (doc["backend"] in ("c", "llvm") and pack.valid_sha(doc["tool_sha256"])),
                 "unsupported R1.5 producer backend or tool pin")
    # The generic ELF witness validator permits more SysV signatures than
    # the supported compiler producer. Do not attest a native-only witness
    # as a compiler-emittable runtime plan. Imports match these providers.
    pack.require(all(abi.startswith("i64(") for _, abi in plan.providers.values()),
                 "standalone compiler producer requires i64 results")
    sources = doc["sources"]
    pack.require(type(sources) is dict and set(sources) == set(plan.dependencies) and
                 all(pack.valid_sha(value) for value in sources.values()),
                 "R1.5 producer source pins do not match the admission plan")
    if flavor == "bytebuffer":
        pack.require(sources.keys() == {"bytebuffer.o"} and
                     plan.providers == {"r2f_bb_bswap64": ("bytebuffer.o", "i64(i64)")} and
                     not plan.dependencies["bytebuffer.o"], "unexpected ByteBuffer provider ABI")


def _validate_core_producer(doc, request, flavor):
    pack.require(type(doc) is dict and set(doc) == {"schema", "standalone", "core"} and
                 doc["schema"] == CORE_PRODUCER_SCHEMA, "invalid R1.5 pack producer provenance schema")
    core = doc["core"]
    pack.require(type(core) is dict and set(core) == {"revision", "gcc", "gcc_sha256", "runtime"} and
                 core["revision"] == request.compiler_base and type(core["gcc"]) is str and
                 re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,3}", core["gcc"]) and
                 pack.valid_sha(core["gcc_sha256"]) and type(core["runtime"]) is dict and
                 core["runtime"].keys() == {"llvm-runtime", "core-runtime"},
                 "invalid core producer provenance in R1.5 pack")
    for role, record in core["runtime"].items():
        macro = [BYTEBUFFER_MACRO] if role == "core-runtime" and flavor == "bytebuffer" else []
        expected_flags = ["-" + request.profile, "-g", "-m64", "-march=x86-64", "-mtune=generic",
                          "-fPIC", "-fno-lto", "-D_CRT_SECURE_NO_WARNINGS", *macro]
        pack.require(type(record) is dict and set(record) == {"source_sha256", "flags"} and
                     pack.valid_sha(record["source_sha256"]) and record["flags"] == expected_flags,
                     "core producer source or flags do not match the R1.5 qualification")


def admit_snapshots(flavor, kind, request, checker, checker_sha256, artifact, raw_plan, raw_receipt,
                    raw_provenance):
    """Check all links between canonical evidence and the exact binary payload."""
    pack.require(0 < len(raw_plan) <= PLAN_LIMIT and 0 < len(raw_receipt) <= RECEIPT_LIMIT and
                 0 < len(raw_provenance) <= PROVENANCE_LIMIT, "R1.5 evidence exceeds its size policy")
    doc = pack._parse_manifest(raw_plan)
    receipt = pack._parse_manifest(raw_receipt)
    provenance = pack._parse_manifest(raw_provenance)
    _validate_core_producer(provenance, request, flavor)
    try:
        validated = checker.validate_plan(doc)
        names = [module.object_name for module in validated.modules]
        _validate_producer(provenance["standalone"], request, flavor, validated, checker_sha256)
        if kind == "object":
            pack.require(len(names) == 1 and not validated.modules[0].imports and
                         0 < len(artifact) <= OBJECT_LIMIT,
                         "an R1.5 object must be one closed independent module")
            objects, field = {names[0]: artifact}, "object_sha256"
        else:
            pack.require(kind == "archive", "invalid qualified R1.5 input kind")
            objects, field = _archive_objects(artifact, names), "archive_sha256"
        graph = checker.check_objects(doc, objects)
        if kind == "archive":
            checker.check_archive(artifact, objects, doc)
    except checker.Reject as err:
        raise pack.PackError(f"R1.5 admission evidence refused: {err}") from err
    # The R1.5 receipt hashes the canonical normalized plan without the LF.
    report = {
        "schema": checker.REPORT_SCHEMA, "target": request.target,
        "plan_sha256": pack.sha256(raw_plan[:-1]),
        "objects": [{"object": name, "sha256": pack.sha256(objects[name]),
                     "dependencies": sorted(graph[name])} for name in graph],
        field: pack.sha256(artifact),
    }
    pack.require(receipt == report, "R1.5 receipt does not bind this artifact, typed plan and graph")
    return Pin(flavor, kind, report["plan_sha256"], pack.sha256(raw_receipt), report[field],
               pack.sha256(raw_provenance))


@dataclass(frozen=True, slots=True)
class _Policy:
    pin: Pin
    checker: object
    checker_sha256: str

    schema = SCHEMA
    cache_lane = CACHE_LANE
    signature_context = SIGNATURE_CONTEXT

    @property
    def producer_manifest_sha256(self):
        return self.pin.producer_manifest_sha256

    def qualification(self):
        return asdict(self.pin)

    def artifact_specs(self, profile):
        return artifact_specs(profile, self.pin.kind)

    def preflight(self, source_fd, records, request):
        evidence = {}
        snapshots = []
        specs = self.artifact_specs(request.profile)
        for record, (role, path, limit) in zip(records[-len(specs):], specs, strict=True):
            raw = pack._read_bounded_at(source_fd, path, limit)
            pack.require(len(raw) == record.size and hmac.compare_digest(pack.sha256(raw), record.sha256),
                         f"R1.5 pack snapshot disagrees with signed record: {role}")
            evidence[path] = raw
            snapshots.append(raw)
        found = admit_snapshots(self.pin.flavor, self.pin.kind, request, self.checker,
                               self.checker_sha256, *snapshots)
        pack.require(found == self.pin, "R1.5 evidence does not match the independent consumer pins")
        return evidence


def artifact_specs(profile, kind):
    pack.require(profile in ("O0", "O2", "O3") and kind in ("object", "archive"),
                 "invalid R1.5 artifact profile or kind")
    artifact = "standalone.o" if kind == "object" else "standalone.a"
    return (
        ("r15-runtime", f"runtime/{profile}/{artifact}", OBJECT_LIMIT if kind == "object" else ARCHIVE_LIMIT),
        ("r15-plan", "admission/plan.json", PLAN_LIMIT),
        ("r15-receipt", "admission/receipt.json", RECEIPT_LIMIT),
        ("r15-producer", "admission/provenance.json", PROVENANCE_LIMIT),
    )


def manifest_bytes(request, pack_version, records, pin):
    pack._validate_request(request)
    validate_pin(pin)
    return pack._manifest_bytes(request, pack_version, records, pin.producer_manifest_sha256,
                                _Policy(pin, None, ""))


def verify_and_stage(pack_root, request, trust, pin, *, checker, checker_sha256, staging_parent=None):
    """Never select an R1.5 variant, checker, key or pins from pack contents."""
    validate_pin(pin)
    pack.require(pack.valid_sha(checker_sha256), "missing qualified R1.5 admission implementation hash")
    return pack._verify_and_stage(pack_root, request, trust, staging_parent=staging_parent,
                                 variant=_Policy(pin, checker, checker_sha256))


def canonical_candidate(raw):
    """Canonicalize trusted producer files; signed consumer files must already be canonical."""
    try:
        doc = json.loads(raw.decode("ascii"), object_pairs_hook=pack._no_duplicate_keys,
                         parse_int=pack._int, parse_float=pack._reject_number,
                         parse_constant=pack._reject_number)
        return pack.canonical_json(doc)
    except (UnicodeError, ValueError, RecursionError) as err:
        raise pack.PackError("invalid R1.5 candidate JSON") from err
