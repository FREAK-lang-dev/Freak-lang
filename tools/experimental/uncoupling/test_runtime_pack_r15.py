"""Contract tests using R1.5-admitted ELF from reviewed native scalar fixtures."""

from dataclasses import replace
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import lab_pack
import runtime_pack as core
import runtime_pack_r15 as r15


def admission_checker():
    here = Path(__file__).resolve().parent
    fallback = here.parents[2] / "freakc/runtime/runtime2freak/admit.py"
    if not fallback.is_file():
        fallback = here.parent / "runtime2freak/admit.py"
    path = Path(os.environ.get("FREAK_R15_ADMIT", fallback))
    if not path.is_file():
        raise unittest.SkipTest("provide the reviewed R1.5 admit.py through FREAK_R15_ADMIT")
    spec = importlib.util.spec_from_file_location("r15_fixture_checker", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module, core.sha256(path.read_bytes())


class VariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.checker, cls.checker_sha = admission_checker()

    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.key = self.enterContext(lab_pack.ephemeral_lab_key())
        self.req = core.phase1_request("O2", "1" * 64)

    def witness(self, kind):
        assembly = {
            "leaf.o": "long fixture_leaf(long n) { return n ^ 19; }",
        }
        modules = [{"object": "leaf.o", "exports": {"fixture_leaf": "i64(i64)"}, "imports": {}}]
        if kind == "archive":
            assembly["consumer.o"] = ("extern long fixture_leaf(long n);"
                                      "long fixture_value(long n) { return fixture_leaf(n) + 1; }")
            modules.append({"object": "consumer.o", "exports": {"fixture_value": "i64(i64)"},
                            "imports": {"fixture_leaf": {"provider": "leaf.o", "abi": "i64(i64)"}}})
        root = self.temp / kind
        root.mkdir()
        objects = {}
        sources = {}
        gcc = Path("/usr/bin/gcc")
        for name, program in assembly.items():
            raw = program.encode("ascii")
            subprocess.run([gcc, "-x", "c", "-c", "-O2", "-fPIC", "-fno-asynchronous-unwind-tables",
                            "-fno-unwind-tables", "-fno-stack-protector", "-fcf-protection=none", "-o", root / name, "-"],
                           input=raw, check=True, timeout=15)
            objects[name] = (root / name).read_bytes()
            sources[name] = core.sha256(raw)
        output = root / ("output.o" if kind == "object" else "output.a")
        plan = {"schema": self.checker.PLAN_SCHEMA, "target": self.req.target, "modules": modules}
        publish = self.checker.publish_object if kind == "object" else self.checker.publish_archive
        receipt = publish(plan, objects, output)
        flags = ["-O2", "-g", "-m64", "-march=x86-64", "-mtune=generic", "-fPIC", "-fno-lto",
                 "-D_CRT_SECURE_NO_WARNINGS"]
        gcc_sha = core.sha256(gcc.read_bytes())
        provenance = {
            "schema": r15.CORE_PRODUCER_SCHEMA,
            "core": {"revision": self.req.compiler_base, "gcc": "13.3.0", "gcc_sha256": gcc_sha,
                     "runtime": {name: {"source_sha256": "1" * 64, "flags": flags}
                                 for name in ("llvm-runtime", "core-runtime")}},
            "standalone": {"schema": r15.PRODUCER_SCHEMA, "compiler_commit": "2" * 40,
                           "compiler_sha256": "3" * 64, "admitter_sha256": self.checker_sha,
                           "coordinator_sha256": "4" * 64, "backend": "c", "tool_sha256": gcc_sha,
                           "profile": "O2", "target": self.req.target, "sources": sources},
        }
        return output.read_bytes(), *(core.canonical_json(d) for d in (plan, receipt, provenance))

    def issue(self, kind, witness):
        pin = r15.admit_snapshots("additive", kind, self.req, self.checker, self.checker_sha, *witness)
        root = self.temp / ("pack-" + kind)
        rows = []
        fixture = witness[0]
        if kind == "archive":
            fixture = (self.temp / kind / "leaf.o").read_bytes()
        files = [(role, path, fixture if i < 2 else b"Test license.\n")
                 for i, (role, path) in enumerate(core.artifact_roles("O2"))]
        files += [(role, path, raw) for (role, path, _), raw in
                  zip(r15.artifact_specs("O2", kind), witness, strict=True)]
        for role, relative, raw in files:
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            rows.append(core.Artifact(role, relative, len(raw), core.sha256(raw)))
        manifest = r15.manifest_bytes(self.req, 1, rows, pin)
        (root / "manifest.json").write_bytes(manifest)
        (root / "manifest.sig").write_bytes(self.key.sign(manifest, signature_context=r15.SIGNATURE_CONTEXT))
        return root, pin

    def verify(self, root, pin, request=None):
        return r15.verify_and_stage(root, request or self.req, self.key.trust(), pin,
                                    checker=self.checker, checker_sha256=self.checker_sha,
                                    staging_parent=self.temp)

    def test_exact_closed_object_and_two_member_archive_have_distinct_cache_identity(self):
        identities = {}
        for kind in ("object", "archive"):
            witness = self.witness(kind)
            root, pin = self.issue(kind, witness)
            with self.verify(root, pin) as selected:
                selected.recheck()
                self.assertEqual(len(selected.runtime_paths), 2)
                staged = selected.standalone_path
                self.assertEqual(staged.read_bytes(), witness[0])
                self.assertEqual(staged.stat().st_mode & 0o777, 0o400)
                identities[kind] = selected.cache_identity()
                self.assertEqual(identities[kind]["lane"], r15.CACHE_LANE)
                self.assertEqual(identities[kind]["standalone"]["artifact_sha256"], core.sha256(witness[0]))
            self.assertFalse(staged.exists())
        self.assertNotEqual(core.CACHE_LANE, r15.CACHE_LANE)
        self.assertNotEqual(identities["object"], identities["archive"])

    def test_compiler_provenance_requires_i64_results(self):
        _, raw_plan, _, raw_provenance = self.witness("object")
        plan = json.loads(raw_plan)
        plan["modules"][0]["exports"]["fixture_leaf"] = "opaque-const*(i64)"
        validated = self.checker.validate_plan(plan)
        doc = json.loads(raw_provenance)["standalone"]
        with self.assertRaisesRegex(core.PackError, "requires i64 results"):
            r15._validate_producer(doc, self.req, "additive", validated, self.checker_sha)

    def test_core_verifier_has_no_r15_opt_in_and_profile_cannot_fallback(self):
        root, pin = self.issue("object", self.witness("object"))
        with self.assertRaisesRegex(core.PackError, "signature"):
            with core.verify_and_stage(root, self.req, self.key.trust()):
                self.fail("R1.5 is never implicitly selected")
        with self.assertRaisesRegex(core.PackError, "profile"):
            with self.verify(root, pin, replace(self.req, profile="O3")):
                self.fail("a different profile cannot select the pack")

    def test_provenance_pin_and_missing_evidence_fail_before_staging(self):
        root, pin = self.issue("object", self.witness("object"))
        with self.assertRaisesRegex(core.PackError, "independent consumer pins"):
            with self.verify(root, replace(pin, producer_manifest_sha256="7" * 64)):
                self.fail("a different producer cannot select the pack")
        (root / "admission/receipt.json").unlink()
        with self.assertRaisesRegex(core.PackError, "admission/receipt.json"):
            with self.verify(root, pin):
                self.fail("an absent receipt cannot be staged")
        self.assertFalse(list(self.temp.glob("freak-runtime-pack-*")))

    def test_embedded_producer_routes_remain_separately_pinned(self):
        artifact, plan, receipt, raw_provenance = self.witness("object")
        p = json.loads(raw_provenance)
        p["standalone"]["tool_sha256"] = None
        pins = {}
        for backend in ("embedded-llvm", "native-irbuilder"):
            p["standalone"]["backend"] = backend
            pins[backend] = r15.admit_snapshots(
                "additive", "object", self.req, self.checker, self.checker_sha,
                artifact, plan, receipt, core.canonical_json(p))
        self.assertNotEqual(pins["embedded-llvm"].producer_manifest_sha256,
                            pins["native-irbuilder"].producer_manifest_sha256)
        p["standalone"]["tool_sha256"] = "6" * 64
        with self.assertRaisesRegex(core.PackError, "producer backend or tool pin"):
            r15.admit_snapshots("additive", "object", self.req, self.checker, self.checker_sha,
                                artifact, plan, receipt, core.canonical_json(p))

    def test_ordinary_fixture_is_not_the_bytebuffer_contract(self):
        witness = self.witness("object")
        with self.assertRaisesRegex(core.PackError, "ByteBuffer"):
            artifact, plan, receipt, raw_provenance = witness
            p = json.loads(raw_provenance)
            p["core"]["runtime"]["core-runtime"]["flags"].append(r15.BYTEBUFFER_MACRO)
            r15.admit_snapshots("bytebuffer", "object", self.req, self.checker, self.checker_sha,
                                artifact, plan, receipt, core.canonical_json(p))


if __name__ == "__main__":
    unittest.main()
