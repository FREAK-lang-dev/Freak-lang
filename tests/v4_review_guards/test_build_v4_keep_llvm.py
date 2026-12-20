"""build_v4.py --keep-llvm must never overwrite a source, a link input,
the linked program or the compiler (by path, symlink or hard link)."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "src/compiler/v4/tools"
sys.path.insert(0, str(TOOLS))
SPEC = importlib.util.spec_from_file_location("build_v4_keep_llvm_guard", TOOLS / "build_v4.py")
build_v4 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_v4)


class KeepLlvmPath(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.compiler = self.root / "freakc_v4"
        self.compiler.write_bytes(b"\x7fELF compiler bytes")
        self.source = self.root / "main.fk"
        self.source.write_text("say \"hi\"\n", encoding="utf-8")
        self.output = self.root / "program"
        self.kernel = self.root / "kernel.S"
        self.kernel.write_text(".text\n", encoding="utf-8")
        self.protected = [self.source, self.kernel, self.output, self.compiler]

    def tearDown(self):
        self.temporary.cleanup()

    def refused(self, keep):
        with self.assertRaises(RuntimeError):
            build_v4.require_keep_llvm_path(keep, self.protected)
        self.assertEqual(self.compiler.read_bytes(), b"\x7fELF compiler bytes")
        self.assertEqual(self.kernel.read_text(encoding="utf-8"), ".text\n")

    def test_a_fresh_path_is_accepted(self):
        build_v4.require_keep_llvm_path(self.root / "module.ll", self.protected)

    def test_the_compiler_is_refused(self):
        self.refused(self.compiler)

    def test_a_symlink_to_the_compiler_is_refused(self):
        link = self.root / "compiler-link.ll"
        link.symlink_to(self.compiler)
        self.refused(link)

    def test_a_hard_link_to_the_compiler_is_refused(self):
        link = self.root / "compiler-hard.ll"
        os.link(self.compiler, link)
        self.refused(link)

    def test_a_link_input_and_its_links_are_refused(self):
        self.refused(self.kernel)
        symlink = self.root / "kernel-link.ll"
        symlink.symlink_to(self.kernel)
        self.refused(symlink)
        hard = self.root / "kernel-hard.ll"
        os.link(self.kernel, hard)
        self.refused(hard)

    def test_the_output_and_a_source_are_refused(self):
        self.refused(self.output)
        self.refused(self.source)


if __name__ == "__main__":
    unittest.main()
