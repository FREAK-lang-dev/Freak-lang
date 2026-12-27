"""Architecture lane A1/A3/A4 guards: no syntax past HIR, freak_hir's source
identity tasks and source forms, HIR method facts, codegen boundary and the
Runtime MIR stage.
Pure Python; no compiler execution."""
import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SPEC = importlib.util.spec_from_file_location("architecture_lane_harness", ROOT / "src/compiler/v4/tools/check_v4.py")
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


class ArchitectureLaneGuards(unittest.TestCase):
    def setUp(self):
        self.ty = guard.read_text(guard.crate_path("freak_ty"))
        self.codegen = guard.read_text(guard.crate_path("freak_codegen"))

    def violations(self, ty=None, codegen=None):
        return guard.architecture_lane_violations(
            self.ty if ty is None else ty,
            self.codegen if codegen is None else codegen,
        )

    def append_task(self, source, body):
        return source + "\ntask v4_arch_lane_probe(tree_id: int) -> int {\n" + body + "\n}\n"

    def test_current_tree_is_clean(self):
        self.assertEqual(self.violations(), [])

    def form_violations(self, hir=None, **sources):
        hir = guard.read_text(guard.crate_path("freak_hir")) if hir is None else hir
        return guard.source_form_violations(hir, sources)

    def test_syntax_reference_in_ty_is_rejected(self):
        for family, reference in (
            ("lexer", "v4_lex_token_value(tree_id, 0)"),
            ("lexer", "v4_lex_stream_revision(tree_id)"),
            ("parser", "v4_parse_stream_id(tree_id)"),
            ("token kind", "v4_tok_ident"),
            ("expansion", "v4_expand_stream_id(tree_id)"),
        ):
            with self.subTest(reference=reference):
                found = self.violations(ty=self.append_task(self.ty, "    give back " + reference))
                name = reference.split("(")[0]
                self.assertTrue(
                    any(v.startswith(f"boundary violation: freak_ty transitional {family} allowlist drift: added={name}") for v in found),
                    found,
                )

    def test_syntax_reference_in_comment_is_ignored(self):
        ty = self.append_task(self.ty, "    -- v4_parse_stream_id(tree_id) is HIR's to read\n    give back 0")
        self.assertEqual(self.violations(ty=ty), [])

    def test_syntax_reference_in_mir_build_is_rejected(self):
        found = self.boundary_violations(
            "freak_mir_build",
            lambda text: self.append_task(text, "    give back v4_lex_token_count(tree_id)"),
        )
        self.assertIn("freak_mir_build transitional lexer allowlist drift: added=v4_lex_token_count", found)

    def test_current_source_forms_are_clean(self):
        sources = {name: guard.read_text(guard.crate_path(name)) for name in ("freak_ty", "freak_mir_build", "freak_editor")}
        self.assertEqual(self.form_violations(**sources), [])

    def test_identity_task_that_stops_wrapping_is_rejected(self):
        hir = guard.read_text(guard.crate_path("freak_hir"))
        body = guard.freak_task_body(hir, "v4_hir_source_tree_stream")
        self.assertIsNotNone(body)
        found = self.form_violations(hir.replace(body, "\n    give back tree_id\n", 1))
        self.assertIn("boundary missing: freak_hir source identity task v4_hir_source_tree_stream no longer wraps v4_expand_parent_tree_stream", found)

    def test_identity_task_with_extra_syntax_read_is_rejected(self):
        hir = guard.read_text(guard.crate_path("freak_hir"))
        header = "task v4_hir_source_tree_file(tree_id: int) -> int {"
        self.assertIn(header, hir)
        found = self.form_violations(hir.replace(header, header + "\n    pilot probe = v4_lex_token_value(0, 0)", 1))
        self.assertTrue(any("v4_hir_source_tree_file reads v4_lex_token_value" in v for v in found), found)

    def test_missing_identity_task_is_rejected(self):
        hir = guard.read_text(guard.crate_path("freak_hir"))
        found = self.form_violations(hir.replace("task v4_hir_source_ready()", "task v4_hir_source_ready_renamed()", 1))
        self.assertIn("boundary missing: freak_hir source identity task v4_hir_source_ready", found)

    def test_literal_source_scan_outside_hir_is_rejected(self):
        for crate in ("freak_ty", "freak_mir_build", "freak_editor"):
            with self.subTest(crate=crate):
                found = self.form_violations(**{crate: self.append_task("", '    give back v4_hir_form_scan_probe(tree_id, "=>")')})
                self.assertEqual(found, [f"boundary violation: {crate} searches source by literal text: v4_hir_form_scan_probe is private to freak_hir"])

    def test_editor_source_reader_in_a_later_stage_is_rejected(self):
        for crate in ("freak_ty", "freak_mir_build"):
            for reader in ("v4_hir_cursor_text", "v4_hir_doc_line_text"):
                with self.subTest(crate=crate, reader=reader):
                    found = self.form_violations(**{crate: self.append_task("", f"    give back {reader}(tree_id, 0)")})
                    self.assertEqual(found, [f"boundary violation: {crate} uses an editor source reader: {reader}"])

    def test_editor_token_read_is_rejected(self):
        found = self.form_violations(freak_editor=self.append_task("", "    give back v4_lex_token_count(tree_id)"))
        self.assertEqual(found, ["boundary violation: freak_editor reads tokens itself: v4_lex_token_count"])

    def test_source_form_guards_run_in_the_boundary_gate(self):
        found = self.boundary_violations(
            "freak_mir_build",
            lambda text: self.append_task(text, "    give back v4_hir_cursor_at(tree_id, 0)"),
        )
        self.assertIn("freak_mir_build uses an editor source reader: v4_hir_cursor_at", found)

    def test_stored_param_reader_rejects_source_forms(self):
        body = guard.freak_task_body(self.ty, "v4_ty_signature_param_mode")
        self.assertIsNotNone(body)
        ty = self.ty.replace(body, body.replace('give back ""', "give back v4_hir_form_param_mode(v4_ty_signature_stream_id(ty_id), 0, 1, 0)", 1), 1)
        self.assertNotEqual(ty, self.ty)
        found = self.violations(ty=ty)
        self.assertIn("v4_ty_signature_param_mode reads task parameters from tokens", found)

    def test_new_codegen_ty_name_lookup_is_rejected(self):
        codegen = self.codegen + "\ntask v4_codegen_llvm_probe(name: word) -> int {\n    give back v4_ty_shape_field_id_for_name(0, 0, name)\n}\n"
        found = self.violations(codegen=codegen)
        self.assertTrue(
            any("TY name lookup allowlist drift: added=v4_ty_shape_field_id_for_name" in v for v in found),
            found,
        )

    def test_method_count_token_walk_is_rejected(self):
        body = guard.freak_task_body(self.ty, "v4_ty_doctrine_method_count")
        self.assertIsNotNone(body)
        ty = self.ty.replace(body, body.replace("give back v4_hir_method_count(", "pilot walked = v4_hir_form_next(0, 0)\n    give back v4_hir_method_count(", 1), 1)
        found = self.violations(ty=ty)
        self.assertTrue(any("v4_ty_doctrine_method_count walks method tokens" in v for v in found), found)

    def test_method_return_rebuilt_from_tokens_is_rejected(self):
        body = guard.freak_task_body(self.ty, "v4_ty_hir_method_return_surface_type")
        self.assertIsNotNone(body)
        ty = self.ty.replace(body, body.replace("give back v4_ty_unknown", "give back v4_ty_type_text(0, 0, 0)", 1), 1)
        found = self.violations(ty=ty)
        self.assertTrue(any("reconstructs a declared type from tokens" in v for v in found), found)

    def test_method_arrow_fallback_must_stay_pinned(self):
        ty = self.ty.replace("task v4_ty_hir_method_arrow_return_fallback(", "task v4_ty_hir_method_arrow_return_fallback_renamed(", 1)
        found = self.violations(ty=ty)
        self.assertTrue(any("method arrow shorthand return fallback is not separately pinned" in v for v in found), found)

    def test_extern_param_reader_without_hir_arm_is_rejected(self):
        body = guard.freak_task_body(self.ty, "v4_ty_signature_param_name")
        self.assertIsNotNone(body)
        arm = "    pilot extern_member = v4_ty_signature_extern_param_member(ty_id, sig_id)\n"
        self.assertIn(arm, body)
        stripped = body.replace(arm, "", 1)
        stripped = "\n".join(line for line in stripped.split("\n") if "v4_hir_extern_param_name" not in line)
        found = self.violations(ty=self.ty.replace(body, stripped, 1))
        self.assertTrue(any("v4_ty_signature_param_name has no HIR extern parameter arm" in v for v in found), found)

    def test_param_reader_token_fallback_is_rejected(self):
        body = guard.freak_task_body(self.ty, "v4_ty_signature_param_mode")
        self.assertIsNotNone(body)
        ty = self.ty.replace(body, body.replace('give back ""', 'give back v4_lex_token_value(v4_ty_signature_stream_id(ty_id), 0)', 1), 1)
        self.assertNotEqual(ty, self.ty)
        found = self.violations(ty=ty)
        self.assertTrue(any("v4_ty_signature_param_mode reads task parameters from tokens" in v for v in found), found)

    def test_restored_nonordinary_param_fallback_task_is_rejected(self):
        ty = self.ty + "\ntask v4_ty_nonordinary_signature_param_count_fallback(ty_id: int, sig_id: int) -> int {\n    give back 0\n}\n"
        found = self.violations(ty=ty)
        self.assertIn("TY still defines a token fallback for task parameters", found)

    def test_extern_param_member_must_check_hir_range(self):
        body = guard.freak_task_body(self.ty, "v4_ty_signature_extern_param_member")
        self.assertIsNotNone(body)
        ty = self.ty.replace(body, body.replace(" or member_id >= v4_hir_extern_member_count(hir_id, hir_item)", "", 1), 1)
        found = self.violations(ty=ty)
        self.assertIn("extern parameter dispatch does not check the HIR member range", found)

    def test_codegen_forbids_syntax_and_hir_access(self):
        forbidden = dict(guard.CRATE_BOUNDARY_FORBIDDEN["freak_codegen"])
        for label in ("lexer access", "parser access", "HIR access", "resolve access", "expansion access"):
            self.assertIn(label, forbidden)
        self.assertNotIn("v4_lex_", self.codegen)
        self.assertNotIn("v4_hir_", self.codegen)


    def boundary_violations(self, crate, mutate, target=None):
        """Run the crate boundary gate with one crate's (or file's) text mutated."""
        target = guard.crate_path(crate) if target is None else target
        original = guard.read_text

        def patched(path):
            text = original(path)
            return mutate(text) if Path(path) == target else text

        guard.read_text = patched
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                guard.check_crate_boundaries()
        except SystemExit:
            return out.getvalue()
        finally:
            guard.read_text = original
        return ""

    def mir_build_type_arg_violations(self, mutate):
        """The readers live in freak_mir_build and freak_hir; the mutation must
        hit exactly one of them."""
        originals = [guard.read_text(guard.crate_path(name)) for name in ("freak_mir_build", "freak_hir")]
        mutated = [mutate(text) for text in originals]
        self.assertLessEqual(sum(a != b for a, b in zip(originals, mutated)), 1)
        self.type_arg_mutation_applied = mutated != originals
        return guard.mir_build_method_type_arg_violations(*mutated)

    def test_method_type_arg_readers_are_clean(self):
        self.assertEqual(self.mir_build_type_arg_violations(lambda text: text), [])

    def test_method_type_arg_token_pairing_is_rejected(self):
        body = guard.freak_task_body(guard.read_text(guard.crate_path("freak_hir")), "v4_hir_call_method_type_arg_open")
        self.assertIsNotNone(body)
        found = self.mir_build_type_arg_violations(
            lambda text: text.replace(body, "\n    pilot next_token = v4_hir_form_next(stream_id, method_token + 1)\n    give back next_token\n", 1)
        )
        self.assertIn("v4_hir_call_method_type_arg_open does not read HIR method type argument facts", found)
        self.assertIn("v4_hir_call_method_type_arg_open reads method type arguments from tokens: v4_hir_form_next", found)

    def test_method_type_arg_text_from_tokens_is_rejected(self):
        found = self.mir_build_type_arg_violations(
            lambda text: text.replace(
                "type_text = v4_hir_form_compact_text(v4_hir_method_type_arg_type_text(v4_mir_build_hir_id, row))",
                "type_text = v4_hir_form_compact_text(v4_ty_type_text(stream_id, method_token, open_token))",
                1,
            )
        )
        self.assertIn("v4_mir_reject_method_type_args reads method type arguments from tokens: v4_ty_type_text", found)

    def test_generic_call_shape_bracket_scan_is_rejected(self):
        found = self.mir_build_type_arg_violations(
            lambda text: text.replace(
                "give back v4_hir_call_method_type_arg_open(stream_id, method_token, open_token) >= 0",
                'give back v4_lex_token_syntax_value(stream_id, method_token + 1) == "<"',
                1,
            )
        )
        self.assertIn("generic instance method call shape does not read HIR method type argument facts", found)

    def test_method_type_args_need_the_lowered_hir_file(self):
        found = self.mir_build_type_arg_violations(
            lambda text: text.replace("v4_hir_source_stream(hir_id) != stream_id", "false", 1)
        )
        self.assertIn("method type argument facts are read without checking the lowered HIR file", found)

    def test_raw_pointer_cast_token_walk_is_rejected(self):
        found = self.mir_build_type_arg_violations(
            lambda text: text.replace(
                "if v4_span_start(v4_hir_method_type_arg_after_close_span(v4_mir_build_hir_id, row)) != open_offset {",
                "if v4_hir_form_next(stream_id, type_close + 1) != open_token {",
                1,
            )
        )
        self.assertIn("raw-pointer cast does not read HIR method type argument facts: v4_hir_method_type_arg_after_close_span", found)
        self.assertIn("raw-pointer cast reads its type argument list from tokens: type_close + 1", found)

    def test_raw_pointer_cast_text_from_tokens_is_rejected(self):
        found = self.mir_build_type_arg_violations(
            lambda text: text.replace(
                "v4_hir_form_compact_text(v4_hir_method_type_arg_type_text(v4_mir_build_hir_id, row))\n        target_pointee = v4_ty_canonical_type",
                "v4_hir_form_compact_text(v4_ty_type_text(stream_id, type_open + 1, open_token))\n        target_pointee = v4_ty_canonical_type",
                1,
            )
        )
        self.assertIn("raw-pointer cast reads its type argument list from tokens: v4_ty_type_text", found)

    def test_boundary_gate_runs_method_type_arg_guard(self):
        found = self.boundary_violations(
            "freak_hir",
            lambda text: text.replace("give back v4_hir_call_method_type_arg_open(stream_id, method_token, open_token) >= 0", "give back false", 1),
        )
        self.assertIn("generic instance method call shape does not read HIR method type argument facts", found)

    def test_codegen_meiya_call_is_rejected(self):
        found = self.boundary_violations(
            "freak_codegen",
            lambda text: text + "\ntask v4_arch_lane_probe(file_id: int, mir_id: int) -> int {\n    give back v4_borrowck_check_mir(file_id, mir_id)\n}\n",
        )
        self.assertIn("boundary violation: freak_codegen owns Meiya access", found)

    def test_codegen_must_use_runtime_mir_handoff(self):
        found = self.boundary_violations(
            "freak_codegen",
            lambda text: text.replace("error = v4_mir_transform_runtime(file_id, mir_id, borrow_id)", 'error = ""', 1),
        )
        self.assertIn("boundary missing: freak_codegen Runtime MIR handoff", found)

    def test_codegen_cannot_query_analysis_drop_edges(self):
        found = self.boundary_violations(
            "freak_codegen",
            lambda text: text + "\npilot v4_arch_lane_probe = v4_mir_drop_site_edge_true\n",
        )
        self.assertIn("boundary violation: freak_codegen owns analysis drop site access", found)

    def test_codegen_cannot_read_the_analysis_drop_plan(self):
        probes = {
            "analysis drop site access": "v4_mir_drop_site_first(mir_id, 0, 2, 0)",
            "analysis drop local access": "v4_mir_drop_local_flag(mir_id, 0, 0)",
            "analysis drop move access": "v4_mir_drop_rvalue_moved_local(mir_id, 0, 0)",
            "analysis drop row access": "v4_mir_drop_row_next(0)",
            "analysis drop plan access": "v4_mir_drop_plan_ready(mir_id)",
        }
        for label, call in probes.items():
            with self.subTest(label=label):
                found = self.boundary_violations(
                    "freak_codegen",
                    lambda text, call=call: text + f"\ntask v4_arch_lane_probe(mir_id: int) -> int {{\n    say {call}\n    give back 0\n}}\n",
                )
                self.assertIn(f"boundary violation: freak_codegen owns {label}", found)

    def test_codegen_performs_no_ownership_analysis(self):
        probes = {
            "codegen local ownership analysis": "v4_codegen_llvm_word_local_is_owned(mir_id, 0, 0)",
            "codegen rvalue ownership analysis": "v4_codegen_llvm_word_rvalue_is_owned(mir_id, 0, 0)",
        }
        for label, call in probes.items():
            with self.subTest(label=label):
                self.assertNotIn(call.split("(")[0], self.codegen)
                found = self.boundary_violations(
                    "freak_codegen",
                    lambda text, call=call: text + f"\ntask v4_arch_lane_probe(mir_id: int) -> bool {{\n    give back {call}\n}}\n",
                )
                self.assertIn(f"boundary violation: freak_codegen owns {label}", found)

    def test_transform_reads_meiya_only_through_sealed_queries(self):
        self.assertEqual(guard.mir_transform_meiya_query_violations(guard.read_text(guard.crate_path("freak_mir_transform"))), [])
        found = self.boundary_violations(
            "freak_mir_transform",
            lambda text: text + "\ntask v4_arch_lane_probe(borrow_id: int) -> int {\n    give back v4_borrowck_loan_count(borrow_id)\n}\n",
        )
        self.assertIn("boundary violation: freak_mir_transform reads Meiya outside its sealed queries: v4_borrowck_loan_count", found)
        found = self.boundary_violations(
            "freak_mir_transform",
            lambda text: text.replace("v4_borrowck_mention_begin(mir_id, body)", "-- mention begin").replace("v4_borrowck_mention_end()", "-- mention end"),
        )
        self.assertIn("boundary missing: freak_mir_transform no longer reads sealed Meiya query v4_borrowck_mention_begin", found)

    def test_codegen_lowers_runtime_cleanup_lists(self):
        for needle in ("v4_mir_runtime_return_cleanup_first(", "v4_mir_runtime_stmt_cleanup_first(",
                       "v4_mir_runtime_replace_cleanup_first(", "v4_mir_runtime_default_cleanup_first("):
            self.assertIn(needle, self.codegen)
        found = self.boundary_violations(
            "freak_codegen",
            lambda text: text.replace("v4_mir_runtime_return_cleanup_first(", "v4_arch_lane_return_first("),
        )
        self.assertIn("boundary missing: freak_codegen Runtime MIR return cleanup lowering", found)

    def test_codegen_takes_flag_updates_and_global_releases_from_runtime_mir(self):
        needles = {
            "Runtime MIR flag set at stores": "v4_mir_runtime_store_sets_flag(",
            "Runtime MIR flag clear at moves": "v4_mir_runtime_move_clears_flag(",
            "Runtime MIR flag clear at takes": "v4_mir_runtime_take_clears_flag(",
            "Runtime MIR flag clear at cleanup": "v4_mir_runtime_cleanup_clears_flag(",
            "Runtime MIR word global store release": "v4_mir_runtime_store_releases_global(",
            "Runtime MIR word global exit release": "v4_mir_runtime_exit_releases_global(",
            "Runtime MIR loan temporary release": "v4_mir_runtime_lend_releases_operand(",
            "Runtime MIR discard release": "v4_mir_runtime_discard_releases_value(",
            "Runtime MIR projection rest release": "v4_mir_runtime_projection_releases_rest(",
            "Runtime MIR aggregate global store release": "v4_mir_runtime_store_releases_global_leaves(",
            "Runtime MIR aggregate global exit release": "v4_mir_runtime_global_releases_leaves(",
        }
        for label, needle in needles.items():
            with self.subTest(label=label):
                self.assertIn(needle, self.codegen)
                found = self.boundary_violations(
                    "freak_codegen",
                    lambda text, needle=needle: text.replace(needle, "v4_arch_lane_flag_probe("),
                )
                self.assertIn(f"boundary missing: freak_codegen {label}", found)

    def test_transform_llvm_emission_is_rejected(self):
        found = self.boundary_violations(
            "freak_mir_transform",
            lambda text: text + "\ntask v4_arch_lane_probe() -> int {\n    give back v4_codegen_llvm_file_count()\n}\n",
        )
        self.assertIn("boundary violation: freak_mir_transform owns LLVM emission", found)

    def test_transform_syntax_access_is_rejected(self):
        found = self.boundary_violations(
            "freak_mir_transform",
            lambda text: text + "\ntask v4_arch_lane_probe(tree_id: int) -> int {\n    give back v4_parse_stream_id(tree_id)\n}\n",
        )
        self.assertIn("boundary violation: freak_mir_transform owns parser access", found)

    def test_transform_sits_between_meiya_and_codegen(self):
        order = guard.CRATE_ORDER
        self.assertLess(order.index("freak_borrowck"), order.index("freak_mir_transform"))
        self.assertLess(order.index("freak_mir_transform"), order.index("freak_codegen"))
        self.assertNotIn("v4_borrowck_", self.codegen)

    def test_transform_is_a_development_crate_not_a_frozen_bootstrap_source(self):
        frozen = guard.read_text(guard.V4_ROOT / "bootstrap-sources.manifest").splitlines()
        self.assertNotIn("crates/freak_mir_transform/src/lib.fk", frozen)
        self.assertEqual(guard.current_crate_path("crates/freak_codegen_llvm/src/lib.fk"), "airframe/freak_codegen/src/lib.fk")
        self.assertIn("airframe/freak_mir_transform/src/lib.fk", guard.CRATE_SOURCE_PATHS)
        self.assertEqual(self.boundary_violations(None, lambda text: text, guard.V4_ROOT / "bootstrap-sources.manifest"), "")

    def test_frozen_bootstrap_order_drift_is_rejected(self):
        def swap(text):
            lines = text.splitlines(keepends=True)
            lines[0], lines[1] = lines[1], lines[0]
            return "".join(lines)

        found = self.boundary_violations(None, swap, guard.V4_ROOT / "bootstrap-sources.manifest")
        self.assertIn("frozen bootstrap-sources.manifest must stay an ordered subsequence", found)


if __name__ == "__main__":
    unittest.main()
