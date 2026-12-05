"""Portable policy tests; the link/execute matrix lives in the integration gate."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import elf_planner as plan


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.runtime = {}
        # These are inert stand-ins: the planner trusts runtime bindings from
        # pack/sysroot admission. Never execute this test plan.
        for role in plan.RUNTIME_ROLES:
            path = self.root / role
            path.write_bytes(role.encode())
            self.runtime[role] = plan.bind(path)
        self.obj = self.root / "program.o"
        subprocess.run(["as", "--64", "-o", self.obj],
                       input=b".text\n.globl sample\nsample: ret\n", check=True)
        self.archive = self.root / "additions.a"
        subprocess.run(["ar", "rcsD", self.archive, self.obj], check=True)

    def form(self, objects, runtime=None):
        return plan.build_plan(objects, self.runtime if runtime is None else runtime,
                               runtime_pack_id="unit-fixture", output=self.root / "result")

    def test_explicit_order_and_repeated_archive(self):
        object_ = plan.inspect_relocatable(self.obj)
        archive = plan.inspect_native(self.archive, "static")
        recipe = self.form([object_, archive, archive])
        recipe.verify()
        paths = [item for item in recipe.argv if item.startswith(str(self.root))]
        self.assertEqual(paths.count(str(self.archive)), 2)
        self.assertLess(paths.index(str(self.obj)), paths.index(str(self.archive)))
        self.assertIn("--no-dependent-libraries", recipe.argv)
        self.assertNotIn("-rpath", recipe.argv)

    def test_parser_refusals(self):
        for raw in (b"", b"INPUT(libc.so)", b"BC\xc0\xde"):
            with self.subTest(raw=raw), self.assertRaises(plan.AdmissionError):
                plan._relocatable(raw)
        with self.assertRaises(plan.AdmissionError):
            plan._archive(b"!<thin>\n")

    def test_exact_runtime_roles(self):
        runtime = dict(self.runtime)
        runtime.pop("Scrt1.o")
        with self.assertRaisesRegex(plan.AdmissionError, "runtime roles"):
            self.form([plan.inspect_relocatable(self.obj)], runtime)

    def test_does_not_repeat_application_object(self):
        object_ = plan.inspect_relocatable(self.obj)
        with self.assertRaisesRegex(plan.AdmissionError, "archive may repeat"):
            self.form([object_, object_])


if __name__ == "__main__":
    unittest.main()
