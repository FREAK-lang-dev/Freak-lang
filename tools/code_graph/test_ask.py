"""Command-line query tests. No network, compiler or real graph is used."""
import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import ask
import ensure


class AskTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="graph ask ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "main"
        self.root.mkdir()
        self.git("init", "-q")
        self.write("src/ship.fk", "task repair() { }\nrepair()\n")
        self.write("build/copy.fk", "task repair() { }\n")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "one")
        self.use(self.root)

    def git(self, *command):
        subprocess.run(["git", *command], cwd=self.root, check=True, capture_output=True)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def use(self, root):
        for name, value in (("ROOT", root), ("OUTPUT", root / "build/code_graph")):
            mock = patch.object(ensure, name, value)
            mock.start()
            self.addCleanup(mock.stop)

    def run_ask(self, *arguments):
        out = io.StringIO()
        with patch("sys.argv", ["ask.py", *arguments]), contextlib.redirect_stdout(out):
            self.assertEqual(ask.main(), 0)
        return out.getvalue().splitlines()

    def graph(self, root):
        output = root / "build/code_graph"
        python = ask.interpreter(output)
        python.parent.mkdir(parents=True)
        python.touch()
        (output / "units").mkdir()
        (output / "units/one").write_text("facts")
        (output / "graph.txt").write_text("graph")
        (output / "setup.lock").touch()
        return python

    def test_first_question_downloads_the_published_graph(self):
        def restore():
            self.graph(self.root)
            return True
        with patch.object(ensure, "restore", side_effect=restore), patch.object(ask, "Popen") as build:
            self.assertEqual(ask.download(), ask.interpreter(ensure.OUTPUT))
            # A question that waited for the download uses its result.
            with patch.object(ensure, "restore") as again:
                self.assertEqual(ask.download(), ask.interpreter(ensure.OUTPUT))
                again.assert_not_called()
        build.assert_not_called()

    def test_waits_for_a_download_but_not_for_a_local_build(self):
        with patch.object(ask, "acquire", side_effect=[False, True]), patch.object(ask.time, "sleep") as wait, \
             patch.object(ensure, "restore", return_value=False):
            self.assertIsNone(ask.download())
            wait.assert_called_once()
        (ensure.OUTPUT / "setup.log").touch()
        with patch.object(ask, "acquire", return_value=False), patch.object(ask.time, "sleep") as wait:
            self.assertIsNone(ask.download())
            wait.assert_not_called()

    def test_first_question_builds_in_background_and_searches_text(self):
        with patch.object(ask, "Popen") as build, patch.object(ensure, "restore", return_value=False):
            lines = self.run_ask("callers", "Ship::repair")
        self.assertEqual(build.call_args.args[0][-2:], [ensure.HERE / "ensure.py", "local"])
        self.assertIn("being built", lines[0])
        self.assertEqual(lines[1:], ["2 text matches", "src/ship.fk:1:task repair() { }",
                                     "src/ship.fk:2:repair()"])

    def test_running_build_is_not_started_twice(self):
        ensure.OUTPUT.mkdir(parents=True)
        (ensure.OUTPUT / "setup.log").touch()
        with patch.object(ask, "acquire", return_value=False), patch.object(ask, "Popen") as build:
            lines = self.run_ask("outline", "src/ship.fk")
        build.assert_not_called()
        self.assertEqual(lines[1:], ["1 text matches", "src/ship.fk:1:task repair() { }"])

    def test_text_search_path_is_a_prefix(self):
        search = {"mode": "find", "name": "epai", "limit": 1}
        self.assertEqual(ask.text_search({**search, "path": "src/sh"}).splitlines(),
                         ["2 text matches", "src/ship.fk:1:task repair() { }"])
        self.assertEqual(ask.text_search({**search, "path": "std/"}), "0 text matches")

    def test_worktree_copies_an_existing_graph(self):
        python = self.graph(self.root)
        second = self.root.parent / "second"
        self.git("worktree", "add", "-q", str(second))
        self.use(second)
        self.assertEqual(ask.ready(), python)
        copied = second / "build/code_graph"
        self.assertEqual((copied / "graph.txt").read_text(), "graph")
        self.assertEqual((copied / "units/one").read_text(), "facts")
        self.assertFalse((copied / "venv").exists())
        self.assertFalse((copied / "setup.lock").exists())

    def test_call_modes_default_to_checked_calls_then_names(self):
        with patch.object(ask, "ready", return_value="python"), \
             patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)), \
             patch.object(ensure, "query") as query:
            asked = []

            def reply(_, arguments):
                asked.append(dict(arguments))
                return ask.NO_TARGET + " Check coverage." if "compiler" in arguments else "1 candidate"

            query.side_effect = reply
            self.assertEqual(self.run_ask("callers", "stamp")[1:], ["1 candidate"])
            self.assertEqual([call.get("compiler") for call in asked], ["v35", None])
            asked.clear()
            self.run_ask("callers", "stamp", "--compiler", "v35")
            self.run_ask("definition", "stamp")
            self.assertEqual([call.get("compiler") for call in asked], ["v35", None])


if __name__ == "__main__":
    unittest.main()
