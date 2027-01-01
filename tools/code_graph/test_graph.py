"""Exercise the actual native indexer, shared cache and stdio MCP transport."""
import json
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import baseline
import build
import watch
from test_baseline import publisher


def request(method, params=None, id=1):
    return {"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}}


def call(mode, **args):
    return request("tools/call", {"name": "freak_graph", "arguments": {"mode": mode, **args}})


def content(response):
    return response["result"]["content"][0]["text"]


class LiveClient:
    def __init__(self, launcher):
        self.process = subprocess.Popen([sys.executable, "-u", launcher], cwd=launcher.parent,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True)
        self.replies = queue.Queue()
        self.errors = queue.Queue()
        for pipe, lines in ((self.process.stdout, self.replies), (self.process.stderr, self.errors)):
            threading.Thread(target=self.read, args=(pipe, lines), daemon=True).start()

    @staticmethod
    def read(pipe, lines):
        with pipe:
            for line in pipe:
                lines.put(line)

    def send(self, message):
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()
        return json.loads(self.replies.get(timeout=10))

    def expect(self, message, text):
        deadline = time.monotonic() + 10
        while True:
            result = content(self.send(message))
            if text in result:
                return
            if time.monotonic() >= deadline:
                raise AssertionError(f"Expected {text!r} in {result!r}")
            time.sleep(0.1)

    def close(self):
        if not self.process.stdin.closed:
            self.process.stdin.close()
        try:
            self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise


class GraphTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary, cls.workers = build.build()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=build.OUTPUT)
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.graph = self.repo / "graph.txt"
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        for path, source in {
            "a file.fk": """-- task ghost() { phantom() }
shape Box { value: int }
impl Box {
    task run() {
        say "fake() }"
        if true { compute(1) }
        compute(2)
    }
}
task compute(n: int) -> int { give back n }
run()
""",
            "b.fk": "task compute() { run() }\n",
            "c.py": "class Thing:\n    def work(self, x=make()):\n        self.step()\n",
            "d.inc": "int *load(void) { return fetch(); }\n",
        }.items():
            (self.repo / path).write_text(source, encoding="utf-8")
            subprocess.run(["git", "add", "--", path], cwd=self.repo, check=True)
        (self.repo / "untracked.fk").write_text("task ghost() {}", encoding="utf-8")
        self.assertEqual(self.refresh(), (4, 4))

    def refresh(self):
        return build.refresh(self.binary, self.repo, self.graph, self.workers)

    def send(self, *messages):
        data = "".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in messages)
        result = subprocess.run([self.binary, "serve", self.graph], input=data.encode(),
                                stdout=subprocess.PIPE, timeout=10, check=True)
        return [json.loads(row) for row in result.stdout.splitlines()]

    def test_first_restore_reconciles_working_files(self):
        with publisher(self.graph), tempfile.TemporaryDirectory(dir=self.repo) as tmp:
            graph = Path(tmp) / "graph.txt"
            (self.repo / "a file.fk").write_text("task changed() {}\n")
            (self.repo / "c.py").unlink()
            (self.repo / "added.py").write_text("def added(): pass\n")
            subprocess.run(["git", "add", "added.py"], cwd=self.repo, check=True)
            counts = {}
            self.assertEqual(baseline.restore(self.binary, self.repo, graph, self.workers,
                                              build.refresh, counts), (4, 2))
            # Both front ends check the edited input and reuse the unchanged one.
            self.assertEqual(counts, {"checked": 2, "reused": 2})
            with tempfile.TemporaryDirectory(dir=self.repo) as clean:
                fresh = Path(clean) / "graph.txt"
                build.refresh(self.binary, self.repo, fresh, self.workers)
                self.assertEqual(graph.read_bytes(), fresh.read_bytes())

    def test_protocol(self):
        responses = self.send(
            request("initialize", {"protocolVersion": "2025-06-18"}, id='a"b'),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request("tools/list"), "invalid", [], request("unknown"),
            request("tools/call"), call("find"), call("outline"), call("stats", limit=31),
            call("definition", name="\0"), call("find", name="run", path=42), request("ping", id=0))
        self.assertEqual(responses[0]["id"], 'a"b')
        self.assertEqual(responses[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(responses[1]["result"]["tools"][0]["name"], "freak_graph")
        self.assertEqual([r["error"]["code"] for r in responses[2:-1]],
                         [-32700, -32600, -32601] + [-32602] * 6)
        self.assertEqual(responses[-1], {"jsonrpc": "2.0", "id": 0, "result": {}})

    def test_graph(self):
        results = list(map(content, self.send(
            call("stats"), call("definition", name="compute"),
            call("find", name="omp", path="b.fk"), call("outline", path="a file.fk"),
            call("callers", name="compute", limit=1),
            call("callees", name="run", offset=1, limit=1),
            call("callers", name="run"), call("callers", name="fake"),
            call("definition", name="ghost"), call("callers", name="phantom"),
            call("callees", name="work"), call("callers", name="fetch"))))
        self.assertIn("4 files", results[0])
        self.assertEqual(results[1].splitlines()[1:], ["a file.fk:10 task compute", "b.fk:1 task compute"])
        self.assertEqual(results[2].splitlines()[1:], ["b.fk:1 task compute"])
        self.assertIn("a file.fk:2 shape Box\n  4 task run", results[3])
        self.assertIn("2 declared across repo, next offset 1", results[4])
        self.assertEqual(results[4].splitlines()[1:], ["a file.fk:6 run"])
        self.assertEqual(results[5].splitlines()[1:], ["a file.fk:7 compute"])
        self.assertEqual(results[6].splitlines()[1:], ["a file.fk:11 <root>", "b.fk:1 compute"])
        for empty in results[7:10]:
            self.assertTrue(empty.startswith("0 matches"))
        self.assertEqual(results[10].splitlines()[1:], ["c.py:3 step"])
        defaults, = self.send(call("callers", name="make"))
        self.assertIn("c.py:2 <root>", content(defaults))
        self.assertIn("d.inc:1 load", results[11])

    def add_sources(self, files):
        for path, text in files.items():
            source = self.repo / path
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(text, encoding="utf-8")
            subprocess.run(["git", "add", "--", path], cwd=self.repo, check=True)
        self.refresh()

    def test_checked_calls_and_impact(self):
        self.add_sources({"flow.fk": """task leaf() { left() }
task left() { leaf(); leaf() }
task right() { leaf() }
task caller() { left(); right() }
task main() { caller() }
""", "other.fk": "task leaf() {}\ntask unrelated() { leaf() }\n"})
        for compiler in ("v35", "v4"):
            key = dict(compiler=compiler, path="flow.fk", name="leaf")
            with self.subTest(compiler=compiler):
                ambiguous, direct, all_rows, page = map(content, self.send(
                    call("impact", compiler=compiler, name="leaf"),
                    call("callers", **key), call("impact", **key),
                    call("impact", **key, depth=2, offset=1, limit=1)))
                self.assertIn("targets, narrow", ambiguous)
                self.assertEqual(direct.splitlines()[1:], ["flow.fk:2 left"] * 2 + ["flow.fk:3 right"])
                self.assertEqual(all_rows.splitlines()[1:], [
                    "1 flow.fk:2 left", "1 flow.fk:3 right", "2 flow.fk:4 caller", "3 flow.fk:5 main"])
                self.assertTrue(page.startswith("3 impact"))
                self.assertIn("next offset 2", page)
                self.assertEqual(page.splitlines()[1:], ["1 flow.fk:3 right"])

    def test_v35_receiver_pipe_interpolation_and_summon(self):
        self.add_sources({"ship.fk": """shape Ship { hp: int }
shape Other { hp: int }
impl Ship {
    task read(self) -> int { give back self.hp }
    task make() -> Ship { give back Ship { hp: 3 } }
}
impl Other { task read(self) -> int { give back 0 } }
task double_it(n: int) -> int { give back n * 2 }
task worker(n: int) -> int { give back n }
task main() {
    pilot ship = Ship::make()
    pilot answer = ship.read() |> double_it
    say "result {double_it(answer)}"
    pilot id = oni::summon("worker", 1)
}
"""})
        methods, calls, impact = map(content, self.send(
            call("callers", compiler="v35", name="Other::read"),
            call("callees", compiler="v35", name="main"),
            call("impact", compiler="v35", name="Ship", path="ship.fk")))
        self.assertTrue(methods.startswith("0 callers"), methods)
        for expected in ("L11 Ship::make ship.fk:5", "L12 Ship::read ship.fk:4", "L12 double_it",
                         "L13 double_it", "L14 worker", "L14 oni::summon <builtin>"):
            self.assertIn(expected, calls)
        self.assertIn("1 ship.fk:5 Ship::make", impact)
        self.assertIn("2 ship.fk:10 main", impact)

    def test_v35_script_loops_checked_result_and_extern(self):
        self.add_sources({"flow.fk": """extern task foreign(n: int) -> int
task step_it(n: int) -> int { give back foreign(n) }
task run() {
    grounded pilot count = step_it(2)
    repeat count times with i { say step_it(i) }
    for each n in 0..=2 { say step_it(n) }
    for (pilot mut j: int = 0; j < count; j += 1) { say step_it(j) }
    repeat while false { say step_it(0) }
    while false { say step_it(0) }
    check result fs::read_checked("no-file") {
        ok(text) -> { say step_it(text.length()) }
        err(error) -> { panic(error) }
    }
}
run()
"""})
        sites, calls, impact = map(content, self.send(
            call("callers", compiler="v35", name="step_it"),
            call("callees", compiler="v35", name="run"),
            call("impact", compiler="v35", name="foreign")))
        self.assertEqual(sites.splitlines()[1:], [f"flow.fk:{i} run" for i in (4, 5, 6, 7, 8, 9, 11)])
        self.assertIn("L10 fs::read_checked <builtin>", calls)
        self.assertIn("L11 word::length <builtin>", calls)
        self.assertEqual(impact.splitlines()[1:], [
            "1 flow.fk:2 step_it", "2 flow.fk:3 run", "3 flow.fk:1 <root>",
            # Both setUp programs call a bare run() that no declaration matches,
            # so no front end accepts them.
            "Not included: 2 by-name matches in files no compiler accepted, first a file.fk:11 run. "
            "List with callers, bare name, no compiler."])

    def test_v4_extern_and_indirect_callback(self):
        self.add_sources({"ffi.fk": """extern [C] {
    task foreign(n: std::ffi::c_int) -> std::ffi::c_int
}
task call(n: std::ffi::c_int) -> std::ffi::c_int { give back foreign(n) }
task invoke(cb: task() -> int) -> int { give back cb() }
"""})
        direct, callback = map(content, self.send(
            call("callees", compiler="v4", name="call"),
            call("callees", compiler="v4", name="invoke")))
        self.assertIn("L4 foreign ffi.fk:2", direct)
        self.assertTrue(callback.startswith("0 callees"), callback)

    def test_v4_generic_and_method(self):
        self.add_sources({"box.fk": """shape Box { value: int }
impl Box {
    task read(self) -> int { give back self.value }
}
task identity<T>(v: T) -> T { give back v }
task show(box: Box) -> int { give back identity(box.read()) }
task qualified(box: Box) -> int { give back Box::read(box) }
"""})
        generic, method = map(content, self.send(
            call("callers", compiler="v4", name="identity"),
            call("callers", compiler="v4", name="Box::read")))
        self.assertIn("box.fk:6 show", generic)
        self.assertEqual(method.splitlines()[1:], ["box.fk:6 show", "box.fk:7 qualified"])

    def test_v4_generic_owner_and_qualified_instance_calls(self):
        self.add_sources({"generic.fk": """shape Box<T> { value: T }
impl Box<T> {
    task read(self) -> T { give back self.value }
    task make(v: T) -> Box<T> { give back Box { value: v } }
}
task direct(box: Box<int>) -> int { give back box.read() }
task qualified(box: Box<int>) -> int { give back Box<int>::read(box) }
task create() -> int { give back direct(Box<int>::make(1)) }
"""})
        impact, factory = map(content, self.send(
            call("impact", compiler="v4", name="Box<T>::read"),
            call("callers", compiler="v4", name="Box<T>::make")))
        self.assertEqual(impact.splitlines()[1:], [
            "1 generic.fk:6 direct", "1 generic.fk:7 qualified", "2 generic.fk:8 create"])
        self.assertIn("generic.fk:8 create", factory)

    def test_v35_local_package_alias_and_invalidation(self):
        self.add_sources({
            "app/hangar.toml": '[project]\nentry="main.fk"\n[dependencies]\nlib={path="../lib"}\n',
            "app/main.fk": "use lib::{value as fetch}\ntask main() { say fetch() }",
            "lib/hangar.toml": '[modules]\napi="api.fk"\n[exports]\nvalue="api::value"\n',
            "lib/api.fk": "task source() -> int { give back 42 }\ntask value() -> int { give back source() }",
        })
        key = dict(compiler="v35", name="source", path="lib/api.fk")
        answer, = self.send(call("impact", **key))
        self.assertEqual(content(answer).splitlines()[1:], ["1 lib/api.fk:2 value", "2 app/main.fk:2 main"])
        (self.repo / "lib/api.fk").write_text("task source() -> int { give back 42 }\n", encoding="utf-8")
        self.refresh()
        results = self.send(call("coverage", path="app/"), call("callees", compiler="v35", name="main"))
        self.assertNotIn("v35", content(results[0]))
        self.assertIn("No compiler target", content(results[1]))

    def test_unchecked_callers_are_reported(self):
        self.add_sources({
            "ship.fk": """shape Ship { hp: int }
impl Ship { task repair(self) -> int { give back self.hp } }
task dock() -> int { give back Ship { hp: 3 }.repair() }
task quiet() {}
""",
            "bad.fk": "task one(s: Ship) { missing(); s.repair() }\ntask two() { dock(); dock() }",
        })
        method, limited, deep, calls, quiet, listed = map(content, self.send(
            call("callers", compiler="v35", name="Ship::repair"),
            call("impact", compiler="v35", name="Ship::repair", depth=1),
            call("impact", compiler="v35", name="Ship::repair", limit=1),
            call("callees", compiler="v35", name="dock"),
            call("callers", compiler="v35", name="quiet"),
            call("callers", name="repair", path="bad.fk")))
        self.assertEqual(method.splitlines()[0], "1 callers v35 ship.fk:2")
        for answer in (method, limited):
            # dock is listed but not expanded, so its own callers do not count.
            self.assertIn("Not included: 1 by-name matches", answer)
        self.assertIn("first bad.fk:1 repair", method)
        self.assertIn("Not included: 3 by-name matches", deep)
        self.assertNotIn("Not included", calls)
        self.assertEqual(quiet, "0 callers v35 ship.fk:4")
        self.assertIn("bad.fk:1 one", listed)

    def test_lexical_generic_calls(self):
        self.add_sources({"generic.fk": """task run(a: int, b: int) {
    missing()
    make<int>(1)
    nest<List<List<int>>>(2)
    std::ffi::size<*Box, [tiny]>()
    if a < b and b > (a) { say "fake<int>(3)" }
    say a < 3
}
"""})
        calls, = self.send(call("callees", name="run", path="generic.fk"))
        self.assertEqual([row.split()[-2:] for row in content(calls).splitlines()[1:]],
                         [["generic.fk:2", "missing"], ["3", "make"], ["4", "nest"], ["5", "size"]])

    def test_deleted_file_under_replaced_directory(self):
        source = self.repo / "pkg/mod.py"
        source.parent.mkdir()
        source.write_text("def gone(): pass\n", encoding="utf-8")
        subprocess.run(["git", "add", "pkg/mod.py"], cwd=self.repo, check=True)
        source.unlink()
        source.parent.rmdir()
        source.parent.write_text("", encoding="utf-8")
        self.assertIsNone(watch.stamp(source))
        self.refresh()

    def test_rejected_programs_and_argument_errors(self):
        self.add_sources({"bad.fk": "task target() {}\ntask bad() { missing(); target() }"})
        bad, candidates, checked, *errors = self.send(
            call("coverage", path="bad.fk"), call("callers", name="target"),
            call("impact", name="target"), call("impact", name="x", depth=0),
            call("impact", name="x", depth=13), call("impact", name="x", compiler="other"))
        self.assertIn("bad.fk lexical", content(bad))
        self.assertIn("bad.fk:2 bad", content(candidates))
        self.assertIn("No compiler target", content(checked))
        self.assertEqual([r["error"]["code"] for r in errors], [-32602] * 3)

    def test_truncated_snapshot_is_rejected_and_rebuilt(self):
        original = self.graph.read_bytes()
        self.graph.write_bytes(b"".join(original.splitlines(keepends=True)[:2]))
        with self.assertRaises(subprocess.CalledProcessError):
            self.send(call("stats"))
        self.assertEqual(self.refresh(), (4, 4))
        self.assertEqual(self.graph.read_bytes(), original)

    def test_failed_index_preserves_last_snapshot(self):
        original = self.graph.read_bytes()
        (self.repo / "b.fk").write_text("task changed() {}", encoding="utf-8")
        with patch.object(build.adapters, "records", side_effect=ValueError("parse failed")):
            (self.repo / "c.py").write_text("def f(): pass", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "parse failed"):
                self.refresh()
        self.assertEqual(self.graph.read_bytes(), original)

    def test_offline_refresh_before_first_query(self):
        output = self.repo / "build/code_graph"
        # Downloaded tools keep their own stamp, whatever this checkout holds.
        build.install(output, self.binary, self.workers, "f" * 64)
        self.assertEqual((output / "indexer.sha256").read_text(encoding="ascii"), "f" * 64 + "\n")
        self.graph = output / "graph.txt"
        self.refresh()
        (self.repo / "b.fk").write_text("task offline_change() {}\n", encoding="utf-8")
        subprocess.run([sys.executable, output / "watch.py", "--refresh"], check=True, timeout=20)
        answer, = self.send(call("definition", compiler="v35", name="offline_change"))
        self.assertIn("b.fk:1 task offline_change", content(answer))

    def test_live_refresh(self):
        output = self.repo / "build/code_graph"
        build.install(output, self.binary, self.workers)
        self.graph = output / "graph.txt"
        self.refresh()
        # Edit with no client connected. Opening the first connection catches up.
        source = self.repo / "b.fk"
        source.write_text("task leaf() {}\ntask offline() { leaf() }", encoding="utf-8")
        first = LiveClient(output / "watch.py")
        self.addCleanup(first.close)
        self.assertIn("serverInfo", first.send(request("initialize"))["result"])
        query = call("impact", name="leaf", compiler="v35")
        first.expect(query, "1 b.fk:2 offline")
        second = LiveClient(output / "watch.py")
        self.addCleanup(second.close)
        second.expect(query, "1 b.fk:2 offline")

        offline = self.graph.read_bytes()
        source.write_text("task leaf() {}\ntask saved() { leaf() }", encoding="utf-8")
        for client in (first, second):
            client.expect(query, "1 b.fk:2 saved")

        # Simulate a slower manual build overwriting our snapshot. Repair
        # without requiring another edit, even with live connections.
        older = output / "older.txt"
        older.write_bytes(offline)
        older.replace(self.graph)
        # The watcher may finish the repair before any client sees the old copy.
        for client in (first, second):
            client.expect(query, "1 b.fk:2 saved")

        # An invalid manifest must leave the previous file and both sessions intact.
        previous = self.graph.read_bytes()
        manifest = self.repo / "hangar.toml"
        manifest.write_text("[broken", encoding="utf-8")
        subprocess.run(["git", "add", "hangar.toml"], cwd=self.repo, check=True)
        self.assertIn("refresh failed", first.errors.get(timeout=10))
        self.assertEqual(self.graph.read_bytes(), previous)
        first.expect(query, "1 b.fk:2 saved")
        first.close()
        self.assertEqual(first.process.returncode, 0)
        # Another connected client takes over, including additions and deletions.
        manifest.write_text("", encoding="utf-8")
        source.unlink()
        (self.repo / "added.py").write_text("def added(): pass", encoding="utf-8")
        subprocess.run(["git", "add", "added.py"], cwd=self.repo, check=True)
        second.expect(call("definition", name="added"), "added.py:1 function added")
        second.expect(query, "No compiler target")
        second.expect(call("definition", name="ghost"), "0 matches")

    def test_incremental_refresh(self):
        original = self.graph.read_bytes()
        self.assertEqual(self.refresh(), (4, 0))
        self.assertEqual(self.graph.read_bytes(), original)
        (self.repo / "b.fk").unlink()
        (self.repo / "a file.fk").write_text("task fresh() {}\n", encoding="utf-8")
        self.assertEqual(self.refresh(), (3, 1))
        old, new = self.send(call("callers", name="compute"), call("definition", name="fresh"))
        self.assertTrue(content(old).startswith("0 matches"))
        self.assertIn("a file.fk:1 task fresh", content(new))


if __name__ == "__main__":
    unittest.main()
