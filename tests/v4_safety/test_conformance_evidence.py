"""The audit's promoted V4 rows and the programs that prove them."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from freakc.auditor import v4_evidence_gaps  # noqa: E402


class EvidenceTests(unittest.TestCase):
    def gaps(self, text: str) -> list[str]:
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            tools = repo / "src/compiler/v4/tools"
            tools.mkdir(parents=True)
            (tools / "check_v4.py").write_text("def check_v4_native_dyn() -> None:\n    pass\n", encoding="utf-8")
            cases = repo / "tests/v4_safety/cases/conformance"
            cases.mkdir(parents=True)
            (cases / "pipe_run.fk").write_text("", encoding="utf-8")
            return v4_evidence_gaps(text, repo)

    def test_a_promoted_row_names_a_live_proof(self):
        text = "| pipe | ⚠️ | ✅ V4 | Evidence: `conformance/pipe_run`, `check_v4_native_dyn` |"
        self.assertEqual(self.gaps(text), [])

    def test_a_promoted_row_without_evidence_is_named(self):
        cited = "\n| pipe | ✅ | ✅ | Evidence: `conformance/pipe_run` |"
        self.assertEqual(self.gaps("| dyn | ⚠️ | ✅ V4 | `check_v4_native_dyn` |" + cited),
                         ["audit line 1: a ✅ V4 row names no evidence"])

    def test_evidence_that_is_gone_is_named(self):
        text = "| pipe | ⚠️ | ✅ V4 | Evidence: `conformance/pipe_run`, `check_v4_native_gone` |"
        self.assertEqual(self.gaps(text), ["audit line 1: evidence `check_v4_native_gone` does not exist"])

    def test_a_conformance_case_proves_a_row(self):
        self.assertEqual(self.gaps(""), ["conformance/pipe_run proves no audit row"])

    def test_the_audit_document(self):
        text = (ROOT / "freak-conformance-audit.md").read_text(encoding="utf-8")
        self.assertEqual(v4_evidence_gaps(text, ROOT), [])


if __name__ == "__main__":
    unittest.main()
