"""Defensive strict-shape tests for the one lab trust parser."""
import unittest
import runtime_pack as pack


class TrustConfigTests(unittest.TestCase):
    def config(self):
        return {key: {} for key in pack._LAB_QUALIFICATION_KEYS} | {
            "schema": pack.LAB_QUALIFICATION_SCHEMA, "source_commit": "a" * 40,
             "public_der": "", "public_sha256": "0" * 64, "required_pack_version": 1,
            "strict_verifier": {"size": 1, "sha256": "a" * 64, "policy": pack.STRICT_SIGNATURE_POLICY},
        }

    def test_both_producer_shapes_use_canonical_bytes(self):
        for doc in (self.config(), self.config() | {"r15": {}}):
            with self.subTest(r15="r15" in doc):
                self.assertEqual(doc, pack.parse_lab_qualification(pack.canonical_json(doc)))

    def test_rejects_noncanonical_encodings_for_both_shapes(self):
        for doc in (self.config(), self.config() | {"r15": {}}):
            canon = pack.canonical_json(doc)
            for raw in (b" " + canon, canon.rstrip(),
                        canon.replace(b'"schema":', b'"schema":"phase2-elf-v1","schema":', 1),
                        canon.replace(b'"required_pack_version":1', b'"required_pack_version":1.0', 1)):
                with self.subTest(r15="r15" in doc, raw=raw[:12]):
                    with self.assertRaises(pack.PackError):
                        pack.parse_lab_qualification(raw)

    def test_refuses_unknown_fields_and_limits(self):
        for raw in (pack.canonical_json(self.config() | {"debug-policy": True}),
                    pack.canonical_json(self.config() | {"schema": "phase2-elf-v1"}),
                    pack.canonical_json(self.config() | {"strict_verifier": {
                        "size": 1, "sha256": "a" * 64, "policy": "alternate"}}),
                    pack.canonical_json(self.config() | {"strict_verifier": {
                        "size": True, "sha256": "a" * 64, "policy": pack.STRICT_SIGNATURE_POLICY}}),
                    b"x" * (pack.LAB_QUALIFICATION_LIMIT + 1), b""):
            with self.assertRaises(pack.PackError):
                pack.parse_lab_qualification(raw)


if __name__ == "__main__":
    unittest.main()
