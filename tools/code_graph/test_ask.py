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

    def set_up(self, *, available=True, running=True, step=None):
        """Run one setup with a fake process. step stands for what happens during a wait."""
        with patch.object(ask, "Popen") as setup, \
             patch.object(ensure.baseline, "tools_available", return_value=available), \
             patch.object(ask.time, "sleep", side_effect=step) as wait:
            setup.return_value.poll.return_value = None if running else 1
            return ask.set_up(), setup, wait

    def test_first_question_waits_for_the_download(self):
        python, setup, wait = self.set_up(step=lambda _: self.graph(self.root))
        self.assertEqual(python, ask.interpreter(ensure.OUTPUT))
        self.assertEqual(setup.call_args.args[0][-2:], [ensure.HERE / "ensure.py", "local"])
        wait.assert_called_once()

    def test_wait_ends_when_setup_compiles_stops_or_takes_too_long(self):
        marker = ensure.OUTPUT / ensure.COMPILING
        python, _, wait = self.set_up(step=lambda _: marker.touch())
        self.assertIsNone(python)
        wait.assert_called_once()
        # A marker left by a killed setup does not stop the next one.
        python, setup, wait = self.set_up(running=False)
        self.assertIsNone(python)
        self.assertFalse(marker.exists())
        setup.assert_called_once()
        wait.assert_called_once()
        with patch.object(ask.time, "monotonic", side_effect=[0, 1, ask.DOWNLOAD_WAIT_SECONDS]):
            python, _, wait = self.set_up()
        self.assertIsNone(python)
        wait.assert_called_once()

    def test_no_wait_without_published_tools(self):
        python, setup, wait = self.set_up(available=False)
        self.assertIsNone(python)
        setup.assert_called_once()
        wait.assert_not_called()

    def test_running_setup_is_joined_not_started_twice(self):
        marker = ensure.OUTPUT / ensure.COMPILING
        with patch.object(ask, "acquire", return_value=False):
            ensure.OUTPUT.mkdir(parents=True)
            marker.touch()
            self.assertIsNone(self.set_up()[0])
            self.assertTrue(marker.exists())  # It belongs to the running setup.
            marker.unlink()
            python, setup, _ = self.set_up(step=lambda _: self.graph(self.root))
        self.assertEqual(python, ask.interpreter(ensure.OUTPUT))
        setup.assert_not_called()

    def test_starts_setup_if_the_other_question_never_did(self):
        waits = [True, False]  # The graph appears during the second wait.
        with patch.object(ask, "acquire", side_effect=[False, True]):
            python, setup, _ = self.set_up(step=lambda _: self.graph(self.root) if waits.pop() else None)
        self.assertEqual(python, ask.interpreter(ensure.OUTPUT))
        setup.assert_called_once()

    def test_text_search_answers_until_the_graph_is_ready(self):
        with patch.object(ask, "set_up", return_value=None):
            lines = self.run_ask("callers", "Ship::repair")
            self.assertIn("being built", lines[0])
            self.assertEqual(lines[1:], ["2 text matches", "src/ship.fk:1:task repair() { }",
                                         "src/ship.fk:2:repair()"])
            lines = self.run_ask("outline", "src/ship.fk")
            self.assertEqual(lines[1:], ["1 text matches", "src/ship.fk:1:task repair() { }"])

    def test_worktree_with_another_indexer_is_not_copied(self):
        self.graph(self.root)
        stamp = self.root / "build/code_graph" / ensure.baseline.INDEXER
        second = self.root.parent / "second"
        self.git("worktree", "add", "-q", str(second))
        self.use(second)
        stamp.write_text("0" * 64)
        self.assertIsNone(ask.ready())
        stamp.write_text(ensure.baseline.indexer_digest() + "\n")
        self.assertIsNotNone(ask.ready())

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
