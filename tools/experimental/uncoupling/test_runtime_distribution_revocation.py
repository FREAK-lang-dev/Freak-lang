"""Deterministic invariants for the v2 lab contract; ephemeral signing roles only."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import lab_pack
import runtime_distribution as release
import runtime_distribution_revocation as rev
import runtime_distribution_state as state
import runtime_pack as pack
import test_runtime_distribution as original

NOW = original.NOW


def digest(label):
    return sha256(label.encode()).hexdigest()


def ref_hash(tag, *parts):
    return sha256(b"FREAK-LAB-REVOKE-V2\x00" + tag + b"".join(parts)).digest()


class Producer:
    """Independent, deliberately simple full-state producer, not consumer dependency."""
    def __init__(self, history=()):
        self.history = set(history)
        self.empty = [ref_hash(b"E")]
        for _ in range(256):
            previous = self.empty[-1]
            self.empty.append(ref_hash(b"N", previous, previous))

    def tree(self):
        levels = [{int(k, 16): ref_hash(b"R", bytes.fromhex(k)) for k in self.history}]
        for level in range(256):
            before = levels[-1]
            levels.append({
                index: ref_hash(b"N", before.get(index * 2, self.empty[level]),
                                before.get(index * 2 + 1, self.empty[level]))
                for index in {n // 2 for n in before}
            })
        return levels

    def root(self):
        return self.tree()[-1].get(0, self.empty[-1]).hex()

    def proof(self, key):
        levels = self.tree()
        index = int(key, 16)
        bits = 0
        siblings = []
        for level in range(256):
            by_index = levels[level]
            if index ^ 1 in by_index:
                bits |= 1 << level
                siblings.append(by_index[index ^ 1])
            index //= 2
        return bits.to_bytes(32, "big") + b"".join(siblings)


class Revocations(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="freak-rv2-")))
        st = self.dir.stat()
        self.store_pin = state.InstallStorePin(st.st_dev, st.st_ino, st.st_uid)
        self.keys = {role: self.enterContext(lab_pack.ephemeral_lab_key())
                     for role in (*release.DELEGATED, "policy", "next-index")}
        self.ids = {r: sha256(k.public_key_der).hexdigest() for r, k in self.keys.items()}
        self.floor = release.Floor(1, digest("old policy"), 1, digest("old install"), 1, digest("old index"))
        self.slots = sorted((dict(role="index" if r == "next-index" else r, key_id=k,
                                  public_der=self.keys[r].public_key_der.hex(), first=1, last=200)
                             for r, k in self.ids.items() if r != "policy"), key=lambda s: (s["role"], s["key_id"]))

    def sign(self, doc):
        key = self.keys["policy"]
        raw = pack.canonical_json(doc)
        return release.Envelope(raw, key.sign(raw, signature_context=release.context("policy")))

    def policy(self, prior, builder, new_keys=(), *, key_slots=None):
        parent = builder.root()
        updates = []
        for key in sorted(new_keys):
            updates.append(builder.proof(key))
            builder.history.add(key)
        root = builder.root()
        slots = self.slots if key_slots is None else key_slots
        next_serial = prior.policy + 1
        statuses = tuple((row["key_id"] in builder.history, builder.proof(row["key_id"]))
                         for row in slots if row["first"] <= next_serial <= row["last"])
        return ({"schema": release.REVOCATION_POLICY_SCHEMA, "serial": next_serial, "expires": NOW + 100,
                 "minimum_install": 1, "minimum_index": 1, "minimum_pack": 1, "keys": slots,
                 "revocations": {"previous_serial": prior.policy, "previous_sha": prior.policy_sha,
                                 "parent": parent, "root": root, "add": sorted(new_keys)}},
                rev.Evidence(tuple(updates), statuses))

    def verify(self, doc, evidence, *, floor=None):
        return release.verify_policy(self.sign(doc), self.keys["policy"].public_key_der, self.ids["policy"],
                                     self.floor if floor is None else floor, NOW, self.dir, evidence=evidence)

    def seed(self, floor):
        p = self.dir / state.FLOOR
        p.write_bytes(state.encode(floor))
        p.chmod(0o600)

    def test_exact_v1_migration_and_80_revocations_without_client_growth(self):
        listed = (self.ids["index"], *(digest(f"retired-{i}") for i in range(23)))
        floor = replace(self.floor, revoked=tuple(sorted(listed)))
        self.seed(floor)
        producer = Producer(listed)
        sizes = []
        for generation in range(7):
            additions = [digest(f"new-retired-{generation}-{i}") for i in range(8)]
            doc, witness = self.policy(floor, producer, additions)
            if generation == 0:
                first_doc, first_witness = doc, witness
            admitted = self.verify(doc, witness, floor=floor)
            self.assertEqual(admitted.delegated["index"],
                             ((self.ids["next-index"], self.keys["next-index"].public_key_der),))
            pending = release.advance_policy(admitted, floor, NOW)
            state.commit(self.dir, floor, pending, store_pin=self.store_pin)
            floor = state.load(self.dir, store_pin=self.store_pin)
            self.assertEqual(floor.revoked, ())
            self.assertEqual(floor.revocation_root, producer.root())
            sizes.append(len(state.encode(floor)))
        self.assertEqual(len(producer.history), 80)
        self.assertLessEqual(max(sizes) - min(sizes), 1)
        self.assertLess(max(sizes), 600)
        self.assertIn(self.ids["index"], producer.history)
        self.assertEqual(self.verify(doc, replace(witness, updates=()), floor=floor).revocation_root,
                         floor.revocation_root)
        with self.assertRaisesRegex(pack.PackError, "below its persisted floor"):
            self.verify(first_doc, first_witness, floor=floor)
        changed = dict(doc, expires=NOW + 101)
        with self.assertRaisesRegex(pack.PackError, "differs at an already seen serial"):
            self.verify(changed, replace(witness, updates=()), floor=floor)
        legacy = dict(doc, schema=release.SCHEMAS["policy"], serial=floor.policy + 1,
                      revoked=[self.ids["index"]])
        del legacy["revocations"]
        with self.assertRaisesRegex(pack.PackError, "legacy revocations cannot replace summarized history"):
            self.verify(legacy, None, floor=floor)

    def test_missing_status_and_insertion_evidence_fail_closed(self):
        producer = Producer()
        doc, witness = self.policy(self.floor, producer, (self.ids["index"],))
        for replacement, msg in (
            (None, "bounded revocation evidence required"),
            (replace(witness, statuses=witness.statuses[:-1]), "status proof missing"),
            (replace(witness, statuses=witness.statuses + (None,)), "unexpected extra"),
            (replace(witness, updates=()), "invalid revocation insertion evidence"),
            (replace(witness, updates=(bytes(rev.PROOF_LIMIT + 1),)), "missing or oversized"),
            (replace(witness, statuses=tuple((False, path) for _, path in witness.statuses)),
             "membership evidence does not match"),
        ):
            with self.subTest(msg=msg), self.assertRaisesRegex(pack.PackError, msg):
                self.verify(doc, replacement)

    def test_persisted_predecessor_and_forward_only_runtime_guard(self):
        producer = Producer()
        doc, witness = self.policy(self.floor, producer, (self.ids["index"],))
        wrong_parent = dict(doc, revocations=dict(doc["revocations"], previous_sha=digest("other signed lineage")))
        with self.assertRaisesRegex(pack.PackError, "persisted policy predecessor"):
            self.verify(wrong_parent, witness)
        wrong_root = dict(doc, revocations=dict(doc["revocations"], root=digest("wrong claimed destination")))
        with self.assertRaisesRegex(pack.PackError, "claimed insert-only successor"):
            self.verify(wrong_root, witness)
        slot = self.verify(doc, witness)
        pending = release.advance_policy(slot, self.floor, NOW)
        self.seed(self.floor)
        with self.assertRaisesRegex(pack.PackError, "persisted policy predecessor"):
            state.commit(self.dir, self.floor, replace(pending, revocation_transition=None), store_pin=self.store_pin)
        self.assertEqual(state.load(self.dir, store_pin=self.store_pin), self.floor)
        state.commit(self.dir, self.floor, pending, store_pin=self.store_pin)
        floor = state.load(self.dir, store_pin=self.store_pin)
        self.assertEqual(floor.revocation_root, producer.root())
        second, reused = self.policy(floor, producer, (self.ids["index"],))
        with self.assertRaisesRegex(pack.PackError, "membership evidence does not match"):
            self.verify(second, reused, floor=floor)
        with self.assertRaisesRegex(pack.PackError, "differs at an already seen serial"):
            state.commit(self.dir, floor, replace(pending, floor=replace(floor, policy_sha=digest("alternate"))), store_pin=self.store_pin)

    def test_work_is_bounded_by_batch_and_fingerprint_width(self):
        producer = Producer()
        # Distinct sparse paths are bounded by 256 levels regardless of set age.
        keys = tuple(sorted(digest(f"batch-{i}") for i in range(rev.BATCH_LIMIT)))
        before = producer.root()
        paths = []
        for key in keys:
            paths.append(producer.proof(key))
            producer.history.add(key)
        with patch.object(rev, "_node", wraps=rev._node) as hash_nodes:
            self.assertEqual(rev.advance_root(before, keys, tuple(paths)), producer.root())
            self.assertEqual(hash_nodes.call_count, rev.BATCH_LIMIT * 2 * rev.BITS)
        with self.assertRaisesRegex(pack.PackError, "invalid revocation insertion evidence"):
            rev.advance_root(before, tuple(sorted((*keys, digest("extra")))), tuple(paths))
        self.assertEqual(rev.PROOF_LIMIT, 8224)

    def test_detached_wire_is_bounded_and_exactly_framed(self):
        producer = Producer()
        doc, e = self.policy(self.floor, producer, (self.ids["index"],))
        head = b"FRV2" + bytes((len(e.updates), len(e.statuses)))

        def frame(p):
            return len(p).to_bytes(2, "big") + p

        wire = (head + b"".join(frame(p) for p in e.updates)
                + b"".join(bytes((int(present),)) + frame(p) for present, p in e.statuses))
        self.assertEqual(rev.decode_evidence(wire), e)
        self.assertEqual(self.verify(doc, wire).revocation_root, producer.root())
        for control in (wire[:-1], wire + b"\0", b"FRV2\xff\x00", bytes(rev.WIRE_LIMIT + 1)):
            with self.assertRaises(pack.PackError):
                self.verify(doc, control)

    def test_native_admission_carries_the_authenticated_root_to_publication(self):
        fixtures = original.DistributionTests("test_exact_native_binding_and_repeat")
        fixtures.setUp()
        self.addCleanup(fixtures.doCleanups)
        staged = fixtures.verified_core_fixture()
        old = fixtures.anchor(fixtures.documents(lane="core-c"))
        seeded = fixtures.root / state.FLOOR
        seeded.write_bytes(state.encode(old))
        seeded.chmod(0o600)
        producer_docs = fixtures.documents(generation=2, lane="core-c")
        producer_policy, installed, recipe, attest, index = producer_docs
        slots = pack._parse_manifest(producer_policy.raw)["keys"]
        doc, witness = self.policy(old, Producer(), (digest("retired unaffected role"),), key_slots=slots)
        env = fixtures.sign("policy", doc)
        policy = release.verify_policy(env, fixtures.keys["policy"].public_key_der, fixtures.ids["policy"],
                                       old, NOW, fixtures.root, evidence=witness)
        installation = release.verify_install(policy, installed, fixtures.ids["install"], old, NOW,
                                              "freak", fixtures.install_bytes, fixtures.root)
        metadata = release.verify_release(policy, old, NOW, installation,
                                          (recipe, fixtures.ids["recipe"]), (attest, fixtures.ids["attestation"]),
                                          (index, fixtures.ids["index"]), ("core-c", "O2"), fixtures.root,
                                          observations=fixtures.observations_for(producer_docs))
        bound = fixtures.native_proof(metadata, staged)
        state.commit(fixtures.root, old, bound, store_pin=fixtures.store_pin)
        loaded = state.load(fixtures.root, store_pin=fixtures.store_pin)
        self.assertEqual(loaded, metadata.floor)
        self.assertEqual(loaded.revocation_root, doc["revocations"]["root"])
        self.assertEqual(loaded.packs[0][:3], ("core-c", "O2", 5))


if __name__ == "__main__":
    unittest.main()
