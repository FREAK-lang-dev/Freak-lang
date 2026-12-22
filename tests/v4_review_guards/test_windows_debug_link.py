"""`build_v4.py -g` on Windows: an MSVC-target Clang links in PDB mode, where
gdb finds neither the DWARF nor a symbol table, so the link asks for both."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "compiler" / "v4" / "tools"))

import build_v4  # noqa: E402


class WindowsDebugLinkTests(unittest.TestCase):
    def link_args(self, platform: str, triple: str, flags: tuple[str, ...]) -> tuple[str, ...]:
        answer = subprocess.CompletedProcess(["clang"], 0, stdout=triple + "\n", stderr="")
        with mock.patch.object(build_v4.sys, "platform", platform), \
                mock.patch.object(build_v4.subprocess, "run", return_value=answer):
            return build_v4.debug_link_args("clang", flags)

    def test_msvc_debug_link_keeps_dwarf(self) -> None:
        self.assertEqual(self.link_args("win32", "x86_64-pc-windows-msvc", ("-g",)),
                         ("-fuse-ld=lld", "-Wl,-debug:dwarf"))

    def test_other_links_are_unchanged(self) -> None:
        self.assertEqual(self.link_args("win32", "x86_64-pc-windows-msvc", ()), ())
        self.assertEqual(self.link_args("win32", "x86_64-w64-windows-gnu", ("-g",)), ())
        self.assertEqual(self.link_args("linux", "x86_64-unknown-linux-gnu", ("-g",)), ())


if __name__ == "__main__":
    unittest.main()
