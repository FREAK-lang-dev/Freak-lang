#!/usr/bin/python3
"""Local proofs with benign isolated data; no install, release keys, or network."""

from dataclasses import replace
from pathlib import Path
import copy
import json
import stat
import subprocess
import strict_trust_test_support as strict_support
import tempfile
import unittest

import lab_pack as lab
import runtime_pack as pack


HERE = Path(__file__).absolute().parent


class PackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="uncoupling-pack-test-", dir="/tmp")))
        self.key = self.enterContext(lab.ephemeral_lab_key())
        self.trust = self.key.trust()
        self.request = pack.phase1_request("O0", "1" * 64)
        self.root = self.tmp / "synthetic-pack"
        self.root.mkdir(mode=0o700)
        self._fixture(self.root, self.request, self.key)

    def _fixture(self, root, request, signer, version=1):
        records = []
        for index, (role, relative) in enumerate(pack.artifact_roles(request.profile)):
            path = root / relative
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if index < len(pack.OBJECTS):
                # Real benign ET_REL, independent of FREAK or release inputs.
                text = f".text\n.globl harmless_{index}\nharmless_{index}:\n nop\n ret\n"
                subprocess.run(["/usr/bin/as", "--64", "-o", path], input=text.encode(),
                               capture_output=True, env={"PATH": "", "LC_ALL": "C"}, check=True, timeout=5)
            else:
                path.write_bytes(b"Synthetic license-size test data.\n")
            raw = path.read_bytes()
            records.append(pack.Artifact(role, relative, len(raw), pack.sha256(raw)))
        manifest = pack.manifest_bytes(request, version, records, "2" * 64)
        self._publish_synthetic(root, manifest, signer.sign(manifest))

    @staticmethod
    def _publish_synthetic(root, raw, signature):
        (root / "manifest.json").write_bytes(raw)
        (root / "manifest.sig").write_bytes(signature)

    def _replace_manifest(self, raw):
        self._publish_synthetic(self.root, raw, self.key.sign(raw))

    def assert_rejected(self, reason, *, root=None, request=None, trust=None):
        with self.assertRaisesRegex(pack.PackError, reason):
            with pack.verify_and_stage(root or self.root, request or self.request, trust or self.trust,
                                       staging_parent=self.tmp):
                self.fail("unsupported pack was yielded")
        self.assertFalse(any(self.tmp.glob("freak-runtime-pack-*")))

    def test_synthetic_positive_staged_bytes_and_clean_lifecycle(self):
        identity = None
        with pack.verify_and_stage(self.root, self.request, self.trust, staging_parent=self.tmp) as staged:
            staged.recheck()
            self.assertEqual(tuple(p.name for p in staged.runtime_paths), pack.OBJECTS)
            for path, (_, relative) in zip(staged.runtime_paths, pack.artifact_roles("O0")):
                original = self.root / relative
                self.assertNotEqual(path.stat().st_ino, original.stat().st_ino)
                self.assertEqual(path.read_bytes(), original.read_bytes())
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o400)
            identity = staged.cache_identity()
            self.assertEqual(stat.S_IMODE(staged.runtime_paths[0].parents[2].stat().st_mode), 0o700)
        self.assertTrue(all(not p.exists() for p in staged.runtime_paths))
        self.assertEqual(identity["lane"], pack.CACHE_LANE)

    def test_wrong_trusted_pin_rejected_before_io(self):
        self.assert_rejected("key pin mismatch", root=self.tmp / "absent",
                             trust=replace(self.trust, public_key_sha256="0" * 64))

    def test_different_valid_key_does_not_verify(self):
        with lab.ephemeral_lab_key() as other:
            self.assert_rejected("signature verification failed", trust=other.trust())

    def test_missing_and_invalid_signatures(self):
        sig = self.root / "manifest.sig"
        good = sig.read_bytes()
        sig.unlink()
        self.assert_rejected("pack file unavailable: manifest.sig")
        sig.write_bytes(good[:-1])
        self.assert_rejected("signature length")
        sig.write_bytes(bytes((good[0] ^ 1,)) + good[1:])
        self.assert_rejected("signature verification failed")
        sig.write_bytes(good + b"\x00")
        self.assert_rejected("size policy: manifest.sig")

    def test_signed_noncanonical_duplicate_malformed_and_oversized_manifest(self):
        raw = (self.root / "manifest.json").read_bytes()
        variants = [
            (raw.rstrip(b"\n"), "not canonical"),
            (b'{"schema":"duplicate",' + raw[1:], "duplicate key"),
            (b"{", "malformed"),
            (b'{"size":1.0}\n', "floating-point"),
            (b'{"size":' + b"9" * 30 + b"}\n", "integer exceeds"),
        ]
        for malformed, reason in variants:
            with self.subTest(sample=malformed[:32]):
                self._replace_manifest(malformed)
                self.assert_rejected(reason)
        (self.root / "manifest.json").write_bytes(b" " * (pack.MANIFEST_LIMIT + 1))
        self.assert_rejected("size policy: manifest.json")

    def test_signed_bad_tuple_rejected(self):
        original = json.loads((self.root / "manifest.json").read_bytes())
        for field in original["qualification"]:
            with self.subTest(field=field):
                doc = copy.deepcopy(original)
                doc["qualification"][field] += "-not-qualified"
                self._replace_manifest(pack.canonical_json(doc))
                self.assert_rejected(f"qualification mismatch: {field}")

    def test_signed_unknown_fields_and_artifacts_rejected(self):
        original = json.loads((self.root / "manifest.json").read_bytes())
        doc = copy.deepcopy(original)
        doc["unknown"] = "no"
        self._replace_manifest(pack.canonical_json(doc))
        self.assert_rejected("manifest schema")
        doc = copy.deepcopy(original)
        doc["artifacts"].reverse()
        self._replace_manifest(pack.canonical_json(doc))
        self.assert_rejected("artifact identity or order")
        doc = copy.deepcopy(original)
        doc["artifacts"][0]["size"] = True
        self._replace_manifest(pack.canonical_json(doc))
        self.assert_rejected("artifact size or digest")
        doc = copy.deepcopy(original)
        doc["codegen_contract"]["lto"] = "on"
        self._replace_manifest(pack.canonical_json(doc))
        self.assert_rejected("codegen contract mismatch")

    def test_signed_version_policy_rejects_unsolicited_upgrade_or_rollback(self):
        self.assert_rejected("version does not match", trust=self.key.trust(2))
        doc = json.loads((self.root / "manifest.json").read_bytes())
        for version in (0, 2, True, 2**31):
            with self.subTest(version=version):
                doc["pack_version"] = version
                self._replace_manifest(pack.canonical_json(doc))
                self.assert_rejected("version does not match")
        self.assert_rejected("invalid pinned runtime-pack version", trust=self.key.trust(0))

    def test_unavailable_or_mismatched_synthetic_content(self):
        path = self.root / pack.artifact_roles("O0")[0][1]
        original = path.read_bytes()
        path.unlink()
        self.assert_rejected("pack file unavailable")
        path.write_bytes(original + b"\x00")
        self.assert_rejected("size mismatch: llvm-runtime")
        path.write_bytes(original[:-1] + bytes((original[-1] ^ 1,)))
        self.assert_rejected("SHA-256 mismatch: llvm-runtime")
        path.write_bytes(original)
        license_path = self.root / pack.artifact_roles("O0")[-1][1]
        license_path.unlink()
        self.assert_rejected("pack file unavailable: licenses/llhttp-LICENSE-MIT")

    def test_recheck_rejects_non_racing_replacement_of_synthetic_stage(self):
        with pack.verify_and_stage(self.root, self.request, self.trust, staging_parent=self.tmp) as staged:
            path = staged.runtime_paths[0]
            # Plain replacement at rest, same bytes and private mode; no concurrent action.
            # Retain the old inode so the filesystem cannot immediately recycle it.
            removed = path.with_suffix(".old")
            path.rename(removed)
            path.write_bytes(removed.read_bytes())
            path.chmod(0o400)
            with self.assertRaisesRegex(pack.PackError, "staged runtime-pack file identity changed"):
                staged.recheck()

    def test_cache_component_changes_with_key_profile_and_version(self):
        with pack.verify_and_stage(self.root, self.request, self.trust, staging_parent=self.tmp) as staged:
            baseline = staged.cache_identity()
        with lab.ephemeral_lab_key() as other:
            raw = (self.root / "manifest.json").read_bytes()
            self._publish_synthetic(self.root, raw, other.sign(raw))
            with pack.verify_and_stage(self.root, self.request, other.trust(), staging_parent=self.tmp) as staged:
                self.assertNotEqual(baseline, staged.cache_identity())
                self.assertEqual(baseline["manifest_sha256"], staged.manifest_sha256)
        self._fixture(self.root, self.request, self.key, version=2)
        with pack.verify_and_stage(self.root, self.request, self.key.trust(2), staging_parent=self.tmp) as staged:
            self.assertNotEqual(baseline, staged.cache_identity())
        o2_request = replace(self.request, profile="O2")
        self._fixture(self.root, o2_request, self.key)
        self.assert_rejected("qualification mismatch: profile")
        with pack.verify_and_stage(self.root, o2_request, self.trust, staging_parent=self.tmp) as staged:
            self.assertNotEqual(baseline, staged.cache_identity())

    def test_local_cli_exit_and_diagnostic(self):
        pubkey = self.tmp / "key.pub.der"
        pubkey.write_bytes(self.trust.public_key_der)
        command = ["/usr/bin/python3", "-I", HERE / "runtime_pack.py", self.root,
                   "--sysroot-sha256", self.request.sysroot_sha256, "--public-key-der", pubkey,
                   "--public-key-sha256", self.trust.public_key_sha256, "--pack-version", "1",
                   "--strict-verifier", strict_support.adapter,
                   "--strict-verifier-sha256", strict_support.adapter_sha256, "--profile"]
        env = {"PATH": "", "LC_ALL": "C"}
        good = subprocess.run([*command, "O0"], env=env, capture_output=True, timeout=8)
        self.assertEqual(good.returncode, 0, good.stderr.decode())
        self.assertEqual(json.loads(good.stdout)["qualification"]["profile"], "O0")
        self.assertFalse(good.stderr)
        bad = subprocess.run([*command, "O2"], env=env, capture_output=True, timeout=8)
        self.assertEqual(bad.returncode, 2)
        self.assertFalse(bad.stdout)
        self.assertIn(b"qualification mismatch: profile", bad.stderr)


    def test_ephemeral_signer_is_not_usable_after_context(self):
        with lab.ephemeral_lab_key() as key:
            public = key.trust()
        self.assertEqual(key.trust(), public)
        with self.assertRaisesRegex(pack.PackError, "lab key is not active"):
            key.sign(b"{}\n")



if __name__ == "__main__":
    unittest.main(verbosity=2)
