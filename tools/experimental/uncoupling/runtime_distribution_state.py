"""Test-only monotonic floor publication in an already trusted private directory.

No first-run provisioning, metadata recovery, installer integration or key use.
A trusted installer owns the directory, seeds the verified floor and binds
its location. Callers must never reinitialize it to recover from an error.
"""
from dataclasses import asdict
import fcntl
import os
from pathlib import Path
import secrets
import stat

import runtime_distribution as release
from runtime_distribution_store_identity import InstallStorePin
import runtime_pack as pack
import runtime_distribution_revocation as rev

FLOOR = "release-floor.json"
LOCK = ".release-floor.lock"
FLAGS = os.O_CLOEXEC | os.O_NOFOLLOW
SCHEMA = "freak-runtime-distribution-lab-floor/1"
SUMMARY_SCHEMA = "freak-runtime-distribution-lab-floor/2"


def encode(floor):
    values = asdict(floor)
    summarized = floor.revocation_root is not None
    if not summarized:
        values.pop("revocation_root")
    return pack.canonical_json({"schema": SUMMARY_SCHEMA if summarized else SCHEMA, **values})


def decode(raw):
    value = pack._parse_manifest(raw)
    pack.require(type(value) is dict and value.get("schema") in (SCHEMA, SUMMARY_SCHEMA),
                 "unsupported persisted floor format")
    summarized = value["schema"] == SUMMARY_SCHEMA
    fields = "schema policy policy_sha install install_sha index index_sha packs revoked policy_minimums"
    release._fields(value, fields + (" revocation_root" if summarized else ""), "persisted floor")
    value.pop("schema")
    pack.require(not summarized or pack.valid_sha(value["revocation_root"]),
                 "invalid persisted revocation root")
    for role in ("policy", "install", "index"):
        pack.require(release._serial(value[role]) and pack.valid_sha(value[role + "_sha"]),
                     "invalid persisted metadata floor")
    fields = ("packs", "revoked", "policy_minimums")
    pack.require(all(type(value[name]) is list for name in fields), "invalid persisted floor lists")
    value["packs"] = tuple(tuple(row) if type(row) is list else row for row in value["packs"])
    for f in fields[1:]:
        value[f] = tuple(value[f])
    floor = release.Floor(**value)
    records(floor)
    return floor


def records(floor):
    pack.require(type(floor.packs) is tuple and len(floor.packs) <= release.MAX_SLOTS
                 and type(floor.revoked) is tuple and len(floor.revoked) <= release.MAX_SLOTS
                 and all(pack.valid_sha(x) for x in floor.revoked)
                 and tuple(sorted(set(floor.revoked))) == floor.revoked
                 and (floor.revocation_root is None or (pack.valid_sha(floor.revocation_root) and not floor.revoked))
                 and type(floor.policy_minimums) is tuple and len(floor.policy_minimums) == 3
                 and all(release._serial(x) for x in floor.policy_minimums),
                 "invalid persisted release floor records")
    result = {}
    for row in floor.packs:
        pack.require(type(row) is tuple and len(row) == 4, "invalid persisted pack floor")
        lane, opt, version, manifest = row
        pack.require(type(lane) is str and type(opt) is str and lane in release.LANES
                     and opt in ("O0", "O2", "O3") and (lane, opt) not in result
                     and release._serial(version) and pack.valid_sha(manifest),
                     "invalid persisted pack slot")
        result[lane, opt] = version, manifest
    pack.require(tuple(result) == tuple(sorted(result)), "unordered persisted pack floors")
    return result


def _anchor(directory: Path, store_pin):
    pack.require(type(store_pin) is InstallStorePin, "authenticated release store identity is required")
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | FLAGS)
    try:
        info = os.fstat(fd)
        pack.require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()
                     and stat.S_IMODE(info.st_mode) == 0o700, "release floor directory is not private")
        pack.require(store_pin.matches(fd), "release store no longer matches authenticated identity")
        return fd
    except BaseException:
        os.close(fd)
        raise


def _valid_private_file(fd, name):
    s = os.fstat(fd)
    pack.require(stat.S_ISREG(s.st_mode) and s.st_uid == os.geteuid()
                 and stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1,
                 "release floor file not private: " + name)
    return s


def _load(anchored):
    fd = os.open(FLOOR, os.O_RDONLY | os.O_NONBLOCK | FLAGS, dir_fd=anchored)
    try:
        before = _valid_private_file(fd, FLOOR)
        pack.require(0 < before.st_size <= release.LIMIT, "invalid release floor size")
        with os.fdopen(os.dup(fd), "rb") as stream:
            raw = stream.read(before.st_size + 1)
        after = _valid_private_file(fd, FLOOR)
        pack.require(len(raw) == before.st_size == after.st_size
                     and (before.st_mtime_ns, before.st_ctime_ns) == (after.st_mtime_ns, after.st_ctime_ns),
                     "release floor was modified while reading")
        return decode(raw)
    finally:
        os.close(fd)


def load(directory, *, store_pin):
    fd = _anchor(directory, store_pin)
    try:
        # Atomic replacement means ordinary reader sees one complete version.
        return _load(fd)
    finally:
        os.close(fd)


def _require_forward(old, new, revocation_transition=None):
    for role in ("policy", "install", "index"):
        release._at_floor(getattr(new, role), getattr(new, role + "_sha"),
                          getattr(old, role), getattr(old, role + "_sha"), role)
    if new.revocation_root is not None:
        rev.require_forward(old, new.policy, new.policy_sha, new.revocation_root, revocation_transition,
                            release.MAX_SLOTS)
    else:
        pack.require(old.revocation_root is None and set(old.revoked) <= set(new.revoked),
                     "release floor cannot discard revocation history")
    pack.require(all(x <= y for x, y in zip(old.policy_minimums, new.policy_minimums, strict=True)),
                 "release floor cannot lower prior policy restrictions")
    a, b = records(old), records(new)
    pack.require(a.keys() <= b.keys(), "release floor cannot drop a previously seen pack lane")
    for key, (version, digest) in a.items():
        release._at_floor(*b[key], version, digest, "pack")


def commit(directory, expected, admitted, *, store_pin, validate_fresh=None):
    """Serialize a verified state transition before allowing cache/install use.

    The caller supplies the floor used to verify the authenticated metadata.
    A concurrent accepted update requires a full recheck, never an overwrite
    based on stale verification. Ambiguous publication is an error; re-read
    fresh state and verify again before using any affected artifact.
    """
    pack.require(type(expected) is release.Floor and type(admitted) in (release.NativeAdvance, release.PolicyAdvance),
                 "verified admission and expected floor required")
    if type(admitted) is release.NativeAdvance:
        native = admitted.metadata
        pack.require(native.expected == expected, "native admission was verified against a different floor")
        next_floor = native.floor
        revocation_transition = native.revocation_transition
    else:
        next_floor = admitted.floor
        revocation_transition = admitted.revocation_transition
    if type(admitted) is release.PolicyAdvance:
        pack.require((next_floor.install, next_floor.install_sha, next_floor.index,
                      next_floor.index_sha, next_floor.packs) ==
                     (expected.install, expected.install_sha, expected.index,
                      expected.index_sha, expected.packs), "policy-only update changed artifact floors")
    pack.require(decode(encode(next_floor)) == next_floor, "invalid proposed floor")
    _require_forward(expected, next_floor, revocation_transition)
    root = _anchor(directory, store_pin)
    lock = None
    tmp_name = None
    try:
        lock = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NONBLOCK | FLAGS, 0o600, dir_fd=root)
        _valid_private_file(lock, LOCK)
        fcntl.flock(lock, fcntl.LOCK_EX)
        pack.require(_load(root) == expected, "release floor changed; verify signed inputs again")
        if type(admitted) is release.NativeAdvance:
            admitted.recheck()
        if validate_fresh is not None:
            validate_fresh()
        if next_floor == expected:
            # Retry/reverify may follow a rename whose directory flush failed.
            os.fsync(root)
            return
        raw = encode(next_floor)
        tmp_name = ".release-floor-" + secrets.token_hex(16)
        tmp_fd = os.open(tmp_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | FLAGS, 0o600, dir_fd=root)
        with os.fdopen(tmp_fd, "wb") as stream:
            pack.require(stream.write(raw) == len(raw), "short release floor write")
            stream.flush()
            os.fsync(stream.fileno())
        if validate_fresh is not None:
            validate_fresh()
        os.replace(tmp_name, FLOOR, src_dir_fd=root, dst_dir_fd=root)
        tmp_name = None
        os.fsync(root)
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name, dir_fd=root)
            except FileNotFoundError:
                pass
        if lock is not None:
            os.close(lock)
        os.close(root)
