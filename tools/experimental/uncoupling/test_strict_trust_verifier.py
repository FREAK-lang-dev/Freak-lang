"""Verify mandatory adapter selection and strict role enrollment wiring."""
import hashlib
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import lab_pack
import runtime_distribution as release
import runtime_pack as pack
import strict_trust_test_support as support


class StrictTrustTests(unittest.TestCase):
    def child(self, snippet, *args):
        return subprocess.run([sys.executable, "-B", "-c", snippet, *map(str, args)],
                              cwd=Path(__file__).absolute().parent, check=False,
                              capture_output=True, text=True, timeout=15)

    def test_existing_adapter_identity_may_not_be_reselected(self):
        with self.assertRaisesRegex(pack.PackError, "reselection requires a fresh process"):
            pack.initialize_strict_verifier(support.adapter, support.adapter_sha256)

    def test_uninitialized_or_wrong_pin_refuses_before_identity(self):
        with lab_pack.ephemeral_lab_key() as key:
            public = key.public_key_der.hex()
        result = self.child("""
import sys, runtime_pack as p
from pathlib import Path
der = bytes.fromhex(sys.argv[1])
for operation, vanishes in (
    (lambda: p.admitted_key_fingerprint(der), "not initialized"),
    (lambda: p.initialize_strict_verifier(Path(sys.argv[2]), sys.argv[3]), "pin mismatch"),
    (lambda: p.admitted_key_fingerprint(der), "not initialized"),
):
    try:
        operation()
    except p.PackError as err:
        assert vanishes in str(err), err
    else:
        raise AssertionError("strict trust unexpectedly resolved without the exact adapter")
""", public, support.adapter, "0" * 64)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_key_id_uses_admitted_der_before_identity(self):
        with lab_pack.ephemeral_lab_key() as key:
            good = key.public_key_der
        self.assertEqual(release._key(good), hashlib.sha256(good).hexdigest())
        # Wrong DER algorithm header is an ordinary invalid enrollment input.
        bad = bytes([0x00]) + good[1:]
        with patch.object(pack, "sha256", side_effect=AssertionError("unadmitted DER was hashed")):
            with self.assertRaisesRegex(pack.PackError, "not Ed25519 SPKI DER"):
                release._key(bad)
            with self.assertRaisesRegex(pack.PackError, "not Ed25519 SPKI DER"):
                pack._validate_trust(pack.PackTrust(bad, "a" * 64, 1))

    def test_authentication_preserves_exact_role_domain(self):
        data = pack.canonical_json({"fixture": "strict domain segregation"})
        with lab_pack.ephemeral_lab_key() as key:
            context = release.context("builder")
            sig = key.sign(data, signature_context=context)
            pack._authenticate(data, sig, key.public_key_der, None, context)
            with self.assertRaisesRegex(pack.PackError, "signature verification failed"):
                pack._authenticate(data, sig, key.public_key_der, None, release.context("recipe"))
