"""Exercise the shared baseline without network access or GitHub credentials."""
from contextlib import contextmanager
import hashlib
import io
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import baseline
import units


def metadata(data):
    return {"id": 42, "name": baseline.ARTIFACT, "expired": False,
            "size_in_bytes": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
            "workflow_run": {"id": 11, "head_sha": "a" * 40}}


@contextmanager
def publisher(graph):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(graph, "graph.txt")
        for record in (graph.parent / "units").iterdir():
            if record.is_file():
                archive.write(record, f"units/{record.name}")
    data = buffer.getvalue()
    item = metadata(data)
    run = {**item["workflow_run"], "event": "push", "head_branch": "main",
           "path": ".github/workflows/code-graph.yml", "conclusion": "success",
           "head_repository": {"full_name": baseline.REPOSITORY},
           "repository": {"full_name": baseline.REPOSITORY}}

    def api(endpoint, output=None):
        if endpoint == f"workflows/{baseline.WORKFLOW}/runs?branch=main&status=success":
            return {"workflow_runs": [run]}
        if endpoint == "runs/11/artifacts":
            return {"artifacts": [item]}
        if endpoint == "artifacts/42/zip":
            return output.write(data)
        raise AssertionError(endpoint)

    with patch.object(baseline, "api", side_effect=api), \
         patch.object(baseline.shutil, "which", return_value="gh"), \
         patch.dict(os.environ, FREAK_GRAPH_OFFLINE="0", FREAK_GRAPH_ARCHIVE=""):
        yield run, item


class BaselineTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.graph = self.root / "graph.txt"
        self.graph.write_bytes(b"graph-v2|" + b"a" * 64 + b"\nend\n")
        (self.root / "units").mkdir()

    def test_requires_canonical_successful_main_build(self):
        with publisher(self.graph) as (run, item):
            self.assertEqual(item, baseline.latest())
            for key, value in [("event", "pull_request"), ("head_branch", "feature"),
                               ("path", ".github/workflows/other.yml"), ("conclusion", "failure"),
                               ("head_repository", {"full_name": "fork/repo"})]:
                with patch.dict(run, {key: value}), self.assertRaises(RuntimeError):
                    baseline.latest()
            for key, value in [("expired", True), ("name", "old"), ("digest", ""),
                               ("size_in_bytes", baseline.MAX_ARCHIVE_BYTES + 1),
                               ("workflow_run", {"id": 11, "head_sha": "b" * 40})]:
                with patch.dict(item, {key: value}), self.assertRaises(RuntimeError):
                    baseline.latest()

    def test_rejects_non_data_and_links(self):
        link = zipfile.ZipInfo("units/" + "a" * 64)
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for bad in ("../escape", "/absolute", "units/../../escape", "watch.py", "freak-graph", link):
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                archive = Path(tmp) / "baseline.zip"
                with zipfile.ZipFile(archive, "w") as data:
                    data.write(self.graph, "graph.txt")
                    data.writestr(bad, "invalid")
                with self.assertRaises(ValueError):
                    baseline.unpack(archive, metadata(archive.read_bytes()), Path(tmp))
        self.assertFalse((self.root / "escape").exists())

    def test_tools_need_an_exact_archive_for_this_platform_and_indexer(self):
        good = {name: b"tool" for name in baseline.TOOLS}
        good[baseline.INDEXER] = baseline.indexer_digest().encode() + b"\n"

        def fetch(files, digest=None):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                for name, content in files.items():
                    archive.writestr(name, content)
            item = metadata(buffer.getvalue())
            item["digest"] = digest or item["digest"]
            with tempfile.TemporaryDirectory(dir=self.root) as tmp, \
                 patch.object(baseline, "latest", return_value=item) as latest, \
                 patch.object(baseline, "api", side_effect=lambda _, out: out.write(buffer.getvalue())):
                try:
                    baseline.fetch_tools(Path(tmp))
                finally:
                    written = {path.name for path in Path(tmp).iterdir()} - {"tools.zip"}
                latest.assert_called_once_with(baseline.TOOLS_ARTIFACT)
                for name in baseline.BINARIES:
                    self.assertTrue(os.access(Path(tmp) / name, os.X_OK))
                return written

        self.assertEqual(fetch(good), set(baseline.TOOLS))
        missing = {name: data for name, data in good.items() if name != "graph-v4"}
        for bad in (missing, {**good, "../escape": b"x"}, {**good, "watch.py": b"x"},
                    {**good, baseline.INDEXER: b"0" * 64}):
            with self.assertRaises((ValueError, RuntimeError)):
                fetch(bad)
        with self.assertRaises(ValueError):
            fetch(good, digest="sha256:" + "0" * 64)
        for system, expected in ((baseline.TOOLS_PLATFORM, True), (("Darwin", "arm64"), False)):
            with patch.object(baseline, "available", return_value=True), \
                 patch.object(baseline.platform, "system", return_value=system[0]), \
                 patch.object(baseline.platform, "machine", return_value=system[1]):
                self.assertEqual(baseline.tools_available(), expected)
        self.assertFalse((self.root / "escape").exists())

    def test_workflow_publishes_what_checkouts_expect(self):
        workflow = (baseline.HERE.parents[1] / ".github/workflows" / baseline.WORKFLOW).read_text(encoding="utf-8")
        self.assertIn(f"name: {baseline.ARTIFACT}\n", workflow)
        _, tools = workflow.split(f"name: {baseline.TOOLS_ARTIFACT}\n")
        published = [line.split("/")[-1] for line in tools.splitlines() if line.strip().startswith("build/code_graph/")]
        self.assertEqual(sorted(published), sorted(baseline.TOOLS))

    def test_offline_missing_gh_and_warm_build_skip_lookup(self):
        def attempt():
            return baseline.restore(None, self.root, self.graph, {}, None, {})
        with patch.object(baseline, "latest") as lookup:
            with patch.dict(os.environ, FREAK_GRAPH_OFFLINE="0"), patch("shutil.which", return_value="gh"):
                self.assertIsNone(attempt())
                self.graph.unlink()
                with patch.dict(os.environ, FREAK_GRAPH_OFFLINE="1"):
                    self.assertIsNone(attempt())
            with patch("shutil.which", return_value=None):
                self.assertIsNone(attempt())
            lookup.assert_not_called()

    def test_failed_checks_leave_no_snapshot(self):
        dest = self.root / "fresh"
        dest.mkdir()
        with publisher(self.graph) as (_, item):
            item["digest"] = "sha256:" + "0" * 64
            self.assertIsNone(baseline.restore(None, self.root, dest / "graph.txt", {}, None, {}))
            self.assertEqual([], list(dest.iterdir()))

    def test_supplied_archive_still_needs_the_github_digest(self):
        dest = self.root / "fresh"
        dest.mkdir()
        fake = self.root / "untrusted.zip"
        with publisher(self.graph) as (_, item), patch.dict(os.environ, FREAK_GRAPH_ARCHIVE=str(fake)):
            fake.write_bytes(b"x" * item["size_in_bytes"])
            self.assertIsNone(baseline.restore(None, self.root, dest / "graph.txt", {}, None, {}))
            self.assertEqual([], list(dest.iterdir()))

    def test_runtime_fragment_invalidates_both_worker_keys(self):
        import frontends

        includes = frontends.runtime_includes()
        self.assertIn("freak_v35_json.inc", {path.name for path in includes})
        self.assertIn("freak_amalgamation.inc", {path.name for path in includes})
        binary = self.root / "worker"
        binary.write_bytes(b"native")
        fragment = self.root / "freak_v35_json.inc"
        with patch.object(frontends, "runtime_includes", return_value=(fragment,)), \
             patch.object(frontends.v35_seed, "build_tool", return_value=binary) as native:
            keys = []
            for version in (b"before", b"after"):
                fragment.write_bytes(version)
                frontends.compile_tool("clang", self.root / "entry.fk", "worker", "same")
                self.assertIn(fragment, native.call_args.kwargs["key_files"])
                keys.append(units.worker_key(binary))
            self.assertNotEqual(*keys)

    def test_portable_key_requires_matching_local_executable(self):
        binary = self.root / "worker"
        portable = b"x" * 32
        for native in (b"host-one", b"host-two"):
            binary.write_bytes(native)
            self.assertEqual(units.worker_key(binary), hashlib.sha256(native).digest())
            binary.with_suffix(".identity").write_text(
                f"{hashlib.sha256(native).hexdigest()} {portable.hex()}\n")
            self.assertEqual(units.worker_key(binary), portable)


if __name__ == "__main__":
    unittest.main()
