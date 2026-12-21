"""Standard-library tests with harmless native ELF fixtures; no invalid object is linked."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HELPERS = Path(__file__).resolve().parents[1] / "freakc/runtime/runtime2freak"
sys.path.insert(0, str(HELPERS))
import admit
SCALAR = "i64(i64)"
POINTER = "opaque-const*(opaque-const*)"
# Neutralize distro defaults; these fixtures model baseline ABI-1 objects.
C_FLAGS = ("-m64", "-march=x86-64", "-mtune=generic", "-std=c11", "-O2", "-fPIC",
           "-fno-lto", "-fcf-protection=none", "-fno-stack-protector", "-g0",
           "-fno-unwind-tables", "-fno-asynchronous-unwind-tables", "-fno-ident")
CC = shutil.which("cc")
HAS_NATIVE_TOOLS = CC and sys.platform == "linux" and platform.machine() == "x86_64"


def module(obj, exports, imports=None):
    return {"object": obj, "exports": exports, "imports": imports or {}}


def edge(provider, abi=SCALAR):
    return {"provider": provider, "abi": abi}


def plan(*modules):
    return {"schema": admit.PLAN_SCHEMA, "target": admit.TARGET, "modules": list(modules)}


def graph_plan():
    # Keep provider-first archive order; the normal archive index must still
    # resolve the late entry member and its earlier providers.
    return plan(module("base.o", {"scalar_base": SCALAR}),
                module("middle.o", {"scalar_middle": SCALAR}, {"scalar_base": edge("base.o")}),
                module("facade.o", {"scalar_eval": SCALAR},
                       {"scalar_middle": edge("middle.o"), "scalar_base": edge("base.o")}))


class DeclaredPlanTests(unittest.TestCase):
    def test_exact_provider_and_supported_pointer_contract(self):
        validated = admit.validate_plan(graph_plan())
        self.assertEqual(validated.dependencies, {"base.o": set(), "middle.o": {"base.o"},
                                                   "facade.o": {"middle.o", "base.o"}})
        self.assertEqual(admit.validate_plan(plan(
            module("mixed.o", {"mixed": "i64(opaque-const*,i64)", "zero": "opaque-const*()"})
        )).providers["mixed"], ("mixed.o", "i64(opaque-const*,i64)"))

    def test_reject_undeclared_wrong_and_duplicate_provider(self):
        for edit, diagnostic in (
            (lambda p: p[0]["exports"].clear(), "malformed exports"),
            (lambda p: p[0]["exports"].update({"different": p[0]["exports"].pop("scalar_base")}),
             "unresolved declared import"),
            (lambda p: p[1]["imports"].update(scalar_base=edge("facade.o")), "wrong declared provider"),
            (lambda p: p[1]["exports"].update(scalar_base=SCALAR), "duplicate export"),
            (lambda p: p[1].update(object="base.o"), "duplicate object"),
            (lambda p: p[1].update(object="../middle.o"), "invalid or duplicate object"),
        ):
            with self.subTest(diagnostic=diagnostic):
                candidate = deepcopy(graph_plan())
                edit(candidate["modules"])
                with self.assertRaisesRegex(admit.Reject, diagnostic):
                    admit.validate_plan(candidate)

    def test_reject_wrong_abi_and_forbidden_startup_names(self):
        for mismatch in (POINTER, "i64()", "i64(opaque-const*)"):
            candidate = graph_plan()
            candidate["modules"][1]["imports"]["scalar_base"]["abi"] = mismatch
            with self.subTest(abi=mismatch), self.assertRaisesRegex(admit.Reject, "ABI mismatch"):
                admit.validate_plan(candidate)
        for signature in ("owned*()", "i32(i32)", "i64(i64,...)", "i64(i64, i64)"):
            with self.subTest(abi=signature), self.assertRaisesRegex(admit.Reject, "unsupported ABI"):
                admit.validate_plan(plan(module("base.o", {"scalar_base": signature})))
        for symbol in ("main", "_start", "__freak_generated_top_level", "freak_llvm_setup_args"):
            with self.subTest(symbol=symbol), self.assertRaisesRegex(admit.Reject, "forbidden export"):
                admit.validate_plan(plan(module("base.o", {symbol: SCALAR})))

    def test_reject_self_and_three_module_cycles(self):
        candidate = graph_plan()
        candidate["modules"][0]["imports"]["scalar_base"] = edge("base.o")
        with self.assertRaisesRegex(admit.Reject, r"cycle: base.o -> base.o"):
            admit.validate_plan(candidate)
        candidate["modules"][0]["imports"] = {"scalar_eval": edge("facade.o")}
        del candidate["modules"][2]["imports"]["scalar_base"]
        with self.assertRaisesRegex(admit.Reject, r"cycle: base.o -> facade.o -> middle.o -> base.o"):
            admit.validate_plan(candidate)

    def test_json_duplicate_keys_and_invalid_values(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "plan.json"
            for doc, error in (
                ('{"imports":{"scalar_base":[],"scalar_base":[]}}', r"duplicate JSON key: 'scalar_base'"),
                ('{"exports":{},"exports":{}}', r"duplicate JSON key: 'exports'"),
                ('{"modules":NaN}', "no numeric fields"),
                ('{"modules":', "invalid plan JSON"),
            ):
                with self.subTest(doc=doc):
                    path.write_text(doc, encoding="utf-8")
                    with self.assertRaisesRegex(admit.Reject, error):
                        admit.read_json(path)


@unittest.skipUnless(HAS_NATIVE_TOOLS, "native x86-64 Linux and a system C compiler are needed")
class NativeAdmissionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def run_tool(self, args, folder=None):
        result = subprocess.run(args, cwd=folder or self.root, timeout=30, check=False,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, f"{args[0]}: {result.stdout}\n{result.stderr}")
        return result.stdout

    def compile(self, folder, name, source, *flags):
        file = Path(name).with_suffix(".c")
        (folder / file).write_text("#include <stdint.h>\n" + source + "\n", encoding="ascii")
        self.run_tool([CC, *C_FLAGS, *flags, "-c", file.name, "-o", name], folder)
        return (folder / name).read_bytes()

    def candidates(self, folder):
        folder.mkdir()
        return {
            "base.o": self.compile(folder, "base.o", "int64_t scalar_base(int64_t x) { return x ^ 29; }"),
            "middle.o": self.compile(folder, "middle.o", """extern int64_t scalar_base(int64_t);
                        int64_t scalar_middle(int64_t x) { return scalar_base(x); }"""),
            "facade.o": self.compile(folder, "facade.o", """extern int64_t scalar_base(int64_t);
                        extern int64_t scalar_middle(int64_t);
                        int64_t scalar_eval(int64_t x) { return scalar_middle(x) + scalar_base(x); }"""),
        }

    def invoke_cli(self, folder, output, candidate):
        path = folder / "plan.json"
        path.write_text(json.dumps(candidate), encoding="utf-8")
        args = [sys.executable, "-B", str(HELPERS / "admit.py"), "--plan", str(path),
                "--objects", str(folder), "--output", str(output)]
        return subprocess.run(args, cwd=self.root, timeout=30, check=False, capture_output=True, text=True)

    def test_archive_cli_is_reproducible_and_links_with_foreign_consumer(self):
        artifacts, reports = [], []
        for name in ("first clean root", "another clean root"):
            folder = self.root / name
            objects = self.candidates(folder)
            out = folder / "libscalar.a"
            result = self.invoke_cli(folder, out, graph_plan())
            self.assertEqual(result.returncode, 0, result.stderr)
            archive = out.read_bytes()
            report = json.loads(result.stdout)
            self.assertEqual(report["archive_sha256"], hashlib.sha256(archive).hexdigest())
            self.assertEqual(report["objects"][-1]["dependencies"], ["base.o", "middle.o"])
            admit.check_archive(archive, objects, graph_plan())
            self.assertEqual(list(folder.glob(".r2f-stage-*")), [])
            # Native consumer imports only the facade; the platform linker uses
            # our archive index to find both providers without listing them.
            (folder / "main.c").write_text("""
                #include <stdint.h>
                extern int64_t scalar_eval(int64_t);
                int main(void) {
                    return scalar_eval(7) != 52 || scalar_eval(-2) != -58;
                }
            """, encoding="ascii")
            self.run_tool([CC, "main.c", out.name, "-o", "consume"], folder)
            self.run_tool([folder / "consume"], folder)
            artifacts.append((objects, archive))
            reports.append(report)
        self.assertEqual(artifacts[0], artifacts[1])
        self.assertEqual(reports[0], reports[1])

    def test_object_cli_and_no_clobber_for_both_forms(self):
        folder = self.root / "single"
        objects = self.candidates(folder)
        candidate = plan(module("base.o", {"scalar_base": SCALAR}))
        out = self.root / "closed.o"
        result = self.invoke_cli(folder, out, candidate)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(out.read_bytes(), objects["base.o"])
        self.assertEqual(json.loads(result.stdout)["object_sha256"], hashlib.sha256(out.read_bytes()).hexdigest())
        repeated = self.invoke_cli(folder, out, candidate)
        self.assertNotEqual(repeated.returncode, 0)
        self.assertIn("output already exists", repeated.stderr)
        self.assertEqual(out.read_bytes(), objects["base.o"])
        archive = self.root / "preserve.a"
        archive.write_bytes(b"previous artifact")
        with self.assertRaisesRegex(admit.Reject, "output already exists"):
            admit.publish_archive(graph_plan(), objects, archive)
        self.assertEqual(archive.read_bytes(), b"previous artifact")
        with self.assertRaisesRegex(admit.Reject, "one self-contained module"):
            admit.publish_object(graph_plan(), objects, self.root / "not_closed.o")
        self.assertFalse((self.root / "not_closed.o").exists())

    def test_intra_module_direct_call_admitted_and_local_rejected(self):
        good_obj = self.compile(
            self.root, "intra.o",
            "__attribute__((noinline)) int64_t r2f_inner(int64_t x) { return x + 17; }\n"
            "int64_t r2f_outer(int64_t x) { return r2f_inner(x) * 2; }\n",
            "-O0",
        )
        exports, imports = admit.elf_symbols(good_obj)
        self.assertEqual(exports, {"r2f_inner", "r2f_outer"})
        self.assertEqual(imports, set())
        out = self.root / "intra_out.o"
        admit.publish_object(
            plan(module("intra.o", {"r2f_inner": SCALAR, "r2f_outer": SCALAR})),
            {"intra.o": good_obj},
            out,
        )
        (self.root / "intra_main.c").write_text(
            "#include <stdint.h>\n"
            "extern int64_t r2f_outer(int64_t);\n"
            "int main(void) { return r2f_outer(4) != 42; }\n",
            encoding="ascii",
        )
        self.run_tool([CC, "intra_main.c", out.name, "-o", "intra_consume"], self.root)
        self.run_tool([self.root / "intra_consume"], self.root)

        bad_obj = self.compile(
            self.root, "local_call.o",
            "__attribute__((noinline)) static int64_t r2f_priv(int64_t x) { return x + 1; }\n"
            "int64_t r2f_outer(int64_t x) { return r2f_priv(x); }\n",
            "-O0",
        )
        with self.assertRaisesRegex(admit.Reject, "unexpected ELF local|unexpected ELF code relocation"):
            admit.elf_symbols(bad_obj)

    def test_cet_marked_object_remains_outside_abi_1(self):
        obj = self.compile(self.root, "base.o",
                           "int64_t scalar_base(int64_t x) { return x ^ 29; }",
                           "-fcf-protection=full")
        self.assertIn(b".note.gnu.property", obj)
        with self.assertRaisesRegex(admit.Reject, "forbidden or unsupported ELF section.*gnu.property"):
            admit.elf_symbols(obj)

    def test_real_cycle_is_detected_even_if_declared_edges_are_omitted(self):
        a = self.compile(self.root, "a.o", """extern int64_t scalar_b(int64_t);
                         int64_t scalar_a(int64_t x) { return scalar_b(x); }""")
        b = self.compile(self.root, "b.o", """extern int64_t scalar_a(int64_t);
                         int64_t scalar_b(int64_t x) { return scalar_a(x); }""")
        declared = plan(module("a.o", {"scalar_a": SCALAR}), module("b.o", {"scalar_b": SCALAR}))
        self.assertEqual(admit.elf_symbols(a), ({"scalar_a"}, {"scalar_b"}))
        self.assertEqual(admit.elf_symbols(b), ({"scalar_b"}, {"scalar_a"}))
        output = self.root / "cycle.a"
        result = self.invoke_cli(self.root, output, declared)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("cycle: a.o -> b.o -> a.o", result.stderr)
        self.assertFalse(output.exists())
        self.assertEqual(list(self.root.glob(".r2f-stage-*")), [])

    def test_reject_startup_unexpected_symbols_and_indirect_relocation(self):
        objects = self.candidates(self.root / "good")
        for stem, pattern, source in (
            ("startup", r"forbidden ELF global symbol: 'main'",
             "int main(void) { return 0; } int64_t scalar_base(int64_t x) { return x; }"),
            ("init", "forbidden .*?init_array",
             '__attribute__((constructor)) static void ordinary_init(void) { __asm__("nop"); }'
             "int64_t scalar_base(int64_t x) { return x; }"),
            ("global", "forbidden .*?data",
             "int64_t scalar_global = 1; int64_t scalar_base(int64_t x) { return x; }"),
            ("weak", "forbidden ELF global",
             "__attribute__((weak)) int64_t scalar_base(int64_t x) { return x; }"),
            ("extra", "exports differ",
             "int64_t scalar_base(int64_t x) { return x; } int64_t scalar_extra(int64_t x) { return x; }"),
            ("duplicate", "duplicate actual ELF export",
             "int64_t scalar_base(int64_t x) { return x; } int64_t scalar_eval(int64_t x) { return x; }"),
            ("outside", "unresolved actual ELF imports",
             "extern int64_t scalar_outside(int64_t);"
             "int64_t scalar_base(int64_t x) { return scalar_outside(x); }"),
            ("address", "unsupported .*?relocation|unexpected ELF code relocation",
             "extern int64_t scalar_middle(int64_t);"
             "int64_t scalar_base(int64_t x) { return x ^ (int64_t)(intptr_t)&scalar_middle; }"),
        ):
            options = ("-O0",) if stem in ("startup", "init") else ()
            sample = self.compile(self.root, stem + ".o", source, *options)
            output = self.root / (stem + ".a")
            with self.subTest(stem=stem), self.assertRaisesRegex(admit.Reject, pattern):
                admit.publish_archive(graph_plan(), objects | {"base.o": sample}, output)
            self.assertFalse(output.exists())

    def test_reject_missing_and_undeclared_import_even_if_provider_exists(self):
        objects = self.candidates(self.root / "graph")
        no_imports = self.compile(self.root, "no_imports.o", "int64_t scalar_eval(int64_t x) { return x; }")
        with self.assertRaisesRegex(admit.Reject, "imports differ"):
            admit.check_objects(graph_plan(), objects | {"facade.o": no_imports})
        underdeclared = graph_plan()
        del underdeclared["modules"][2]["imports"]["scalar_base"]
        with self.assertRaisesRegex(admit.Reject, "imports differ"):
            admit.check_objects(underdeclared, objects)

    def test_refuse_non_regular_plan_candidate_and_wrong_object_set(self):
        folder = self.root / "candidates"
        objects = self.candidates(folder)
        folder.joinpath("base.o").rename(folder / "ordinary.o")
        folder.joinpath("base.o").symlink_to("ordinary.o")
        result = self.invoke_cli(folder, self.root / "unpublished.a", graph_plan())
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "unpublished.a").exists())
        with self.assertRaisesRegex(admit.Reject, "object set differs"):
            admit.check_objects(graph_plan(), objects | {"unlisted.o": objects["base.o"]})

    def test_archive_validator_checks_metadata_index_and_contents(self):
        objects = self.candidates(self.root / "build")
        candidate = graph_plan()
        out = self.root / "ok.a"
        admit.publish_archive(candidate, objects, out)
        good = out.read_bytes()
        for bad, pattern in (
            (b"!<thin>\n" + good[8:], "regular static archive"),
            (good[:24] + b"1" + good[25:], "non-deterministic"),
            (good[:72] + b"\0" * 4 + good[76:], "routes to the wrong member"),
            (good.replace(objects["base.o"], b"Z" + objects["base.o"][1:], 1), "changed archive member"),
        ):
            with self.subTest(pattern=pattern), self.assertRaisesRegex(admit.Reject, pattern):
                admit.check_archive(bad, objects, candidate)


class NativeDriverLimitTests(unittest.TestCase):
    """admit.py and runtime_library.py own the ABI-1 admission profile. The
    native driver cannot import Python, so it pins each value as a literal
    #define; this test is the check that keeps every copy equal."""

    NATIVE = HELPERS.parent / "freak_r2f_native.inc"

    def defines(self):
        text = self.NATIVE.read_text(encoding="utf-8")
        found = {}
        for name, value in re.findall(r"^#define (R2F_[A-Z_]+) (.+?)\s*$", text, re.M):
            literal = re.fullmatch(r'"([^"]*)"', value)
            if literal:
                found[name] = literal.group(1)
                continue
            # Only integer forms such as 32, ((size_t)1u << 20) and
            # ((size_t)128u * 1024u) are pinned here.
            expr = re.sub(r"\(size_t\)|(?<=\d)u\b", "", value)
            if re.fullmatch(r"[\d\s()*<+]+", expr):
                found[name] = eval(expr, {"__builtins__": {}})
        return found

    def test_native_limits_match_python_authority(self):
        sys.path.insert(0, str(HELPERS))
        import runtime_library
        native = self.defines()
        expected = {
            "R2F_TARGET": admit.TARGET,
            "R2F_PLAN_SCHEMA": admit.PLAN_SCHEMA,
            "R2F_RECEIPT_SCHEMA": admit.REPORT_SCHEMA,
            "R2F_MAX_OBJECT": admit.MAX_OBJECT,
            "R2F_MAX_ARCHIVE": admit.MAX_ARCHIVE,
            "R2F_MAX_MODULES": admit.MAX_MODULES,
            "R2F_MAX_SYMBOLS_PER_ROLE": admit.MAX_SYMBOLS_PER_ROLE,
            "R2F_SOURCE_LIMIT": runtime_library.SOURCE_LIMIT,
            "R2F_FACTS_LIMIT": runtime_library.FACTS_LIMIT,
        }
        for name, value in expected.items():
            self.assertEqual(native.get(name), value, name)


if __name__ == "__main__":
    unittest.main()
