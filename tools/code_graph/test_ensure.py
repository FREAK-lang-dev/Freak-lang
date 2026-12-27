"""First-use tests. All writes and client configuration stay in temporary homes."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import ensure


class SetupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="graph setup ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.output = self.root / "build/code_graph"
        self.output.mkdir(parents=True)
        self.command = [str(self.output / "venv/bin/python"), "-u", str(self.output / "watch.py")]
        self.config = self.root / ".agents/mcp_config.json"
        for mock in (patch.object(ensure, "ROOT", self.root),
                     patch.object(ensure, "OUTPUT", self.output),
                     patch.object(Path, "home", return_value=self.root),
                     patch.object(ensure.shutil, "which", side_effect=lambda name: name)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_graph_built_only_if_missing_or_unusable(self):
        with patch.object(ensure, "prepare", return_value=self.command), \
             patch.object(ensure, "query", return_value="ready") as query, \
             patch.object(ensure, "restore", return_value=False), \
             patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0)
            ensure.ensure_build()
            self.assertIn(ensure.HERE / "build.py", run.call_args.args[0])
            self.assertIn("--download-cache", run.call_args.args[0])
            (self.output / "watch.py").touch()
            (self.output / "graph.txt").touch()
            run.reset_mock()
            self.assertEqual(ensure.ensure_build(), (self.command, "ready"))
            self.assertEqual(run.call_args.args[0][-1], "--refresh")
            query.side_effect = [RuntimeError("damaged"), "rebuilt"]
            self.assertEqual(ensure.ensure_build(), (self.command, "rebuilt"))
            self.assertIn(ensure.HERE / "build.py", run.call_args.args[0])

    def test_published_tools_replace_the_local_build(self):
        with patch.object(ensure, "prepare", return_value=self.command), \
             patch.object(ensure, "query", return_value="ready"), \
             patch.object(ensure.baseline, "tools_available", return_value=True), \
             patch.object(ensure.baseline, "fetch_tools") as fetch, \
             patch.object(subprocess, "run") as run:
            self.assertEqual(ensure.ensure_build(), (self.command, "ready"))
            folder = fetch.call_args.args[0]
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][-2:], ["--prebuilt", str(folder)])
            self.assertFalse(folder.exists())
            # Any failure leaves the local build to do the work.
            fetch.side_effect = RuntimeError("offline")
            run.reset_mock()
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(ensure.ensure_build(), (self.command, "ready"))
            self.assertIn("--download-cache", run.call_args.args[0])
            self.assertFalse((self.output / ensure.COMPILING).exists())
            # A graph that is already here is never replaced.
            (self.output / "graph.txt").touch()
            fetch.reset_mock()
            self.assertFalse(ensure.restore())
            fetch.assert_not_called()

    def test_codex_preserves_existing_entries(self):
        with patch.object(subprocess, "check_output") as listing, patch.object(subprocess, "run") as run:
            listing.return_value = b"[]"
            ensure.register("codex", self.command)
            self.assertEqual(run.call_args.args[0], ["codex", "mcp", "add", "freak_graph", "--", *self.command])
            run.reset_mock()
            for enabled, args in [(True, self.command[1:]), (True, ["elsewhere"]), (False, [])]:
                listing.return_value = json.dumps([dict(name="freak_graph", enabled=enabled,
                                                        transport={"args": args})])
                ensure.register("codex", self.command)
            run.assert_not_called()

    def test_claude_local_only(self):
        with patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 1, b"", b"No MCP server named freak_graph")
            ensure.register("claude", self.command)
            self.assertEqual(run.call_args.args[0], [
                "claude", "mcp", "add", "--transport", "stdio", "--scope", "local", "freak_graph",
                "--", *self.command])
            run.reset_mock()
            run.return_value = subprocess.CompletedProcess([], 0)
            ensure.register("claude", self.command)
            run.assert_called_once()
            run.return_value = subprocess.CompletedProcess([], 1, b"", b"invalid config")
            with self.assertRaises(RuntimeError):
                ensure.register("claude", self.command)

    def test_antigravity_merge_and_repeat(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.config.parent.mkdir()
        original = {"mcpServers": {"other": {"command": "other"}}, "custom": True}
        self.config.write_text(json.dumps(original), encoding="utf-8")
        ensure.register("antigravity", self.command)
        original["mcpServers"]["freak_graph"] = dict(command=self.command[0], args=self.command[1:])
        self.assertEqual(json.loads(self.config.read_bytes()), original)
        before = self.config.read_bytes()
        ensure.register("antigravity", ["another", "checkout"])
        self.assertEqual(self.config.read_bytes(), before)

    def test_antigravity_preserves_global_invalid_and_tracked_settings(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        global_config = self.root / ".gemini/config/mcp_config.json"
        global_config.parent.mkdir(parents=True)
        global_config.write_bytes(b'{"mcpServers":{"freak_graph":{"disabled":true}}}')
        ensure.register("antigravity", self.command)
        self.assertFalse(self.config.exists())
        global_config.unlink()
        self.config.parent.mkdir()
        self.config.write_bytes(b"{broken")
        with self.assertRaises(ValueError):
            ensure.register("antigravity", self.command)
        self.assertEqual(self.config.read_bytes(), b"{broken")
        self.config.write_bytes(b"{}")
        subprocess.run(["git", "add", "-f", ".agents/mcp_config.json"], cwd=self.root, check=True)
        with self.assertRaises(RuntimeError):
            ensure.register("antigravity", self.command)
        self.assertEqual(self.config.read_bytes(), b"{}")


if __name__ == "__main__":
    unittest.main()
