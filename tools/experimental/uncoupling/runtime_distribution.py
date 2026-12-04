"""Experimental release metadata verifier. No release keys, loader or default path.

A trusted installer supplies the authenticated policy anchor and durable floor.
This module checks signed relationships over bounded snapshots; callers still
must run the closed native-pack verifier and use its admitted immutable bytes.
"""
from dataclasses import dataclass
import re
from types import MappingProxyType

import runtime_pack as pack
import runtime_distribution_revocation as rev
from runtime_dependency_witness import ConsumedDependencies

DOMAIN = b"freak-runtime-distribution-lab/1\x00"
DOCS = ("policy", "install", "recipe", "attestation", "index", "rollback", "builder")
SCHEMAS = {role: "freak-runtime-distribution-lab-" + role + "/1" for role in DOCS}
DELEGATED = ("install", "recipe", "attestation", "index")
BUILDER_ROLE = "builder"
ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,62}\Z")
TARGET = "x86_64-unknown-linux-gnu"
LANES = ("core-c", "r15-external", "r15-fused")
# The independent fused-provider implementation is not enabled by this lab.
NATIVE_LANES = {"core-c": pack.CACHE_LANE,
                "r15-external": "uncoupling-phase2-authenticated-runtime-pack-r15/1"}
LIMIT = pack.MANIFEST_LIMIT
MAX_SLOTS = 24
REVOCATION_POLICY_SCHEMA = "freak-runtime-distribution-lab-policy/2"
ROLLBACK_MAX_SECONDS = 24 * 60 * 60


@dataclass(frozen=True, slots=True)
class Envelope:
    raw: bytes
    signature: bytes


@dataclass(frozen=True, slots=True)
class Floor:
    # Must come from authenticated installation state, not from downloaded
    # metadata. Digest fields disallow divergent documents at the same serial.
    policy: int
    policy_sha: str
    install: int
    install_sha: str
    index: int
    index_sha: str
    packs: tuple = ()  # sorted (lane, profile, highest_seen_version, manifest_digest)
    revoked: tuple = ()
    policy_minimums: tuple = (1, 1, 1)  # install, index and pack minima
    revocation_root: str | None = None  # non-null commits the full exact history


@dataclass(frozen=True, slots=True)
class Policy:
    serial: int
    expires: int
    minimum_install: int
    minimum_index: int
    minimum_pack: int
    digest: str
    governance_key: bytes
    revoked: tuple
    delegated: object  # immutable role map; builder entries also carry authorized identities
    revocation_root: str | None = None
    revocation_transition: rev.Transition | None = None


@dataclass(frozen=True, slots=True)
class Installation:
    serial: int
    expires: int
    policy_sha: str
    digest: str
    payload: object

    def verify_payload_digests(self, actual):
        # The trusted installer calculates this over the exact snapshots that
        # it will subsequently install; values from downloads are not proof.
        pack.require(type(actual) is dict and actual == self.payload,
                     "installed payload digests do not match the authenticated inventory")


@dataclass(frozen=True, slots=True)
class PolicyAdvance:
    # A governance-state advance grants neither artifact nor execution rights.
    floor: Floor
    revocation_transition: rev.Transition | None = None


@dataclass(frozen=True, slots=True)
class ReleaseBinding:
    cache_fragment: bytes
    manifest_sha: str
    dependencies_sha: str
    lane: str
    profile: str
    version: int
    policy_sha: str
    install_sha: str
    deadline: int
    expected: Floor
    floor: Floor
    compiler_sha: str
    revocation_transition: rev.Transition | None = None
    not_before: int | None = None  # Verified issuance for a scoped rollback.

    def verify_native_inputs(self, manifest_snapshot, staged, witness):
        pack.require(type(manifest_snapshot) is bytes and 0 < len(manifest_snapshot) <= LIMIT
                     and pack.sha256(manifest_snapshot) == self.manifest_sha,
                     "real native manifest does not match release binding")
        pack.require(type(witness) is ConsumedDependencies,
                     "live consumed dependency witness required; a digest or record is not evidence")
        witness.verify(staged, manifest_sha=self.manifest_sha, compiler_sha=self.compiler_sha,
                       lane=self.lane, profile=self.profile, expected=self.dependencies_sha)


@dataclass(frozen=True, slots=True)
class NativeAdvance:
    metadata: ReleaseBinding
    staged: pack.VerifiedPack
    manifest_snapshot: bytes
    witness: ConsumedDependencies

    def recheck(self):
        pack.require(type(self.metadata) is ReleaseBinding and type(self.staged) is pack.VerifiedPack,
                     "exact native staged pack required")
        p = self.staged
        m = self.metadata
        m.verify_native_inputs(self.manifest_snapshot, p, self.witness)
        pack.require(m.lane in NATIVE_LANES and p.cache_identity()["lane"] == NATIVE_LANES[m.lane]
                     and p.request.target == TARGET and p.request.profile == m.profile
                     and p.pack_version == m.version and p.manifest_sha256 == m.manifest_sha,
                     "existing native verifier did not admit the selected release pack")
        p.recheck()


def admit_native(metadata, staged, manifest_snapshot, witness):
    """Complete a release transition around an already staged native pack."""
    pack.require(type(metadata) is ReleaseBinding, "verified release metadata required")
    proof = NativeAdvance(metadata, staged, manifest_snapshot, witness)
    proof.recheck()
    return proof


def _fields(doc, names, context):
    pack.require(type(doc) is dict and doc.keys() == set(names.split()),
                 "distribution " + context + " has an unexpected schema")


def _serial(n):
    return type(n) is int and 1 <= n <= 2_147_483_647


def _time(n):
    return type(n) is int and 1 <= n <= 9_999_999_999


def _sha(value):
    pack.require(pack.valid_sha(value), "invalid distribution digest")
    return value


def _id(value):
    pack.require(type(value) is str and ID.fullmatch(value) is not None, "invalid distribution ID")
    return value


def _key(der):
    pack.require(type(der) is bytes, "invalid distribution public key")
    return pack.admitted_key_fingerprint(der)


def context(role):
    pack.require(role in DOCS, "unsupported distribution signature role")
    return DOMAIN + role.encode("ascii") + b"\x00"


def _verify(role, envelope, key, stage):
    pack.require(type(envelope) is Envelope and type(envelope.raw) is bytes
                 and 0 < len(envelope.raw) <= LIMIT and type(envelope.signature) is bytes,
                 "missing or oversized distribution envelope")
    pack._authenticate(envelope.raw, envelope.signature, key, stage, context(role))
    doc = pack._parse_manifest(envelope.raw)
    pack.require(type(doc) is dict and (doc.get("schema") == SCHEMAS[role] or
                      (role == "policy" and doc.get("schema") == REVOCATION_POLICY_SCHEMA)),
                 "unsupported distribution role or schema")
    return doc


def _at_floor(serial, digest, old_serial, old_sha, role):
    pack.require(_serial(serial) and _serial(old_serial) and pack.valid_sha(old_sha)
                 and serial >= old_serial, "distribution " + role + " is below its persisted floor")
    pack.require(serial != old_serial or digest == old_sha,
                 "distribution " + role + " differs at an already seen serial")


def verify_policy(envelope, governance_key, governance_pin, state, now, stage, *, evidence=None):
    pack.require(type(state) is Floor and _time(now), "trusted floor and clock are required")
    pack.require(_key(governance_key) == _sha(governance_pin), "distribution governance key pin mismatch")
    d = _verify("policy", envelope, governance_key, stage)
    summarized = d["schema"] == REVOCATION_POLICY_SCHEMA
    history = "revocations" if summarized else "revoked"
    _fields(d, "schema serial expires minimum_install minimum_index minimum_pack keys " + history, "policy")
    digest = pack.sha256(envelope.raw)
    _at_floor(d["serial"], digest, state.policy, state.policy_sha, "policy")
    pack.require(_time(d["expires"]) and now <= d["expires"], "runtime distribution policy expired")
    minimums = tuple(d[k] for k in ("minimum_install", "minimum_index", "minimum_pack"))
    pack.require(type(state.policy_minimums) is tuple and len(state.policy_minimums) == 3
                 and all(_serial(old) and _serial(new) and new >= old
                         for old, new in zip(state.policy_minimums, minimums, strict=True)),
                 "distribution policy reduced a persisted version floor")
    revoked, root, transition, statuses = (), None, None, ()
    if summarized:
        h = d["revocations"]
        _fields(h, "previous_serial previous_sha parent root add", "revocation transition")
        pack.require(_serial(h["previous_serial"]) and h["previous_serial"] == d["serial"] - 1
                     and type(h["add"]) is list and len(h["add"]) <= rev.BATCH_LIMIT
                     and h["add"] == sorted(set(_sha(k) for k in h["add"])),
                     "invalid revocation transition shape")
        if type(evidence) is bytes:
            evidence = rev.decode_evidence(evidence)
        pack.require(type(evidence) is rev.Evidence and type(evidence.statuses) is tuple
                     and len(evidence.statuses) <= rev.STATUS_LIMIT and type(evidence.updates) is tuple,
                     "bounded revocation evidence required")
        root = _sha(h["root"])
        parent = _sha(h["parent"])
        prev_sha = _sha(h["previous_sha"])
        # Same digest at the already-committed generation: need final status
        # proofs, not a second copy of transition paths for the previous root.
        if d["serial"] != state.policy:
            transition = rev.Transition(h["previous_serial"], prev_sha, parent, root,
                                        tuple(h["add"]), evidence.updates)
        else:
            pack.require(evidence.updates == (), "unexpected historical revocation insertion proof")
        rev.require_forward(state, d["serial"], digest, root, transition, MAX_SLOTS)
        statuses = iter(evidence.statuses)
        no_status = object()
    else:
        pack.require(state.revocation_root is None and evidence is None,
                     "legacy revocations cannot replace summarized history")
        revoked = d["revoked"]
        pack.require(type(revoked) is list and len(revoked) <= MAX_SLOTS
                     and all(pack.valid_sha(x) for x in revoked) and revoked == sorted(set(revoked)),
                     "invalid distribution revocation list")
        pack.require(type(state.revoked) is tuple and len(state.revoked) <= MAX_SLOTS
                     and all(pack.valid_sha(x) for x in state.revoked)
                     and set(state.revoked) <= set(revoked),
                     "distribution policy removed a persisted revocation")
    slots = d["keys"]
    pack.require(type(slots) is list and 4 <= len(slots) <= MAX_SLOTS,
                 "invalid distribution delegation count")
    result = {role: [] for role in (*DELEGATED, BUILDER_ROLE)}
    seen = {governance_pin}
    order = []
    for row in slots:
        is_builder = type(row) is dict and row.get("role") == BUILDER_ROLE
        _fields(row, "role key_id public_der first last" + (" identity" if is_builder else ""),
                "delegated key")
        role, key_id, der = row["role"], _sha(row["key_id"]), row["public_der"]
        pack.require(type(role) is str and role in result and key_id not in seen,
                     "distribution roles must use distinct keys")
        identity = _id(row["identity"]) if is_builder else None
        pack.require(type(der) is str and re.fullmatch(r"[a-f0-9]{%d}" % (2 * pack.PUBLIC_KEY_SIZE), der) is not None,
                     "invalid distribution delegated key encoding")
        public = bytes.fromhex(der)
        pack.require(_key(public) == key_id, "distribution delegated key pin mismatch")
        pack.require(_serial(row["first"]) and _serial(row["last"]) and row["first"] <= row["last"],
                     "invalid distribution key validity range")
        if row["first"] <= d["serial"] <= row["last"]:
            blocked = key_id in revoked
            if summarized:
                status = next(statuses, None)
                pack.require(type(status) is tuple and len(status) == 2, "revocation status proof missing")
                blocked, path = status
                rev.verify_status(root, key_id, blocked, path)
            if not blocked:
                result[role].append((key_id, public, identity) if is_builder else (key_id, public))
        seen.add(key_id)
        order.append((role, key_id))
    pack.require(order == sorted(order), "unordered distribution key policy")
    if summarized:
        pack.require(next(statuses, no_status) is no_status,
                     "unexpected extra revocation status proof")
    # Revoking the final signer intentionally closes that role. The newer
    # policy still has to stick even if an index/replacement is unavailable.
    return Policy(d["serial"], d["expires"], d["minimum_install"], d["minimum_index"],
                  d["minimum_pack"], digest, governance_key, tuple(revoked),
                  MappingProxyType({r: tuple(v) for r, v in result.items()}), root, transition)


def _policy_at_floor(policy, state, now):
    pack.require(type(policy) is Policy and type(state) is Floor and _time(now) and now <= policy.expires,
                 "trusted current policy, floor and clock are required")
    _at_floor(policy.serial, policy.digest, state.policy, state.policy_sha, "policy")
    current = (policy.minimum_install, policy.minimum_index, policy.minimum_pack)
    pack.require(type(state.policy_minimums) is tuple and len(state.policy_minimums) == 3
                 and all(_serial(old) and new >= old for old, new in zip(state.policy_minimums, current)), "stale policy does not retain prior version floors")
    if policy.revocation_root is not None:
        rev.require_forward(state, policy.serial, policy.digest, policy.revocation_root,
                            policy.revocation_transition, MAX_SLOTS)
    else:
        pack.require(state.revocation_root is None and type(state.revoked) is tuple
                     and all(pack.valid_sha(x) for x in state.revoked)
                     and set(state.revoked) <= set(policy.revoked),
                     "stale policy does not retain prior revocations")


def advance_policy(policy, state, now):
    """Persist authenticated revocations separately from release availability."""
    _policy_at_floor(policy, state, now)
    return PolicyAdvance(Floor(
        policy.serial, policy.digest, state.install, state.install_sha, state.index, state.index_sha,
        state.packs, policy.revoked, (policy.minimum_install, policy.minimum_index, policy.minimum_pack),
        policy.revocation_root), policy.revocation_transition)


def _role_verify(policy, role, envelope, key_id, stage):
    candidates = [pub for i, pub in policy.delegated[role] if i == _sha(key_id)]
    pack.require(len(candidates) == 1, "distribution signer is not authorized for " + role)
    d = _verify(role, envelope, candidates[0], stage)
    pack.require(type(d.get("policy")) is int and d["policy"] == policy.serial,
                 "distribution document references a different policy generation")
    return d


def verify_install(policy, envelope, key_id, state, now, product, payload_digests, stage):
    _policy_at_floor(policy, state, now)
    d = _role_verify(policy, "install", envelope, key_id, stage)
    _fields(d, "schema policy serial expires product target payload", "install")
    digest = pack.sha256(envelope.raw)
    _at_floor(d["serial"], digest, state.install, state.install_sha, "installation")
    pack.require(d["serial"] >= policy.minimum_install, "installation is below policy floor")
    pack.require(_time(d["expires"]) and now <= min(policy.expires, d["expires"])
                 and d["product"] == _id(product) and d["target"] == TARGET,
                 "expired or mismatched installation")
    roles = ("compiler", "embedded-llvm", "linker-closure", "pack-worker", "stdlib")
    _fields(d["payload"], " ".join(roles), "installation payload")
    for value in d["payload"].values():
        _sha(value)
    accepted = Installation(d["serial"], d["expires"], policy.digest, digest,
                            MappingProxyType(dict(d["payload"])))
    accepted.verify_payload_digests(payload_digests)
    return accepted


@dataclass(frozen=True, slots=True)
class BuilderObservation:
    # Construct only from independently acquired, authenticated build results
    # at the caller's trust boundary, never from downloaded signed assertions.
    identity: str
    root: str
    recipe: str
    install: str
    manifest_snapshot: bytes
    dependencies: str
    run_record: bytes


def _verify_builders(policy, attestation, stage, observations):
    roots = attestation["roots"]
    pack.require(type(roots) is list and len(roots) == 2, "attestation needs two independent roots")
    pack.require(type(observations) is tuple and len(observations) == 2,
                 "two separately acquired trusted builder observations are required")
    observed = {}
    seen_run_records = set()
    for item in observations:
        pack.require(type(item) is BuilderObservation, "trusted builder observation required")
        identity = _id(item.identity)
        pack.require(identity not in observed, "trusted observations must use distinct builder identities")
        pack.require(type(item.manifest_snapshot) is bytes and 0 < len(item.manifest_snapshot) <= LIMIT
                     and type(item.run_record) is bytes and 0 < len(item.run_record) <= LIMIT,
                     "missing or oversized observed build snapshot or record")
        record_digest = pack.sha256(item.run_record)
        pack.require(record_digest not in seen_run_records,
                     "trusted observations must represent distinct build records")
        seen_run_records.add(record_digest)
        observed[identity] = item, record_digest
    # Require exact snapshot equality as well as digest agreement with the
    # aggregate and downstream native qualification.
    pack.require(observations[0].manifest_snapshot == observations[1].manifest_snapshot,
                 "independently observed manifest snapshots disagree")

    root_order = []
    identities = set()
    for record in roots:
        _fields(record, "key_id witness signature", "signed builder entry")
        key_id = _sha(record["key_id"])
        keys = [(public, identity) for key, public, identity in policy.delegated.get(BUILDER_ROLE, ())
                if key == key_id]
        pack.require(len(keys) == 1, "distribution signer is not an authorized builder")
        public, identity = keys[0]
        signature = record["signature"]
        pack.require(type(signature) is str
                     and re.fullmatch(r"[a-f0-9]{%d}" % (2 * pack.SIGNATURE_SIZE), signature) is not None
                     and type(record["witness"]) is dict, "malformed signed builder witness")
        envelope = Envelope(pack.canonical_json(record["witness"]), bytes.fromhex(signature))
        witness = _verify(BUILDER_ROLE, envelope, public, stage)
        _fields(witness, "schema policy identity root recipe install manifest dependencies evidence",
                "builder witness")
        pack.require(type(witness["policy"]) is int and witness["policy"] == policy.serial
                     and witness["identity"] == identity,
                     "builder witness does not match its authorized identity or policy generation")
        pack.require(identity not in identities, "builder witnesses must use distinct authorized identities")
        identities.add(identity)
        pack.require(witness["recipe"] == attestation["recipe"] and witness["install"] == attestation["install"],
                     "builder witness does not bind the exact authorized recipe and installation")
        pack.require(witness["manifest"] == attestation["output_manifest"]
                     and witness["dependencies"] == attestation["dependencies"],
                     "independent root outputs disagree")
        root_order.append(_sha(witness["root"]))
        pack.require(identity in observed, "missing trusted observation for authorized builder")
        actual, record_digest = observed[identity]
        pack.require(_sha(actual.root) == witness["root"] and _sha(actual.recipe) == witness["recipe"]
                     and _sha(actual.install) == witness["install"]
                     and pack.sha256(actual.manifest_snapshot) == witness["manifest"]
                     and _sha(actual.dependencies) == witness["dependencies"]
                     and record_digest == _sha(witness["evidence"]),
                     "builder witness does not match the independently observed recipe, run or payload")
    pack.require(root_order[0] < root_order[1], "attested roots must be distinct and sorted")


def verify_release(policy, state, now, install, recipe, attest, index, select, stage,
                   *, rollback=None, observations=None):
    """Authenticate one selected pack, producing its exact downstream cache binding.

    recipe, attest, index are (Envelope, approved key ID). install comes
    from verify_install. select is a requested (lane, profile). observations
    is a tuple of two BuilderObservation values from the trusted caller,
    not the attestation or the download. This is metadata admission only.
    Do not execute based solely on a binding.
    """
    _policy_at_floor(policy, state, now)
    pack.require(type(install) is Installation and install.policy_sha == policy.digest
                 and now <= install.expires and install.serial >= policy.minimum_install,
                 "runtime distribution verification requires trusted current installation")
    install_sha, payload, install_serial = install.digest, install.payload, install.serial
    _at_floor(install_serial, install_sha, state.install, state.install_sha, "installation")
    pack.require(type(select) is tuple and len(select) == 2, "invalid release selection")
    lane, profile = select
    pack.require(lane in LANES and profile in ("O0", "O2", "O3"), "unsupported release selection")
    r, a, i = (_role_verify(policy, k, envelope, key, stage)
               for k, (envelope, key) in zip(("recipe", "attestation", "index"),
                                              (recipe, attest, index), strict=True))
    _fields(r, "schema policy target lane profile source producer abi compiler toolchain flags", "recipe")
    _fields(a, "schema policy recipe install output_manifest dependencies roots", "attestation")
    _fields(i, "schema policy serial expires install entries", "index")
    recipe_sha, attestation_sha, index_sha = (pack.sha256(x[0].raw) for x in (recipe, attest, index))
    pack.require(r["target"] == TARGET and r["lane"] == lane and r["profile"] == profile
                 and r["abi"] == pack.FREAK_ABI and r["compiler"] == payload["compiler"],
                 "selected producer recipe does not match installation, ABI or profile")
    for name in ("source", "producer", "compiler", "toolchain", "flags"):
        _sha(r[name])
    pack.require(a["recipe"] == recipe_sha and a["install"] == install_sha,
                 "builder attestation does not cover this recipe and installation")
    for name in ("output_manifest", "dependencies"):
        _sha(a[name])
    _verify_builders(policy, a, stage, observations)
    _at_floor(i["serial"], index_sha, state.index, state.index_sha, "release index")
    pack.require(i["serial"] >= policy.minimum_index and _time(i["expires"])
                 and now <= min(i["expires"], policy.expires) and i["install"] == install_sha,
                 "expired, wrong-install, or older release index")
    entries = i["entries"]
    pack.require(type(entries) is list and 1 <= len(entries) <= MAX_SLOTS, "invalid release index count")
    options = {}
    order = []
    for row in entries:
        _fields(row, "lane profile version manifest recipe attestation", "index entry")
        pair = row["lane"], row["profile"]
        pack.require(type(pair[0]) is str and type(pair[1]) is str
                     and pair[0] in LANES and pair[1] in ("O0", "O2", "O3") and pair not in options
                     and _serial(row["version"]), "invalid or repeated index entry")
        for field in ("manifest", "recipe", "attestation"):
            _sha(row[field])
        options[pair] = row
        order.append(pair)
    pack.require(order == sorted(order) and (lane, profile) in options, "missing or unordered release selection")
    p = options[lane, profile]
    pack.require(p["recipe"] == recipe_sha and p["attestation"] == attestation_sha
                 and p["manifest"] == a["output_manifest"], "index and exact producer artifacts disagree")
    seen = {}
    pack.require(type(state.packs) is tuple and len(state.packs) <= MAX_SLOTS,
                 "invalid persisted runtime-pack floors")
    for record in state.packs:
        pack.require(type(record) is tuple and len(record) == 4, "invalid persisted pack floor")
        l, opt, version, manifest = record
        pack.require(type(l) is str and type(opt) is str and l in LANES
                     and opt in ("O0", "O2", "O3") and (l, opt) not in seen
                     and _serial(version) and pack.valid_sha(manifest), "invalid persisted pack entry")
        seen[l, opt] = version, manifest
    prior = seen.get((lane, profile))
    pack.require(prior is None or prior[0] != p["version"] or prior[1] == p["manifest"],
                 "different runtime manifest at the already observed version")
    deadline = min(policy.expires, install.expires, i['expires'])
    rollback_sha = None
    not_before = None
    if p["version"] < max(policy.minimum_pack, prior[0] if prior else 0):
        pack.require(rollback is not None,
                     "pack is below its floor without a scoped rollback authorization")
        rb = _verify("rollback", rollback, policy.governance_key, stage)
        _fields(rb, "schema policy index install lane profile version manifest issued expires", "rollback")
        pack.require(type(rb["policy"]) is int and rb["policy"] == policy.serial and rb["index"] == index_sha
                     and rb["install"] == install_sha and rb["lane"] == lane and rb["profile"] == profile
                     and type(rb["version"]) is int and rb["version"] == p["version"]
                     and rb["manifest"] == p["manifest"] and _time(rb["issued"]) and _time(rb["expires"])
                     and rb["issued"] <= now <= rb["expires"]
                     and 0 < rb["expires"] - rb["issued"] <= ROLLBACK_MAX_SECONDS,
                     "invalid or expired exact rollback authorization")
        rollback_sha = pack.sha256(rollback.raw)
        not_before = rb["issued"]
        deadline = min(deadline, rb['expires'])
    else:
        pack.require(rollback is None, "unused rollback authorization")
        seen[lane, profile] = (p["version"], p["manifest"])
    binding = pack.canonical_json({
        "schema": "freak-runtime-distribution-lab-cache/1", "policy": policy.digest,
        "signature_policy": pack.STRICT_SIGNATURE_POLICY,
        "install": install_sha, "index": index_sha, "recipe": recipe_sha,
        "attestation": attestation_sha, "manifest": p["manifest"], "dependencies": a["dependencies"],
        "lane": lane, "profile": profile, "version": p["version"], "rollback": rollback_sha,
    })
    retained = Floor(policy.serial, policy.digest, install_serial, install_sha, i["serial"], index_sha,
                     tuple((l, opt, vv, m) for (l, opt), (vv, m) in sorted(seen.items())),
                     policy.revoked, (policy.minimum_install, policy.minimum_index, policy.minimum_pack),
                     policy.revocation_root)
    return ReleaseBinding(binding, p["manifest"], a["dependencies"], lane, profile, p["version"],
                          policy.digest, install.digest, deadline, state, retained, payload["compiler"],
                          not_before=not_before,
                          revocation_transition=policy.revocation_transition)
