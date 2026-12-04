"""LAB v2 exact revocation commitment and bounded detached evidence.

Bottom-up paths use key bit i at level i. A 32-byte big-endian bitmap omits
canonical empty siblings. Every set bit carries one 32-byte nonempty sibling,
encoded in ascending level order. Producer storage is a separate concern.
"""
from dataclasses import dataclass
from hashlib import sha256

import runtime_pack as pack

BITS = 256
WORD = 32
PROOF_LIMIT = WORD * (BITS + 1)
BATCH_LIMIT = 8
STATUS_LIMIT = 24
WIRE_MAGIC = b"FRV2"
WIRE_LIMIT = len(WIRE_MAGIC) + 2 + BATCH_LIMIT * (PROOF_LIMIT + 2) + STATUS_LIMIT * (PROOF_LIMIT + 3)
ZERO_DOMAIN = b"FREAK-LAB-REVOKE-V2\x00"


def _hash(tag, *parts):
    return sha256(ZERO_DOMAIN + tag + b"".join(parts)).digest()


def _node(left, right):
    return _hash(b"N", left, right)


def _empty():
    result = [_hash(b"E")]
    for _ in range(BITS):
        result.append(_node(result[-1], result[-1]))
    return tuple(result)


EMPTY = _empty()


def _key(value):
    pack.require(pack.valid_sha(value), "invalid revocation fingerprint")
    return bytes.fromhex(value)


def _path(key_id, present, proof):
    key = _key(key_id)
    pack.require(type(present) is bool and type(proof) is bytes and WORD <= len(proof) <= PROOF_LIMIT,
                 "missing or oversized revocation proof")
    bits = int.from_bytes(proof[:WORD], "big")
    pack.require(len(proof) == WORD * (1 + bits.bit_count()), "invalid revocation proof length")
    position = int.from_bytes(key, "big")
    n = _hash(b"R", key) if present else EMPTY[0]
    offset = WORD
    for level in range(BITS):
        sibling = EMPTY[level]
        if (bits >> level) & 1:
            sibling = proof[offset:offset + WORD]
            offset += WORD
            pack.require(sibling != EMPTY[level], "noncanonical explicit empty revocation sibling")
        n = _node(sibling, n) if (position >> level) & 1 else _node(n, sibling)
    return n.hex()


def verify_status(root, key_id, present, proof):
    pack.require(pack.valid_sha(root) and _path(key_id, present, proof) == root,
                 "revocation membership evidence does not match authenticated root")


def advance_root(root, keys, paths):
    pack.require(pack.valid_sha(root) and type(keys) is tuple and len(keys) <= BATCH_LIMIT
                 and all(pack.valid_sha(key) for key in keys) and keys == tuple(sorted(set(keys)))
                 and type(paths) is tuple and len(paths) == len(keys), "invalid revocation insertion evidence")
    for key, proof in zip(keys, paths, strict=True):
        verify_status(root, key, False, proof)
        root = _path(key, True, proof)
    return root


def old_root(floor, legacy_limit):
    root = floor.revocation_root
    if root is not None:
        pack.require(pack.valid_sha(root) and floor.revoked == (), "invalid summarized revocation floor")
        return root
    listed = floor.revoked
    pack.require(type(listed) is tuple and len(listed) <= legacy_limit and all(pack.valid_sha(k) for k in listed)
                 and listed == tuple(sorted(set(listed))), "invalid legacy revocation floor")
    return _legacy_root(listed)


def _legacy_root(listed):
    nodes = {int(k, 16): _hash(b"R", _key(k)) for k in listed}
    for level in range(BITS):
        parents = {i >> 1 for i in nodes}
        nodes = {j: _node(nodes.get(j << 1, EMPTY[level]), nodes.get(j << 1 | 1, EMPTY[level])) for j in parents}
    return nodes.get(0, EMPTY[BITS]).hex()


@dataclass(frozen=True, slots=True)
class Transition:
    previous_serial: int
    previous_sha: str
    parent: str
    destination: str
    keys: tuple
    paths: tuple


def require_forward(old, next_serial, next_sha, next_root, transition, legacy_limit):
    """The signed metadata caller also binds serial/sha/roots and status proofs."""
    pack.require(pack.valid_sha(next_root), "summarized revocation state cannot be removed")
    if next_serial == old.policy:
        pack.require(old.revocation_root is not None and old_root(old, legacy_limit) == next_root
                     and next_sha == old.policy_sha,
                     "summarized revocation state changed at existing policy generation")
        return
    pack.require(type(transition) is Transition and next_serial == old.policy + 1
                 and transition.previous_serial == old.policy and transition.previous_sha == old.policy_sha
                 and transition.parent == old_root(old, legacy_limit) and transition.destination == next_root,
                 "revocation evidence is not for the persisted policy predecessor")
    pack.require(advance_root(transition.parent, transition.keys, transition.paths) == next_root,
                 "revocation destination is not the claimed insert-only successor")


@dataclass(frozen=True, slots=True)
class Evidence:
    # Detached canonical path bytes. A courier need not be trusted; roots and
    # key identities come from signed policy and protected predecessor state.
    updates: tuple
    statuses: tuple  # one (bool revoked, bytes path) per currently active signed slot


def decode_evidence(raw):
    """Decode the lab wire format; callers must cap external reads at WIRE_LIMIT+1."""
    header = len(WIRE_MAGIC) + 2
    pack.require(type(raw) is bytes and header <= len(raw) <= WIRE_LIMIT and raw.startswith(WIRE_MAGIC),
                 "missing or oversized detached revocation evidence")
    updates, statuses = raw[header - 2:header]
    pack.require(updates <= BATCH_LIMIT and statuses <= STATUS_LIMIT, "invalid detached revocation counts")
    offset = header

    def take(length):
        nonlocal offset
        end = offset + length
        pack.require(end <= len(raw), "truncated detached revocation evidence")
        value = raw[offset:end]
        offset = end
        return value

    def proof():
        length = int.from_bytes(take(2), "big")
        pack.require(WORD <= length <= PROOF_LIMIT, "invalid detached revocation proof size")
        return take(length)

    delta = tuple(proof() for _ in range(updates))
    status_paths = []
    for _ in range(statuses):
        present = take(1)
        pack.require(present in (b"\0", b"\x01"), "invalid detached revocation status")
        status_paths.append((present == b"\x01", proof()))
    pack.require(offset == len(raw), "extra detached revocation evidence bytes")
    return Evidence(delta, tuple(status_paths))
