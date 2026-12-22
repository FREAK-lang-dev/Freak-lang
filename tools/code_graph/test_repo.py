"""Integration checks for the tracked checkout and its real compiler manifests."""
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

import baseline
import build
from test_baseline import publisher
from frontends import CLI, CRATES, V35
from test_graph import call, content


class RepositoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary, cls.workers = build.build()
        build.refresh(cls.binary, build.ROOT, build.GRAPH, cls.workers)

    def test_full_baseline(self):
        with publisher(build.GRAPH) as (_, item), tempfile.TemporaryDirectory(dir=build.OUTPUT) as tmp:
            graph = Path(tmp) / "graph.txt"
            counts = {}
            start = time.monotonic()
            result = baseline.restore(self.binary, build.ROOT, graph, self.workers, build.refresh, counts)
            self.assertIsNotNone(result)
            self.assertEqual(result[1], 0)
            self.assertEqual(counts["checked"], 0)
            self.assertGreater(counts["reused"], 0)
            self.assertEqual(build.GRAPH.read_bytes(), graph.read_bytes())
            print(f"{item['size_in_bytes']} bytes, {result[0]} files, {counts['reused']} compiler units "
                  f"reused in {time.monotonic() - start:.2f}s excluding network and worker build")

    def test_inventory(self):
        names = subprocess.check_output(["git", "ls-files", "-z", "--", "*.fk"], cwd=build.ROOT)
        tracked = {name for name in names.decode().split("\0") if name
                   and (build.ROOT / name).is_file()
                   and (build.ROOT / name).resolve() == build.ROOT / name}
        coverage = {}
        with build.GRAPH.open(encoding="utf-8") as snapshot:
            for row in snapshot:
                if row.startswith("C|"):
                    _, name, tags = row.rstrip("\n").split("|")
                    self.assertNotIn(name, coverage)
                    coverage[name] = tags
        self.assertEqual(tracked, set(coverage))
        print(f"{len(tracked)} FREAK files, {dict(Counter(coverage.values()))}")
        required = set(V35 + CLI + CRATES)
        for prefix in ("std/", "src/cli/", "examples/v35/", "templates/v35/", "packages/cockpit/",
                       "tests/v35_", "tests/v3_legacy/golden/", "tools/code_graph/"):
            group = {name for name in tracked if name.startswith(prefix)}
            self.assertTrue(group, prefix)
            required.update(group)
        self.assertEqual([], sorted(name for name in required if "v35" not in coverage.get(name, "")))

    def test_cross_file_impact_and_host_headers(self):
        # The host has a task and a global called v4_mir_place_field.
        queries = [
            call("definition", compiler="v35", name="v4_mir_place_field"),
            call("callers", compiler="v35", name="v4_mir_place_field", limit=30),
            call("impact", compiler="v35", path="examples/v35/package-consumer/core/", name="seed"),
            call("impact", compiler="v35", name="parse_program", depth=1),
        ]
        data = "".join(json.dumps(q) + "\n" for q in queries)
        output = subprocess.check_output([self.binary, "serve", build.GRAPH], input=data.encode(), timeout=30)
        definitions, sites, diamond, parser = [content(json.loads(row)) for row in output.splitlines()]
        self.assertIn("pilot v4_mir_place_field", definitions)
        self.assertIn("task v4_mir_place_field", definitions)
        self.assertIn("src/compiler/v4/tests/mir_smoke.fk:", sites)
        self.assertIn("2 examples/v35/package-consumer/src/main.fk:", diamond)
        self.assertIn("2 examples/v35/package-consumer/tests/diamond_test.fk:", diamond)
        self.assertIn("1 src/cli/build.fk:", parser)
        self.assertIn("1 src/compiler/v3/main.fk:", parser)


if __name__ == "__main__":
    unittest.main()
