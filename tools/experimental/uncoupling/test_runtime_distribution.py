"""Defense-only release policy tests. Keys are independent ephemeral lab roles."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import lab_pack
import runtime_distribution as release
import runtime_distribution_state as state
import runtime_distribution_session as session
import runtime_pack as pack

NOW = 1_800_000_000
FIXTURE_OBSERVATIONS = object()


def digest(label):
    return pack.sha256(label.encode("ascii"))


class DistributionTests(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="freak-release-policy-")))
        actual = self.root.stat()
        self.store_pin = session.InstallStorePin(actual.st_dev, actual.st_ino, actual.st_uid)
        self.builder_identities = {"builder-a": "lab-builder-a", "builder-a-next": "lab-builder-a",
                                   "builder-b": "lab-builder-b"}
        self.keys = {role: stack.enter_context(lab_pack.ephemeral_lab_key())
                     for role in ("policy", *release.DELEGATED, "index-next", *self.builder_identities)}
        self.ids = {role: pack.sha256(key.public_key_der) for role, key in self.keys.items()}
        self.build_observations = {}
        self.native_manifest = pack.canonical_json({"fixture": "bounded metadata only"})
        self.closure = digest("verified-native-dependency-fixture")
        self.install_bytes = {role: digest(role) for role in
                              ("compiler", "embedded-llvm", "linker-closure", "pack-worker", "stdlib")}

    def sign(self, role, fields, key_role=None):
        raw = pack.canonical_json({"schema": release.SCHEMAS[role], **fields})
        key = self.keys[key_role or role]
        return release.Envelope(raw, key.sign(raw, signature_context=release.context(role)))

    def verified_core_fixture(self):
        """Generate two benign little-endian ELF objects and run native admission."""
        # State-only tests isolate their floor/atomicity mechanics from the
        # operator's pinned read-only-lab consumer. The actual dependency
        # gate is exercised by the protected native integration test.
        self.enterContext(patch.object(release.ReleaseBinding, "verify_native_inputs"))
        root = self.root / "core-fixture"
        root.mkdir()
        request = pack.phase1_request("O2", self.closure)
        records = []
        for n, (role, rel) in enumerate(pack.artifact_roles("O2")):
            artifact = root / rel
            artifact.parent.mkdir(parents=True, exist_ok=True)
            if n < len(pack.OBJECTS):
                subprocess.run(["/usr/bin/gcc", "-x", "c", "-c", "-O2",
                                "-fcf-protection=none", "-o", artifact, "-"],
                               input=f"int test_role_{n}(void) {{ return {n}; }}".encode(),
                               check=True, timeout=30)
            else:
                artifact.write_bytes(b"test fixture, no real release license payload")
            raw = artifact.read_bytes()
            records.append(pack.Artifact(role, rel, len(raw), pack.sha256(raw)))
        self.native_manifest = pack.manifest_bytes(request, 5, records, digest("fixture producer"))
        key = self.enterContext(lab_pack.ephemeral_lab_key())
        (root / "manifest.json").write_bytes(self.native_manifest)
        (root / "manifest.sig").write_bytes(key.sign(self.native_manifest))
        return self.enterContext(pack.verify_and_stage(root, request, key.trust(5),
                                                       staging_parent=self.root))

    def native_proof(self, metadata, staged):
        return release.admit_native(metadata, staged, self.native_manifest, self.closure)

    def documents(self, *, generation=1, index_serial=2, version=5, expires=NOW + 100,
                  rotations=(), index_signer="index", root_mismatch=False, lane="r15-fused",
                  builders=("builder-a", "builder-b"), snapshots=None, witness_changes=None,
                  recipe_fields=None, profile="O2"):
        slots = [{"role": role, "key_id": self.ids[key], "public_der": self.keys[key].public_key_der.hex(),
                  "first": 1 if key != "index-next" else 2, "last": 10}
                 for role, key in [(r, r) for r in release.DELEGATED] + [("index", "index-next")]]
        slots.extend({"role": "builder", "key_id": self.ids[key],
                      "public_der": self.keys[key].public_key_der.hex(), "first": 1, "last": 10,
                      "identity": identity} for key, identity in self.builder_identities.items())
        revoked = sorted(self.ids[x] for x in rotations)
        policy = self.sign("policy", {"serial": generation, "expires": expires, "minimum_install": 1,
                           "minimum_index": 1, "minimum_pack": 3,
                           "keys": sorted(slots, key=lambda x: (x["role"], x["key_id"])),
                           "revoked": revoked})
        installed = self.sign("install", {"policy": generation, "serial": generation,
                              "expires": expires, "product": "freak", "target": release.TARGET,
                              "payload": self.install_bytes})
        install_sha = pack.sha256(installed.raw)
        recipe_inputs = {"policy": generation, "target": release.TARGET, "lane": lane,
                         "profile": profile, "source": digest("source"), "producer": digest("builder"),
                         "abi": pack.FREAK_ABI, "compiler": self.install_bytes["compiler"],
                         "toolchain": digest("toolchain"), "flags": digest("flags")}
        recipe_inputs.update(recipe_fields or {})
        recipe = self.sign("recipe", recipe_inputs)
        recipe_sha = pack.sha256(recipe.raw)
        native = pack.sha256(self.native_manifest)
        observed, signed = [], []
        for n, key in enumerate(builders):
            identity, root = self.builder_identities[key], digest(f"build root {n}")
            if snapshots is None:
                snapshot, record = self.native_manifest, f"fixture build record {n}".encode("ascii")
            else:
                snapshot, record = snapshots[key]
            observed.append(release.BuilderObservation(identity, root, recipe_sha, install_sha,
                                                       snapshot, self.closure, record))
            fields = {"policy": generation, "identity": identity, "root": root, "recipe": recipe_sha,
                      "install": install_sha, "manifest": digest("different") if n and root_mismatch else native,
                      "dependencies": self.closure, "evidence": pack.sha256(record)}
            fields.update((witness_changes or {}).get(n, {}))
            builder = self.sign("builder", fields, key)
            signed.append({"key_id": self.ids[key], "witness": json.loads(builder.raw),
                           "signature": builder.signature.hex()})
        att = self.sign("attestation", {"policy": generation, "recipe": recipe_sha, "install": install_sha,
                        "output_manifest": native, "dependencies": self.closure,
                        "roots": sorted(signed, key=lambda x: x["witness"]["root"])})
        self.build_observations[pack.sha256(att.raw)] = tuple(observed)
        idx = self.sign("index", {"policy": generation, "serial": index_serial, "expires": expires,
                        "install": install_sha, "entries": [{"lane": lane, "profile": profile,
                        "version": version, "manifest": native, "recipe": recipe_sha,
                        "attestation": pack.sha256(att.raw)}]}, index_signer)
        return policy, installed, recipe, att, idx

    def anchor(self, docs, *, pack_floors=()):
        policy, installed, _, _, idx = docs
        return release.Floor(1, pack.sha256(policy.raw), 1, pack.sha256(installed.raw),
                             1, digest("verified installed index baseline"), pack_floors)

    def observations_for(self, docs):
        return self.build_observations[pack.sha256(docs[3].raw)]

    def verify(self, docs, floor, *, signer="index", now=NOW, rollback=None, lane="r15-fused",
               observations=FIXTURE_OBSERVATIONS, profile="O2"):
        policy, installed, recipe, att, idx = docs
        if observations is FIXTURE_OBSERVATIONS:
            observations = self.observations_for(docs)
        trust = release.verify_policy(policy, self.keys["policy"].public_key_der, self.ids["policy"],
                                      floor, now, self.root)
        obj = release.verify_install(trust, installed, self.ids["install"], floor, now, "freak",
                                    self.install_bytes, self.root)
        return release.verify_release(trust, floor, now, obj, (recipe, self.ids["recipe"]),
                                      (att, self.ids["attestation"]), (idx, self.ids[signer]),
                                      (lane, profile), self.root, rollback=rollback, observations=observations)

    def test_exact_native_binding_and_repeat(self):
        docs = self.documents()
        first = self.verify(docs, self.anchor(docs))
        repeated = self.verify(docs, first.floor)
        self.assertEqual(repeated.cache_fragment, first.cache_fragment)
        self.assertEqual(repeated.floor, first.floor)
        self.assertEqual(repeated.expected, first.floor)
        with self.assertRaisesRegex(pack.PackError, "live consumed dependency witness"):
            first.verify_native_inputs(self.native_manifest, None, self.closure)

    def test_independent_release_roles(self):
        docs = self.documents()
        with self.assertRaisesRegex(pack.PackError, "not authorized for index"):
            self.verify(docs, self.anchor(docs), signer="attestation")

    def test_rotation_persists_revocation_and_binds_cache(self):
        docs = self.documents()
        earlier = self.verify(docs, self.anchor(docs))
        next_docs = self.documents(generation=2, index_serial=3, rotations=("index",),
                                   index_signer="index-next")
        rotated = self.verify(next_docs, earlier.floor, signer="index-next")
        self.assertNotEqual(earlier.cache_fragment, rotated.cache_fragment)
        with self.assertRaisesRegex(pack.PackError, "not authorized for index"):
            self.verify(next_docs, earlier.floor)
        next2 = self.documents(generation=3, index_serial=4)
        with self.assertRaisesRegex(pack.PackError, "removed a persisted revocation"):
            self.verify(next2, rotated.floor)

    def test_expired_and_same_serial_policy_refusal(self):
        docs = self.documents()
        earlier = self.verify(docs, self.anchor(docs))
        with self.assertRaisesRegex(pack.PackError, "expired"):
            self.verify(docs, earlier.floor, now=NOW + 101)
        other = self.documents(expires=NOW + 120)
        with self.assertRaisesRegex(pack.PackError, "already seen serial"):
            self.verify(other, earlier.floor)

    def test_explicit_rollback_does_not_reduce_pack_floor(self):
        docs = self.documents()
        earlier = self.verify(docs, self.anchor(docs))
        older = self.documents(index_serial=3, version=4)
        with self.assertRaisesRegex(pack.PackError, "scoped rollback"):
            self.verify(older, earlier.floor)
        confirmation = self.sign("rollback", {
                                     "policy": 1, "install": pack.sha256(older[1].raw),
                                     "index": pack.sha256(older[4].raw), "lane": "r15-fused",
                                     "profile": "O2", "version": 4,
                                     "manifest": pack.sha256(self.native_manifest), "issued": NOW - 1, "expires": NOW + 60},
                                 key_role="policy")
        result = self.verify(older, earlier.floor, rollback=confirmation)
        self.assertEqual(earlier.floor.packs, result.floor.packs)
        self.assertNotEqual(earlier.cache_fragment, result.cache_fragment)

    def test_install_payload_check_is_required_at_boundary(self):
        docs = self.documents()
        floor = self.anchor(docs)
        trust = release.verify_policy(docs[0], self.keys["policy"].public_key_der, self.ids["policy"],
                                      floor, NOW, self.root)
        with self.assertRaisesRegex(pack.PackError, "authenticated inventory"):
            release.verify_install(trust, docs[1], self.ids["install"], floor, NOW, "freak",
                                   {**self.install_bytes, "compiler": digest("another-build")}, self.root)

    def test_atomic_floor_transitions_require_fresh_admission(self):
        staged = self.verified_core_fixture()
        docs = self.documents(lane="core-c")
        floor = self.anchor(docs)
        accepted = self.verify(docs, floor, lane="core-c")
        proof = self.native_proof(accepted, staged)
        path = self.root / state.FLOOR
        # Simulate the strictly separate authenticated installation bootstrap.
        path.write_bytes(state.encode(floor))
        path.chmod(0o600)
        self.assertEqual(state.load(self.root, store_pin=self.store_pin), floor)
        state.commit(self.root, floor, proof, store_pin=self.store_pin)
        self.assertEqual(state.load(self.root, store_pin=self.store_pin), accepted.floor)
        saved = path.read_bytes()
        with self.assertRaisesRegex(pack.PackError, "changed"):
            state.commit(self.root, floor, proof, store_pin=self.store_pin)
        state.commit(self.root, accepted.floor, self.native_proof(
            self.verify(docs, accepted.floor, lane="core-c"), staged), store_pin=self.store_pin)
        self.assertEqual(path.read_bytes(), saved)
        self.assertFalse(any(x.name.startswith(".release-floor-") for x in self.root.iterdir()))
        self.assertTrue((self.root / state.LOCK).is_file())

    def test_two_legitimate_concurrent_updates_only_one_commits(self):
        staged = self.verified_core_fixture()
        docs = self.documents(lane="core-c")
        floor = self.anchor(docs)
        admissions = (self.verify(docs, floor, lane="core-c"),
                      self.verify(self.documents(index_serial=3, lane="core-c"), floor, lane="core-c"))
        path = self.root / state.FLOOR
        path.write_bytes(state.encode(floor))
        path.chmod(0o600)
        def attempt(admitted):
            try:
                state.commit(self.root, floor, self.native_proof(admitted, staged), store_pin=self.store_pin)
                return admitted.floor
            except pack.PackError as err:
                self.assertIn("release floor changed", str(err))
                return None
        with ThreadPoolExecutor(2) as threads:
            results = tuple(f for f in threads.map(attempt, admissions) if f is not None)
        self.assertEqual(len(results), 1)
        self.assertEqual(state.load(self.root, store_pin=self.store_pin), results[0])

    def test_unavailable_atomic_publication_preserves_previous_floor(self):
        staged = self.verified_core_fixture()
        docs = self.documents(lane="core-c")
        floor = self.anchor(docs)
        admitted = self.verify(docs, floor, lane="core-c")
        proof = self.native_proof(admitted, staged)
        path = self.root / state.FLOOR
        path.write_bytes(state.encode(floor))
        path.chmod(0o600)
        with patch.object(state.os, "replace", side_effect=OSError("test-controlled replace unavailable")):
            with self.assertRaisesRegex(OSError, "replace unavailable"):
                state.commit(self.root, floor, proof, store_pin=self.store_pin)
        self.assertEqual(state.load(self.root, store_pin=self.store_pin), floor)
        self.assertFalse(any(x.name.startswith(".release-floor-") for x in self.root.iterdir()))
        self.assertTrue((self.root / state.LOCK).is_file())

    def test_missing_floor_requires_separate_provisioning(self):
        staged = self.verified_core_fixture()
        docs = self.documents(lane="core-c")
        floor = self.anchor(docs)
        accepted = self.verify(docs, floor, lane="core-c")
        proof = self.native_proof(accepted, staged)
        with self.assertRaises(FileNotFoundError):
            state.load(self.root, store_pin=self.store_pin)
        with self.assertRaises(FileNotFoundError):
            state.commit(self.root, floor, proof, store_pin=self.store_pin)
        self.assertFalse((self.root / state.FLOOR).exists())

    def test_preverified_policy_cannot_be_reused_after_floor_advanced(self):
        docs = self.documents()
        floor = self.anchor(docs)
        pol, ins, recipe, att, idx = docs
        trust = release.verify_policy(pol, self.keys["policy"].public_key_der, self.ids["policy"],
                                      floor, NOW, self.root)
        obj = release.verify_install(trust, ins, self.ids["install"], floor, NOW, "freak",
                                    self.install_bytes, self.root)
        next_floor = replace(floor, policy=2, policy_sha=digest("new independently authorized policy"))
        with self.assertRaisesRegex(pack.PackError, "policy is below its persisted floor"):
            release.verify_release(trust, next_floor, NOW, obj, (recipe, self.ids["recipe"]),
                                   (att, self.ids["attestation"]), (idx, self.ids["index"]),
                                   ("r15-fused", "O2"), self.root)

    def test_revoke_entire_channel_without_a_replacement_release(self):
        docs = self.documents()
        floor = self.anchor(docs)
        accepted = self.verify(docs, floor)
        path = self.root / state.FLOOR
        path.write_bytes(state.encode(accepted.floor))
        path.chmod(0o600)
        # Both index authorities are retired. No index is admissible, but a
        # fresh governance statement can still advance the protected floor.
        closed = self.documents(generation=2, index_serial=3, rotations=("index", "index-next"))
        policy = release.verify_policy(closed[0], self.keys["policy"].public_key_der,
                                       self.ids["policy"], accepted.floor, NOW, self.root)
        advance = release.advance_policy(policy, accepted.floor, NOW)
        state.commit(self.root, accepted.floor, advance, store_pin=self.store_pin)
        retained = state.load(self.root, store_pin=self.store_pin)
        self.assertEqual(retained.policy, 2)
        self.assertEqual(retained.packs, accepted.floor.packs)
        self.assertEqual(retained.revoked, tuple(sorted((self.ids["index"], self.ids["index-next"]))))
        with self.assertRaisesRegex(pack.PackError, "not authorized for index"):
            self.verify(closed, retained)
        with self.assertRaisesRegex(pack.PackError, "policy is below its persisted floor"):
            self.verify(docs, retained)

    def test_metadata_alone_is_not_a_persistable_native_admission(self):
        docs = self.documents()
        floor = self.anchor(docs)
        accepted = self.verify(docs, floor)
        with self.assertRaisesRegex(pack.PackError, "verified admission"):
            state.commit(self.root, floor, accepted, store_pin=self.store_pin)

    def test_verified_noop_flushes_directory_after_reevaluation(self):
        staged = self.verified_core_fixture()
        docs = self.documents(lane="core-c")
        floor = self.anchor(docs)
        meta = self.verify(docs, floor, lane="core-c")
        update = self.native_proof(meta, staged)
        path = self.root / state.FLOOR
        path.write_bytes(state.encode(floor))
        path.chmod(0o600)
        # Test the normal error boundary after an acknowledged rename but
        # before the directory durability step; no adversarial mutation.
        real_sync = state.os.fsync
        def fail_directory(fd):
            if state.stat.S_ISDIR(state.os.fstat(fd).st_mode):
                raise OSError("test-controlled directory flush failure")
            real_sync(fd)
        with patch.object(state.os, "fsync", side_effect=fail_directory):
            with self.assertRaisesRegex(OSError, "directory flush failure"):
                state.commit(self.root, floor, update, store_pin=self.store_pin)
        latest = state.load(self.root, store_pin=self.store_pin)
        proof = self.native_proof(self.verify(docs, latest, lane="core-c"), staged)
        with patch.object(state.os, "fsync", wraps=real_sync) as flush:
            state.commit(self.root, latest, proof, store_pin=self.store_pin)
        self.assertEqual(flush.call_count, 1)
        self.assertEqual(state.load(self.root, store_pin=self.store_pin), meta.floor)

    def session_fixture(self):
        staged = self.verified_core_fixture()
        docs = self.documents(lane="core-c")
        floor = self.anchor(docs)
        policy = release.verify_policy(docs[0], self.keys["policy"].public_key_der,
                                       self.ids["policy"], floor, NOW, self.root)
        install = release.verify_install(policy, docs[1], self.ids["install"], floor, NOW,
                                         "freak", self.install_bytes, self.root)
        metadata = self.verify(docs, floor, lane="core-c")
        advance = self.native_proof(metadata, staged)
        path = self.root / state.FLOOR
        path.write_bytes(state.encode(floor))
        path.chmod(0o600)
        actual = self.root.stat()
        store = session.InstallStorePin(actual.st_dev, actual.st_ino, actual.st_uid)
        epoch = session.ClockEpoch("fixture boot", "fixture continuity")
        self.elapsed = 0
        self.time_floor = NOW
        self.issued_floor = 0

        def retain(_scope, seconds, issued):
            self.time_floor = max(self.time_floor, seconds)
            self.issued_floor = max(self.issued_floor, issued)
            return session.ProtectedTimeMark(self.time_floor, self.issued_floor)

        clock = session.TrustedTimeSession.acquire(
            "fixture install", lambda: session.ClockReading(epoch, self.elapsed),
            lambda challenge: session.VerifiedTimeEvidence(challenge, NOW, NOW),
            retain, window_seconds=250, rate_error_ppm=0)
        return floor, advance, policy, install, clock, store

    def test_authenticated_install_session_commits_exact_store_and_time(self):
        fixture = self.session_fixture()
        session.publish_native(self.root, *fixture)
        self.assertEqual(state.load(self.root, store_pin=self.store_pin), fixture[1].metadata.floor)

    def test_expiry_during_release_transaction_preserves_floor(self):
        fixture = self.session_fixture()
        regular_recheck = release.NativeAdvance.recheck
        def recheck_after_elapsed(advance):
            regular_recheck(advance)
            self.elapsed = 101_000_000_000
        with patch.object(release.NativeAdvance, "recheck", recheck_after_elapsed):
            with self.assertRaisesRegex(pack.PackError, "expired before publication"):
                session.publish_native(self.root, *fixture)
        self.assertEqual(state.load(self.root, store_pin=self.store_pin), fixture[0])

    def test_install_state_must_match_authenticated_directory_pin(self):
        fixture = self.session_fixture()
        invalid = replace(fixture[-1], inode=fixture[-1].inode + 1)
        with self.assertRaisesRegex(pack.PackError, "authenticated identity"):
            session.publish_native(self.root, *fixture[:-1], invalid)
        self.assertEqual(state.load(self.root, store_pin=self.store_pin), fixture[0])

    def test_independent_observed_build_artifacts_positive(self):
        # Independent local invocations exercise the acquisition boundary.
        # Neither the manifest nor the receipt is read from the attestation.
        # This is not institutional separation: one lab owns both processes.
        script = r"""
import hashlib, json, pathlib, sys
source = pathlib.Path("source").read_bytes()
artifact = source.upper()
pathlib.Path("artifact").write_bytes(artifact)
pathlib.Path("manifest.json").write_text(json.dumps(
    {"artifact_sha256": hashlib.sha256(artifact).hexdigest()},
    sort_keys=True, separators=(",", ":")) + "\n", encoding="ascii")
print("build-complete", sys.argv[1], hashlib.sha256(source).hexdigest())
"""
        source_bytes = b"benign independent fixture artifact\n"
        command = [sys.executable, "-I", "-B", "-c"]
        snapshots = {}
        for key in ("builder-a", "builder-b"):
            root = self.root / key
            root.mkdir()
            (root / "source").write_bytes(source_bytes)
            built = subprocess.run([*command, script, key], cwd=root, check=True,
                                   stdout=subprocess.PIPE, timeout=30)
            snapshot = (root / "manifest.json").read_bytes()
            self.assertEqual(json.loads(snapshot)["artifact_sha256"],
                             pack.sha256((root / "artifact").read_bytes()))
            snapshots[key] = (snapshot, built.stdout)
        self.native_manifest = snapshots["builder-a"][0]
        self.assertEqual(self.native_manifest, snapshots["builder-b"][0])
        self.assertNotEqual(snapshots["builder-a"][1], snapshots["builder-b"][1])
        recipe_fields = {"source": pack.sha256(source_bytes), "producer": digest(script),
                         "toolchain": pack.sha256(Path(sys.executable).read_bytes()),
                         "flags": pack.sha256(pack.canonical_json(command[1:]))}
        docs = self.documents(snapshots=snapshots, lane="core-c", recipe_fields=recipe_fields)
        accepted = self.verify(docs, self.anchor(docs), lane="core-c")
        self.assertEqual(accepted.dependencies_sha, self.closure)
        # Attestation and observed build evidence are not native consumption.
        with self.assertRaisesRegex(pack.PackError, "live consumed dependency witness"):
            accepted.verify_native_inputs(self.native_manifest, None, self.closure)

    def test_two_keys_of_one_builder_do_not_count_as_two_identities(self):
        docs = self.documents(builders=("builder-a", "builder-a-next"))
        acquired = sorted(self.observations_for(docs), key=lambda x: x.root)
        # Supply two observation identities, so it is the authorized signed
        # witness assignment itself, not only the caller input, that rejects.
        acquired[1] = replace(acquired[1], identity="lab-builder-b")
        with self.assertRaisesRegex(pack.PackError, "distinct authorized identities"):
            self.verify(docs, self.anchor(docs), observations=tuple(acquired))
        rotated = self.documents(builders=("builder-a-next", "builder-b"))
        self.verify(rotated, self.anchor(rotated))

    def test_observed_roots_must_be_distinct(self):
        first, second = sorted((digest("build root 0"), digest("build root 1")))
        n = 0 if digest("build root 0") == second else 1
        docs = self.documents(witness_changes={n: {"root": first}})
        observations = tuple(replace(x, root=first) for x in self.observations_for(docs))
        with self.assertRaisesRegex(pack.PackError, "roots must be distinct"):
            self.verify(docs, self.anchor(docs), observations=observations)

    def test_missing_or_unmatched_observations_fail_closed(self):
        docs = self.documents()
        floor = self.anchor(docs)
        first, second = self.observations_for(docs)
        with self.assertRaisesRegex(pack.PackError, "separately acquired"):
            self.verify(docs, floor, observations=None)
        with self.assertRaisesRegex(pack.PackError, "distinct build records"):
            self.verify(docs, floor, observations=(first, replace(second, run_record=first.run_record)))
        with self.assertRaisesRegex(pack.PackError, "manifest snapshots disagree"):
            self.verify(docs, floor, observations=(first, replace(second, manifest_snapshot=b"{}\n")))
        for update in ({"recipe": digest("another exact recipe")},
                       {"install": digest("another exact installation")},
                       {"run_record": b"record from a different authorized job"}):
            with self.subTest(update=update), self.assertRaisesRegex(pack.PackError, "independently observed"):
                self.verify(docs, floor, observations=(first, replace(second, **update)))

    def test_builder_signature_covers_the_exact_recipe_and_install(self):
        for field in ("recipe", "install"):
            with self.subTest(field=field):
                docs = self.documents(witness_changes={1: {field: digest("different authorized input")}})
                with self.assertRaisesRegex(pack.PackError, "exact authorized recipe and installation"):
                    self.verify(docs, self.anchor(docs))

    def test_revoked_builder_cannot_supply_required_witness(self):
        docs = self.documents(rotations=("builder-a",))
        with self.assertRaisesRegex(pack.PackError, "not an authorized builder"):
            self.verify(docs, self.anchor(docs))

    def test_require_two_matching_root_witnesses(self):
        docs = self.documents(root_mismatch=True)
        with self.assertRaisesRegex(pack.PackError, "independent root outputs disagree"):
            self.verify(docs, self.anchor(docs))


if __name__ == "__main__":
    unittest.main()
