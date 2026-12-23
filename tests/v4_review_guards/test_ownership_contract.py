"""The ownership contract in MEIYA.md: every named evidence file exists, no
snapshot code reads Runtime MIR, and codegen emits no landing pad while the
panic path runs no cleanup. Pure Python; no compiler execution."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
V4 = ROOT / "src/compiler/v4"
CONTRACT_PARTS = (
    "Aggregates",
    "Closure environments",
    "Receivers and lends",
    "Generics",
    "Panic path",
    "What Runtime MIR reads",
)
# A name in the contract, by where it lives.
EVIDENCE = re.compile(r"`((?:borrowck_\w+|dyn|numeric|examples|tests)/[\w.]+)`")
RUNTIME_MIR_READ = re.compile(r"\bv4_mir_(?:runtime|drop_plan)_\w+")
UNWIND_IR = re.compile(r"\b(?:invoke|landingpad|personality|cleanuppad)\b")
TASK = re.compile(r"^task (\w+)\(.*?^}", re.MULTILINE | re.DOTALL)


def crate(name: str) -> str:
    return (V4 / "crates" / name / "src/lib.fk").read_text(encoding="utf-8")


def code(source: str) -> str:
    return "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("--"))


def evidence_path(name: str) -> Path:
    if name.startswith(("examples/", "tests/")):
        return V4 / name
    return ROOT / "tests/v4_safety/cases" / f"{name}.fk"


def snapshot_tasks_reading_runtime_mir(source: str) -> list[str]:
    return [
        match.group(1)
        for match in TASK.finditer(code(source))
        if "snapshot" in match.group(1) and RUNTIME_MIR_READ.search(match.group(0))
    ]


class OwnershipContract(unittest.TestCase):
    def setUp(self):
        text = (V4 / "docs/MEIYA.md").read_text(encoding="utf-8")
        self.contract = text.split("## Ownership contract\n", 1)[1].split("\n## ", 1)[0]

    def test_every_part_names_existing_evidence(self):
        parts = re.split(r"^\*\*(.+?)\.\*\* ", self.contract, flags=re.MULTILINE)
        self.assertEqual(tuple(parts[1::2]), CONTRACT_PARTS)
        for title, body in zip(parts[1::2], parts[2::2]):
            names = EVIDENCE.findall(body)
            if title != "What Runtime MIR reads":
                self.assertTrue(names, f"{title} names no evidence")
            for name in names:
                self.assertTrue(evidence_path(name).exists(), f"{title}: {name} does not exist")

    def test_no_snapshot_reads_runtime_mir(self):
        for name in ("freak_mir", "freak_borrowck"):
            source = crate(name)
            self.assertTrue(any("snapshot" in m.group(1) for m in TASK.finditer(source)), name)
            self.assertEqual(snapshot_tasks_reading_runtime_mir(source), [], name)
        for name in ("freak_snapshot", "freak_editor", "freak_query", "freak_lsp"):
            self.assertIsNone(RUNTIME_MIR_READ.search(code(crate(name))), name)

    def test_a_snapshot_read_would_be_seen(self):
        probe = "task v4_mir_snapshot_probe(mir: int) -> bool {\n    give back v4_mir_runtime_ready(mir)\n}\n"
        self.assertEqual(snapshot_tasks_reading_runtime_mir(probe), ["v4_mir_snapshot_probe"])

    def test_panic_path_emits_no_landing_pad(self):
        self.assertIsNone(UNWIND_IR.search(code(crate("freak_codegen_llvm"))))
        self.assertIsNotNone(UNWIND_IR.search('out = "  invoke void @f() to label %ok unwind label %pad"'))


if __name__ == "__main__":
    unittest.main()
