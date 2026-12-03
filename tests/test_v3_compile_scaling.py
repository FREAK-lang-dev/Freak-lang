#!/usr/bin/env python3
"""Small harness contract tests; no compiler build or large workload required."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import v3_compile_scaling as scaling


class CompileScalingTests(unittest.TestCase):
    def test_inventory_contains_all_required_scaling_shapes(self) -> None:
        cases = scaling.inventory(scaling.REPO)
        default = scaling.lanes(smoke=False, stage2=True)
        names = {lane.name for lane in default}
        self.assertEqual(len(names), len(default))
        self.assertEqual({lane.case for lane in default}, set(cases))
        for n in (128, 512, 1024, 2048):
            flat, nested = (cases[f'{kind}-{n}'] for kind in ('flat', 'nested'))
            for case in (flat, nested):
                self.assertEqual(case.units, n)
                self.assertEqual(case.expected, f'{n * (n - 1) // 2}\n'.encode())
                self.assertEqual(case.files[case.entry].count(b'pilot moved_'), n)
                self.assertIn(f'{case.name}-check', names)
            self.assertEqual(nested.files[nested.entry].count(b'    {\n'), n // 16)
        for opt in (0, 2, 3):
            for route in ('text', 'irbuilder'):
                self.assertIn(f'tasks-128-{route}-O{opt}', names)
        self.assertIn('self-host-c', names)
        self.assertNotIn('self-host-c', {lane.name for lane in scaling.lanes(smoke=False, stage2=False)})

    def test_fixture_snapshot_includes_manifests_and_utf8_bytes(self) -> None:
        case = scaling.package_case()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = scaling.snapshot(case, root)
            self.assertEqual(len(files), 5)
            self.assertEqual(sum(row['source'] for row in files), 3)
            for row in files:
                content = (root / row['path']).read_bytes()
                self.assertEqual(content, case.files[row['path']])
                self.assertEqual(row['bytes'], len(content))
                self.assertEqual(row['sha256'], hashlib.sha256(content).hexdigest())

    def test_timing_retains_children_without_double_counting(self) -> None:
        report = {'schema': 'freak-timings/1', 'command': 'check', 'outcome': 'ok', 'total_ns': 39, 'phases': [
            {'name': 'Parsing', 'depth': 0, 'ns': 30},
            {'name': 'Binding', 'depth': 1, 'ns': 14},
            {'name': 'Parsing', 'depth': 0, 'ns': 4},
            {'name': 'Type checking', 'depth': 0, 'ns': 5},
        ]}
        encoded = b'log\n' + json.dumps(report, separators=(',', ':')).encode() + b'\n'
        self.assertEqual(scaling.parse_timing(encoded, 'check'), report)
        self.assertEqual(scaling.phase_totals(report), {'Parsing': 34, 'Type checking': 5})
        self.assertIsNone(scaling.parse_timing(b'timings unavailable', 'self-host-c'))
        with self.assertRaises(ValueError):
            scaling.parse_timing(encoded * 2, 'check')
        with self.assertRaises(ValueError):
            scaling.parse_timing(encoded, 'irbuilder')

    def test_native_fallback_is_not_counted_as_an_irbuilder_success(self) -> None:
        native = b'\n  irbuilder: irbuilder\n'
        text = b'\n  irbuilder: text (--llvm-text)\n'
        self.assertEqual(scaling.observe_route(native, 'irbuilder'), 'irbuilder: irbuilder')
        self.assertEqual(scaling.observe_route(text, 'text'), 'irbuilder: text (--llvm-text)')
        for failure in (b'', text, native + text, b'  irbuilder: text (IRBuilder not linked)\n'):
            with self.assertRaises(ValueError):
                scaling.observe_route(failure, 'irbuilder')

    def test_failed_correctness_sample_does_not_enter_medians(self) -> None:
        baseline = {'lane': 'example', 'error': None, 'wall_ns': 1_000_000, 'peak_rss_kib': 2048,
                    'source_bytes': 120, 'user_cpu_seconds': 0.001, 'system_cpu_seconds': 0,
                    'cpu_seconds': 0.001, 'timing': None}
        summary = scaling.summarize([baseline, dict(baseline, error='wrong output', wall_ns=10_000_000_000)])
        self.assertEqual(summary['example']['wall_ns']['median'], 1_000_000)
        self.assertIn('| example | 1/2 | 1.0 [1.0, 1.0]', scaling.render_summary(summary))
        self.assertEqual(summary['example']['top_level_phase_ns'], {})

    @unittest.skipUnless(sys.platform == 'linux' and Path('/usr/bin/timeout').is_file(), 'requires Linux/GNU timeout')
    def test_sample_deadline_is_reported_by_timeout_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            row = scaling.measured([sys.executable, '-c', 'import time; time.sleep(20)'],
                                   root, root, {}, '/usr/bin/timeout', 1)
            self.assertEqual(row['exit_code'], 124)
            self.assertGreaterEqual(row['wall_ns'], 1_000_000_000)

    @unittest.skipUnless(sys.platform == 'linux' and Path('/usr/bin/timeout').is_file(), 'requires Linux/GNU timeout')
    def test_collect_wait4_metrics_exit_and_separate_logs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            command = [sys.executable, '-c', 'import sys; print("out"); print("err",file=sys.stderr); sys.exit(7)']
            row = scaling.measured(command, root, root, {}, '/usr/bin/timeout', 10)
            self.assertEqual(row['exit_code'], 7)
            self.assertGreater(row['wall_ns'], 0)
            self.assertGreater(row['peak_rss_kib'], 0)
            self.assertEqual(row['cpu_seconds'], row['user_cpu_seconds'] + row['system_cpu_seconds'])
            self.assertEqual((root / 'compile.stdout').read_bytes(), b'out\n')
            self.assertEqual((root / 'compile.stderr').read_bytes(), b'err\n')


if __name__ == '__main__':
    unittest.main()
