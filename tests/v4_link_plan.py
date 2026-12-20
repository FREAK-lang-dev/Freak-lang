#!/usr/bin/env python3
"""Unit checks for freak's own link plan (src/compiler/v4/tools/link_plan.py).

They build fake system and LLVM trees in a temporary directory, so they run
on any host in a second and link nothing; the gate
(llvm_inprocess_gate.py --lld --own-link) links real programs.
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/compiler/v4/tools"))
import link_plan  # noqa: E402


def touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


class LinkPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.prefix = self.base / "sys"
        self.llvm = self.base / "llvm"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def debian(self, multiarch: str) -> Path:
        libdir = self.prefix / "usr/lib" / multiarch
        for name in ("Scrt1.o", "crti.o", "crtn.o"):
            touch(libdir / name)
        return libdir

    def compiler_rt(self, triple: str) -> Path:
        rt = self.llvm / "lib/clang/22/lib" / triple
        for name in (link_plan.CRT_BEGIN, link_plan.CRT_END, link_plan.BUILTINS):
            touch(rt / name)
        return rt

    def test_x86_64_order_matches_clang_shape(self) -> None:
        libdir = self.debian("x86_64-linux-gnu")
        rt = self.compiler_rt("x86_64-unknown-linux-gnu")
        args = link_plan.elf_link_arguments(self.llvm, [Path("a.o"), Path("b.o")], Path("prog"),
                                            machine="x86_64", prefix=self.prefix)
        self.assertEqual(args[:13], ["-z", "relro", "--hash-style=gnu", "--build-id", "--eh-frame-hdr",
                                     "-m", "elf_x86_64", "-pie", "-dynamic-linker",
                                     "/lib64/ld-linux-x86-64.so.2", "-o", "prog", str(libdir / "Scrt1.o")])
        self.assertEqual(args[13:16], [str(libdir / "crti.o"), str(rt / "clang_rt.crtbegin.o"), f"-L{libdir}"])
        tail = args[args.index("a.o"):]
        self.assertEqual(tail, ["a.o", "b.o", "-lm", "-z", "muldefs", str(rt / "libclang_rt.builtins.a"), "-lc",
                                str(rt / "libclang_rt.builtins.a"), str(rt / "clang_rt.crtend.o"),
                                str(libdir / "crtn.o")])

    def test_aarch64_loader_and_emulation(self) -> None:
        self.debian("aarch64-linux-gnu")
        self.compiler_rt("aarch64-unknown-linux-gnu")
        args = link_plan.elf_link_arguments(self.llvm, [Path("a.o")], Path("prog"),
                                            machine="aarch64", prefix=self.prefix)
        self.assertIn("aarch64linux", args)
        self.assertIn("/lib/ld-linux-aarch64.so.1", args)

    def test_lib64_layout_without_multiarch(self) -> None:
        for name in ("Scrt1.o", "crti.o", "crtn.o"):
            touch(self.prefix / "usr/lib64" / name)
        self.compiler_rt("x86_64-unknown-linux-gnu")
        args = link_plan.elf_link_arguments(self.llvm, [Path("a.o")], Path("prog"),
                                            machine="x86_64", prefix=self.prefix)
        self.assertIn(str(self.prefix / "usr/lib64/Scrt1.o"), args)
        self.assertIn(f"-L{self.prefix / 'usr/lib64'}", args)

    def test_missing_start_files_name_the_package(self) -> None:
        (self.prefix / "usr/lib/x86_64-linux-gnu").mkdir(parents=True)
        self.compiler_rt("x86_64-unknown-linux-gnu")
        with self.assertRaisesRegex(link_plan.LinkPlanError, "libc6-dev"):
            link_plan.elf_link_arguments(self.llvm, [Path("a.o")], Path("prog"),
                                         machine="x86_64", prefix=self.prefix)

    def test_missing_compiler_rt_asks_for_a_fresh_fetch(self) -> None:
        self.debian("x86_64-linux-gnu")
        with self.assertRaisesRegex(link_plan.LinkPlanError, "trim-5"):
            link_plan.elf_link_arguments(self.llvm, [Path("a.o")], Path("prog"),
                                         machine="x86_64", prefix=self.prefix)

    def test_unknown_architecture_is_refused(self) -> None:
        with self.assertRaisesRegex(link_plan.LinkPlanError, "riscv64"):
            link_plan.host_elf_target("riscv64")


class MachoLinkPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.llvm = self.base / "llvm"
        self.sdk = self.base / "MacOSX.sdk"
        touch(self.sdk / "usr/lib/libSystem.tbd")
        (self.sdk / "SDKSettings.json").write_text('{"Version": "15.2", "DisplayName": "macOS 15.2"}')
        self.rt = touch(self.llvm / "lib/clang/22/lib/darwin" / link_plan.DARWIN_BUILTINS)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_arm64_line_matches_clang_shape(self) -> None:
        args = link_plan.macho_link_arguments(self.llvm, [Path("a.o"), Path("b.o")], Path("prog"),
                                              machine="arm64", sdk=self.sdk, environ={})
        self.assertEqual(args, ["-demangle", "-dynamic", "-arch", "arm64",
                                "-platform_version", "macos", "15.2", "15.2", "-syslibroot", str(self.sdk),
                                "-o", "prog", "a.o", "b.o", "-lSystem", str(self.rt)])

    def test_deployment_target_from_the_environment(self) -> None:
        args = link_plan.macho_link_arguments(self.llvm, [Path("a.o")], Path("prog"), machine="arm64",
                                              sdk=self.sdk, environ={"MACOSX_DEPLOYMENT_TARGET": "13.0"})
        index = args.index("-platform_version")
        self.assertEqual(args[index:index + 4], ["-platform_version", "macos", "13.0", "15.2"])

    def test_sdk_from_sdkroot(self) -> None:
        self.assertEqual(link_plan.macos_sdk({"SDKROOT": str(self.sdk)}), self.sdk)

    def test_not_an_sdk_is_refused(self) -> None:
        with self.assertRaisesRegex(link_plan.LinkPlanError, "libSystem.tbd"):
            link_plan.macos_sdk({"SDKROOT": str(self.base)})

    def test_bad_versions_are_refused(self) -> None:
        with self.assertRaisesRegex(link_plan.LinkPlanError, "MACOSX_DEPLOYMENT_TARGET"):
            link_plan.deployment_target("15.2", {"MACOSX_DEPLOYMENT_TARGET": "fifteen"})
        (self.sdk / "SDKSettings.json").write_text('{"DisplayName": "macOS"}')
        with self.assertRaisesRegex(link_plan.LinkPlanError, "SDK version"):
            link_plan.sdk_version(self.sdk)

    def test_missing_builtins_ask_for_a_fresh_fetch(self) -> None:
        self.rt.unlink()
        with self.assertRaisesRegex(link_plan.LinkPlanError, "trim-5"):
            link_plan.macho_link_arguments(self.llvm, [Path("a.o")], Path("prog"), machine="arm64",
                                           sdk=self.sdk, environ={})

    def test_intel_is_refused_until_the_release_ships_it(self) -> None:
        with self.assertRaisesRegex(link_plan.LinkPlanError, "x86_64"):
            link_plan.macho_arch("x86_64")


if __name__ == "__main__":
    unittest.main()
