#!/usr/bin/env python3
"""End-to-end JSON-RPC contracts for freak-lsp, the Maverick language server.

Usage:
    python tests/v4_lsp_server.py [path/to/freak-lsp] [--compiler path/to/freak]

Without a server path it is built first with src/compiler/v4/tools/build_lsp.py.
With --compiler, `freak check` diagnostics are exercised too.
With --launcher, exercise `freak lsp` in the installed layout.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URI = "file:///workspace/lsp_demo.fk"
# Allow for cold launcher startup on CI. The version probe does no project analysis.
LAUNCHER_VERSION_TIMEOUT_SECONDS = 15

SOURCE = """shape Pilot {
    name: word
    power: int
}

task greet(who: word) -> word {
    give back "hi " + who
}

task main() -> int {
    pilot callsign = greet("Takeru")
    give back 0
}
"""

DOCS_URI = "file:///workspace/lsp_docs.fk"
# Doc comments (bible 13.1) show in hover: `---` above a shape, a task and
# an attributed task (attribute on its own line or inline); a parameter never
# shows its task's docs.
DOCS_SOURCE = """--- A pilot of the squadron.
shape Pilot {
    --- The callsign.
    name: word
}

---- banner
--- Says hi.
---
--- Twice, if asked.
task greet(who: word) -> word {
    give back "hi " + who
}

--- Old and tired.
@deprecated
task old() -> int {
    give back 1
}

--- Inline and retired.
@deprecated task relic(age: int) -> int {
    give back age
}

--- Spelled out at length.
@deprecated(
    "Retired early."
)
task elder() -> int {
    give back 2
}

--- Closed on its own line.
@deprecated(
    "Retired late."
) task tail() -> int {
    give back 5
}

--- Launched on its own line.
launch
task hoisted() -> int {
    give back 6
}

--- Scoped and attributed.
@deprecated
launch(package)
task fenced() -> int {
    give back 7
}

--- Joined attributes.
@deprecated(
    "one"
) @protagonist(
    "two"
)
task joined() -> int {
    give back 8
}

--- Paren in a string.
@deprecated("(") task pinch() -> int { give back 9 }
task beyond() -> int { give back 10 }

--- Closing paren in a string.
@deprecated(")")
task closer() -> int {
    give back 11
}

--- A crate of cargo.
shape Crate<T> {
    --- What is inside.
    cargo: T
}

--- A gauge.
shape Gauge {
    --- The upper bound.
    max: int
}

--- A dial.
shape Dial {
    --- The dial's top mark.
    max: word
}

--- A hook table.
shape Hook {
    --- Fires the hook.
    fire: extern [C] task() -> int
}

task pull(hook: Hook) -> int {
    give back hook.fire()
}

--- A left box.
shape a::Box {
    --- The left value.
    value: int
}

--- A right box.
shape b::Box {
    --- The right value.
    value: word
}

--- A latch.
shape Latch {
    --- The latch count.
    value: int
}

impl Latch {
    --- Reads the latch aloud.
    task value(self) -> word {
        give back "latched"
    }

    task count(self) -> int {
        give back self.value
    }

    task merge(self, other: Gauge) -> int {
        give back other.max
    }
}

task stow<'a>(lend 'a pilot: Pilot) -> int {
    pilot kept = Crate<lend 'a Pilot> { cargo: lend pilot }
    give back 0
}

--- Arguments lead the line.
@deprecated(
    "stale") task lead() -> int {
    give back 12
}

--- Belongs to first only.
@deprecated task first() -> int { give back 3 }
task second() -> int { give back 4 }

task main() -> int {
    pilot p = Pilot { name: "Takeru" }
    pilot callsign = greet(p.name)
    pilot box = Crate<int> { cargo: 7 }
    pilot gauge = Gauge { max: 3 }
    pilot held = Crate<lend Pilot> { cargo: lend p }
    if true {
        pilot p = p.name
        say p
    }
    pilot read_dial = |gauge: Dial| { say gauge.max }
    pilot reset_dial = |gauge: Gauge| {
        pilot gauge = Dial { max: "top" }
        say gauge.max
    }
    pilot right = b::Box { value: "b" }
    pilot latch = Latch { value: 1 }
    pilot label_box = |value: int| {
        pilot left = b::Box { value: "c" }
        say value
    }
    pilot ring = || {
        pilot gauge = Dial { max: "ring" }
        say gauge.max
    }
    pilot nested = |gauge: Dial| {
        pilot inner = || { say gauge.max + "!" }
    }
    pilot show = |n: int| {
        pilot gauge = Dial { max: "show" }
        say gauge.max
    }
    pilot crew = [Pilot { name: "Sumika" }]
    for each mate in crew {
        say mate.name
    }
    pilot loose = Crate { cargo: 9 }
    pilot typed: Crate<word> = Crate { cargo: "x" }
    say latch.value()
    give back old() + relic(1) + elder() + first() + second() + tail() + hoisted() + fenced() + joined() + pinch() + beyond() + closer() + lead() + box.cargo + gauge.max
}
"""


class Client:
    def __init__(self, command: list[str], env: dict | None = None) -> None:
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env=env)
        self.next_id = 1
        self.notifications: list[dict] = []
        self.stderr = b""
        threading.Thread(target=self._drain_stderr, daemon=True).start()

    def _drain_stderr(self) -> None:
        self.stderr = self.proc.stderr.read()

    def send(self, payload: dict) -> None:
        self.send_many([payload])

    def send_many(self, payloads: list[dict]) -> None:
        frames = []
        for payload in payloads:
            body = json.dumps(payload).encode("utf-8")
            frames.append(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.proc.stdin.write(b"".join(frames))
        self.proc.stdin.flush()

    def read(self) -> dict:
        length = None
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise AssertionError(f"server closed stdout; stderr={self.stderr!r}")
            if line in (b"\r\n", b"\n"):
                break
            name, _, value = line.decode("ascii").partition(":")
            if name.strip().lower() == "content-length":
                length = int(value.strip())
        assert length is not None, "missing Content-Length"
        return json.loads(self.proc.stdout.read(length).decode("utf-8"))

    def request(self, method: str, params: dict | None = None) -> dict:
        msg_id = self.next_id
        self.next_id += 1
        payload = {"jsonrpc": "2.0", "id": msg_id, "method": method}
        if params is not None:
            payload["params"] = params
        self.send(payload)
        while True:
            message = self.read()
            if message.get("id") == msg_id and "method" not in message:
                return message
            self.notifications.append(message)

    def notify(self, method: str, params: dict | None = None) -> None:
        payload = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self.send(payload)

    def wait_notification(self, method: str) -> dict:
        for index, message in enumerate(self.notifications):
            if message.get("method") == method:
                return self.notifications.pop(index)
        while True:
            message = self.read()
            if message.get("method") == method:
                return message
            self.notifications.append(message)


def position_of(text: str, needle: str, occurrence: int = 0, delta: int = 0) -> dict:
    index = -1
    for _ in range(occurrence + 1):
        index = text.index(needle, index + 1)
    index += delta
    line = text.count("\n", 0, index)
    line_start = text.rfind("\n", 0, index) + 1
    column = len(text[line_start:index].encode("utf-16-le")) // 2
    return {"line": line, "character": column}


def run_signature_help(server: Path) -> None:
    client = Client([str(server)])
    init = client.request("initialize", {
        "capabilities": {}, "initializationOptions": {"compilerDiagnostics": False},
    })
    check(init["result"]["capabilities"]["signatureHelpProvider"]["triggerCharacters"] == ["(", ","],
          "signature help triggers when entering call arguments")
    client.notify("initialized", {})
    doc = {"uri": URI}
    source = """task label(lend name: word, rank: int) -> word { give back name.clone() }
task sum(first: int, second: int) -> int { give back first + second }
task ready() -> bool { give back true }
task both(open: bool, confirmed: bool) -> bool { give back open and confirmed }

task main() -> int {
    pilot callsign = "Ta,keru"
    say label(lend callsign, sum(1, 2))
    say label(rank: 3, name: lend callsign)
    say both(1 < 2, ready())
    say both(ready() , true)
    say ready()
    say sum(1, 2) |> sum(3)
    pilot calculate = |x: int| => sum(x, 2)
    pilot sum = |value: int| => value
    say sum(4)
    give back 0
}
"""
    client.notify("textDocument/didOpen", {
        "textDocument": {**doc, "languageId": "freak", "version": 1, "text": source},
    })

    def signature(needle: str, delta: int = 0, occurrence: int = 0) -> dict | None:
        position = position_of(source, needle, occurrence=occurrence, delta=delta)
        return client.request("textDocument/signatureHelp", {"textDocument": doc, "position": position})["result"]

    try:
        result = signature("label(lend callsign", delta=len("label("))
        expected = {
            "label": "task label(lend name: word, rank: int) -> word",
            "parameters": [{"label": "lend name: word"}, {"label": "rank: int"}],
        }
        check(result == {"activeSignature": 0, "activeParameter": 0, "signatures": [expected]},
              "signature help reports typed parameters, borrow mode and return type", result)
        check(signature("sum(1, 2)", delta=len("sum(1, "))["activeParameter"] == 1,
              "the innermost active call owns its argument hints")
        outer = signature("sum(1, 2)", delta=len("sum(1, 2)"))
        check(outer["activeParameter"] == 1 and outer["signatures"] == [expected],
              "closing a nested call restores the enclosing hint", outer)
        check(signature("label(rank: 3", delta=len("label(rank: "))["activeParameter"] == 1,
              "named arguments select the declared parameter even in a different order")
        check(signature("both(1 < 2, ready()", delta=len("both(1 < 2, "))["activeParameter"] == 1,
              "a less-than comparison does not hide the next argument")
        check(signature("both(ready() , true)", delta=len("both("))["activeParameter"] == 0,
              "a nested callee name still belongs to the enclosing arguments")
        check(signature("both(ready() , true)", delta=len("both(ready()"))["activeParameter"] == 0,
              "trailing space after an inner call restores the enclosing hint")
        check(signature("|> sum(3)", delta=len("|> sum("))["activeParameter"] == 1,
              "a pipe reserves the first positional parameter even with a call on its left")
        check(signature("=> sum(x, 2)", delta=len("=> sum(x, ")) is None,
              "calls inside unpublished closure MIR conservatively omit signature help")
        zero = signature("say ready()", delta=len("say ready("))
        check(zero["signatures"] == [{"label": "task ready() -> bool", "parameters": []}]
              and "activeParameter" not in zero, "parameterless tasks have no active parameter", zero)
        check(signature("say label") is None and signature("name.clone()", delta=len("name.clone(")) is None,
              "positions outside arguments and unsupported method calls have no hint")
        check(signature("say ready()", delta=len("say ready()")) is None,
              "cursor after a closed call hides its hint")
        check(signature("say sum(4)", delta=len("say sum(")) is None,
              "a closure shadowing a task never gets the task's signature")
    finally:
        close(client)


def check(condition: bool, label: str, detail: object = "") -> None:
    if not condition:
        raise AssertionError(f"{label}: {detail}")
    print(f"ok - {label}")


def run(server: Path) -> None:
    client = Client([str(server)])
    doc = {"uri": URI}

    early = client.request("textDocument/hover", {"textDocument": doc, "position": {"line": 0, "character": 0}})
    check(early.get("error", {}).get("code") == -32002, "requests before initialize are refused", early)

    init = client.request("initialize", {
        "processId": None, "rootUri": None, "capabilities": {},
        "initializationOptions": {"compilerDiagnostics": False, "maverickDiagnostics": True},
    })
    caps = init["result"]["capabilities"]
    check(caps["hoverProvider"] and caps["definitionProvider"] and caps["documentSymbolProvider"],
          "initialize advertises hover, definition and symbols", caps)
    check(caps["textDocumentSync"]["change"] == 1, "full document sync", caps)
    check(init["result"]["serverInfo"]["name"] == "freak-lsp", "serverInfo names freak-lsp")
    client.notify("initialized", {})

    client.notify("textDocument/didOpen", {"textDocument": {**doc, "languageId": "freak", "version": 1, "text": SOURCE}})
    published = client.wait_notification("textDocument/publishDiagnostics")["params"]
    check(published["uri"] == URI, "didOpen publishes diagnostics for the document", published)
    check(published["version"] == 1, "didOpen attaches the editor version", published)
    check(published["diagnostics"] == [], "valid program has no diagnostics", published["diagnostics"])

    hover = client.request("textDocument/hover", {"textDocument": doc, "position": position_of(SOURCE, "greet", 1, 1)})
    value = (hover.get("result") or {}).get("contents", {}).get("value", "")
    check("greet" in value and "Task" in value, "hover on a call shows the task", hover)

    docs_doc = {"uri": DOCS_URI}
    client.notify("textDocument/didOpen", {"textDocument": {**docs_doc, "languageId": "freak", "version": 1, "text": DOCS_SOURCE}})
    client.wait_notification("textDocument/publishDiagnostics")

    def hover_text(needle: str, occurrence: int) -> str:
        reply = client.request("textDocument/hover", {"textDocument": docs_doc, "position": position_of(DOCS_SOURCE, needle, occurrence, 1)})
        return (reply.get("result") or {}).get("contents", {}).get("value", "")

    value = hover_text("greet", 1)
    check("Says hi.\n\nTwice, if asked." in value and "banner" not in value,
          "hover on a call shows the task's --- doc comment", value)
    value = hover_text("old", 1)
    check("Old and tired." in value, "hover docs skip attribute lines", value)
    value = hover_text("relic", 1)
    check("Inline and retired." in value, "hover docs skip an inline attribute", value)
    value = hover_text("elder", 1)
    check("Spelled out at length." in value, "hover docs skip a multi-line attribute", value)
    value = hover_text("tail", 1)
    check("Closed on its own line." in value, "hover docs skip a multi-line attribute that ends on the declaration's line", value)
    value = hover_text("hoisted", 1)
    check("Launched on its own line." in value, "hover docs skip a launch line", value)
    value = hover_text("fenced", 1)
    check("Scoped and attributed." in value, "hover docs skip attribute and launch(package) lines", value)
    value = hover_text("joined", 1)
    check("Joined attributes." in value, "hover docs skip joined multi-line attributes", value)
    value = hover_text("beyond", 1)
    check("Paren in a string." not in value, "a ( inside an attribute string does not swallow the next item", value)
    value = hover_text("pinch", 1)
    check("Paren in a string." in value, "an attribute string holding ( keeps its item's docs", value)
    value = hover_text("closer", 1)
    check("Closing paren in a string." in value, "a ) inside an attribute string keeps the docs", value)
    value = hover_text("lead()", 1)
    check("Arguments lead the line." in value, "hover docs skip an attribute whose last argument shares the declaration's line", value)
    value = hover_text("second", 1)
    check("Belongs to first only." not in value, "an attributed one-line item above does not lend its docs", value)
    value = hover_text("first", 1)
    check("Belongs to first only." in value, "a one-line attributed item keeps its docs", value)
    value = hover_text("age", 0)
    check("Inline and retired." not in value, "a parameter of an attributed task does not show its docs", value)
    value = hover_text("Pilot", 1)
    check("A pilot of the squadron." in value and "The callsign." not in value,
          "hover on a shape shows its doc comment, not its fields'", value)
    value = hover_text("who", 1)
    check("Says hi." not in value, "hover on a parameter does not show its task's docs", value)
    value = hover_text("name", 0)
    check("ShapeField" in value and "word" in value and "The callsign." in value,
          "hover on a field declaration shows its type and docs", value)
    value = hover_text("name", 1)
    check("ShapeField" in value and "The callsign." in value, "hover on a shape literal key shows the field's docs", value)
    value = hover_text(".name", 0)
    check("ShapeField" in value and "The callsign." in value and "A pilot of" not in value,
          "hover on a field access shows the field's docs", value)
    value = hover_text(".cargo", 0)
    check("```freak\nint\n```" in value and "What is inside." in value,
          "hover on a generic field access shows the instantiated type and docs", value)
    value = hover_text("cargo: 7", 0)
    check("```freak\nint\n```" in value and "What is inside." in value,
          "hover on a generic literal key shows the instantiated type", value)
    value = hover_text(".max\n}", 0)
    check("ShapeField" in value and "The upper bound." in value, "hover on a keyword-named field access shows its docs", value)
    value = hover_text("max: 3", 0)
    check("ShapeField" in value and "The upper bound." in value, "hover on a keyword-named literal key shows its docs", value)
    value = hover_text("cargo: lend p }", 0)
    check("lend Pilot" in value and "lendPilot" not in value,
          "a multi-word generic argument keeps its spaces in the field type", value)
    value = hover_text("cargo: lend pilot", 0)
    check("lend 'a Pilot" in value, "a lifetime in a generic argument keeps its spaces in the field type", value)
    value = hover_text(".name", 1)
    check("ShapeField" in value and "The callsign." in value,
          "a shadowing initializer reads the field of the outer binding", value)
    value = hover_text(".max }", 0)
    check("The dial's top mark." in value and "```freak\nword\n```" in value,
          "a typed closure parameter shadows an outer local for field hover", value)
    value = hover_text("max\n    }\n    pilot right", 0)
    check("The upper bound." not in value,
          "a closure-local rebinding hides the parameter's field docs", value)
    reply = client.request("textDocument/definition", {"textDocument": docs_doc, "position": position_of(DOCS_SOURCE, "max\n    }\n    pilot right", 0, 1)})
    targets = reply.get("result") or []
    if isinstance(targets, dict):
        targets = [targets]
    gauge_max_line = DOCS_SOURCE[:DOCS_SOURCE.index("    max: int")].count("\n")
    check(all(target.get("range", target.get("targetRange", {})).get("start", {}).get("line") != gauge_max_line for target in targets),
          "a closure-local rebinding keeps definition off the parameter's field", targets)
    value = hover_text("value: \"b\"", 0)
    check("ShapeField" in value and "The right value." in value and "```freak\nword\n```" in value,
          "a key in a qualified shape literal resolves the qualified shape", value)
    value = hover_text("value()", 0)
    check("ShapeField" not in value and "The latch count." not in value,
          "a method call is not taken for a same-named data field", value)
    value = hover_text(".value\n    }", 0)
    check("ShapeField" in value and "The latch count." in value, "a field read through self shows its docs", value)
    value = hover_text(".max\n    }\n}", 0)
    check("ShapeField" in value and "The upper bound." in value, "a field read through a method parameter shows its docs", value)
    value = hover_text("value: \"c\"", 0)
    check("ShapeField" in value and "The right value." in value,
          "a literal key wins over a same-named closure parameter", value)
    value = hover_text("max\n    }\n    pilot nested", 0)
    check("The upper bound." not in value,
          "a closure-local rebinding hides an outer task local's field docs", value)
    value = hover_text("max + \"!\"", 0)
    check("The dial's top mark." in value and "```freak\nword\n```" in value,
          "an enclosing closure's parameter decides a field read in a nested closure", value)
    value = hover_text("max\n    }\n    pilot crew", 0)
    check("The upper bound." not in value,
          "a typed closure's local rebinding hides an outer task local's field docs", value)
    value = hover_text(".name\n    }", 0)
    check("ShapeField" in value and "The callsign." in value, "a field read through a for each binding shows its docs", value)
    value = hover_text("cargo: 9", 0)
    check("```freak\nint\n```" in value and "What is inside." in value,
          "an inferred generic literal key shows the inferred type", value)
    value = hover_text("cargo: \"x\"", 0)
    check("```freak\nword\n```" in value and "What is inside." in value,
          "a generic literal typed by its binding shows that type", value)
    value = hover_text(".fire()", 0)
    check("ShapeField" in value and "Fires the hook." in value, "hover on an invoked callable field shows its docs", value)

    definition = client.request("textDocument/definition", {"textDocument": doc, "position": position_of(SOURCE, "greet", 1, 1)})
    target = definition.get("result") or {}
    check(target.get("uri") == URI and target["range"]["start"]["line"] == 5,
          "go-to-definition jumps to the task declaration", definition)

    symbols = client.request("textDocument/documentSymbol", {"textDocument": doc})["result"]
    names = {symbol["name"]: symbol for symbol in symbols}
    check({"Pilot", "greet", "main"} <= set(names), "document symbols list shapes and tasks", symbols)
    check(names["Pilot"]["kind"] == 23 and names["greet"]["kind"] == 12, "symbol kinds map to Struct/Function", names)
    check(names["greet"]["selectionRange"]["start"] == {"line": 5, "character": 5},
          "selection range points at the symbol name", names["greet"])

    completion = client.request("textDocument/completion", {"textDocument": doc, "position": position_of(SOURCE, "give back 0")})
    labels = {item["label"] for item in completion["result"]["items"]}
    check({"greet", "Pilot", "pilot", "word"} <= labels, "completion offers declarations, keywords and types", sorted(labels))

    broken = SOURCE.replace("give back 0", 'give back "zero"')
    client.notify("textDocument/didChange", {"textDocument": {**doc, "version": 2}, "contentChanges": [{"text": broken}]})
    published = client.wait_notification("textDocument/publishDiagnostics")["params"]
    check(published["version"] == 2 and published["diagnostics"] and published["diagnostics"][0]["severity"] == 1,
          "didChange re-checks live and reports the type error", published)
    first = published["diagnostics"][0]
    check(first["source"] == "maverick" and first["message"], "diagnostics carry source and message", first)

    def change(version: int, text: str) -> dict:
        return {
            "jsonrpc": "2.0", "method": "textDocument/didChange",
            "params": {"textDocument": {**doc, "version": version}, "contentChanges": [{"text": text}]},
        }

    unicode_text = 'task main() -> word {\n    pilot s = "ねこ"; pilot x = 1\n    give back s\n}\n'
    client.send_many([change(version, unicode_text) for version in range(3, 6)])
    cleared = client.wait_notification("textDocument/publishDiagnostics")["params"]
    check(cleared["version"] == 3 and cleared["diagnostics"] == [],
          "the first edit clears visible Maverick diagnostics before the debounce", cleared)
    latest = client.wait_notification("textDocument/publishDiagnostics")["params"]
    check(latest["version"] == 5 and latest["diagnostics"] == [],
          "later edits do not send repeat clear notifications", latest)
    hover = client.request("textDocument/hover", {"textDocument": doc, "position": {"line": 1, "character": 21}})
    check("result" in hover, "hover after multi-byte text answers without error", hover)

    unknown = client.request("freak/doesNotExist", {})
    check(unknown.get("error", {}).get("code") == -32601, "unknown requests get MethodNotFound", unknown)

    newest = SOURCE.replace("greet", "greet_latest")
    client.send_many([change(6, broken), change(7, broken), change(8, newest), change(7, broken)])
    symbols = client.request("textDocument/documentSymbol", {"textDocument": doc})["result"]
    check("greet_latest" in {item["name"] for item in symbols},
          "editor requests see the latest text during debounce", symbols)
    published = client.wait_notification("textDocument/publishDiagnostics")["params"]
    check(published["version"] == 8 and published["diagnostics"] == [],
          "rapid changes publish only the newest version and reject late older edits", published)

    client.send_many([change(9, broken), {
        "jsonrpc": "2.0", "method": "textDocument/didClose", "params": {"textDocument": doc},
    }])
    closed = client.wait_notification("textDocument/publishDiagnostics")["params"]
    check(closed["version"] == 9 and closed["diagnostics"] == [],
          "didClose clears diagnostics and discards queued analysis", closed)

    client.notify("textDocument/didOpen", {"textDocument": {**doc, "languageId": "freak", "version": 1, "text": SOURCE}})
    client.wait_notification("textDocument/publishDiagnostics")
    started = time.monotonic()
    for version in range(2, 52):
        edited = SOURCE.replace("Takeru", "Takeru" + str(version))
        client.notify("textDocument/didChange", {"textDocument": {**doc, "version": version}, "contentChanges": [{"text": edited}]})
        client.wait_notification("textDocument/publishDiagnostics")
        client.request("textDocument/hover", {"textDocument": doc, "position": position_of(edited, "greet", 1, 1)})
    elapsed = time.monotonic() - started
    check(elapsed < 30, "50 edit+hover rounds stay responsive", f"{elapsed:.2f}s")

    shutdown = client.request("shutdown")
    check("result" in shutdown and shutdown["result"] is None, "shutdown answers null", shutdown)
    client.notify("exit")
    code = client.proc.wait(timeout=10)
    check(code == 0, "exit after shutdown returns 0", code)


def run_member_completion(server: Path) -> None:
    options = {"compilerDiagnostics": False}
    for preview in (False, True):
        client = initialized(server, {**options, "languageVersion": "v4"} if preview else options)
        doc = {"uri": URI}
        fixture = """shape Jet { speed: int }
shape KeywordField {
    max: int
    index: int
}

impl Jet {
    task fly(self) -> int { give back self.speed }
    task create() -> int { give back 0 }
    task peek(lend self) -> int { give back self.speed }
    task replace(lend mut self, value: int) -> void { self.speed = value }
}

doctrine Reader {
    task read(self) -> int
}

impl Reader for Jet {
    task read(self) -> int { give back self.speed }
}

task call_sign(name: word, rank: int) -> word { give back name }

task dynamic_reader(value: dyn Reader) -> void {
    DYNAMIC
}

task generic_reader<T: Reader>(value: T) -> void {
    BOUND
}

task borrowed_dynamic_reader(lend value: dyn Reader) -> void {
    LOANED
}

task members(param: Jet, lend shared: Jet) -> void {
    pilot jet = Jet { speed: 10 }
    fixed pilot fixed_jet = Jet { speed: 10 }
    pilot callsign: word = "Takeru"
    pilot callsign_view = lend callsign
    pilot keyword_field = KeywordField { max: 1, index: 0 }
    pilot mut items: List<int> = [1, 2]
    pilot items_view = lend items
    fixed pilot fixed_items: List<int> = [3]
    pilot calls: Map<int, word> = Map::new()
    pilot seen: Set<int> = Set::new()
    pilot unrelated = 0
    SUBJECT
}
"""

        def complete(expression: str, version: int, cursor: int | None = None,
                     target: str = "SUBJECT") -> dict:
            source = fixture.replace(target, expression)
            for other in ("SUBJECT", "DYNAMIC", "BOUND", "LOANED"):
                source = source.replace(other, "say 0")
            if version == 1:
                client.notify("textDocument/didOpen", {
                    "textDocument": {**doc, "languageId": "freak", "version": version, "text": source},
                })
            else:
                client.notify("textDocument/didChange", {
                    "textDocument": {**doc, "version": version}, "contentChanges": [{"text": source}],
                })
            position = position_of(source, expression, delta=len(expression) if cursor is None else cursor)
            result = client.request("textDocument/completion", {"textDocument": doc, "position": position})["result"]
            items = result["items"] if isinstance(result, dict) else result
            return {item["label"]: item for item in items}

        try:
            shape = complete("jet.", 1)
            expected_members = {"fly", "speed"} | ({"replace", "read", "peek"} if preview else set())
            check(set(shape) == expected_members and shape["speed"]["detail"] == "int",
                  "incomplete shape member access offers only instance methods and typed fields", shape)
            check(shape["speed"]["kind"] == 5 and shape["fly"]["kind"] == 2,
                  "shape fields and methods carry LSP kinds", shape)

            word = complete("callsign.st", 2)
            check(set(word) == {"starts_with"} and "word.starts_with(word) -> bool" in word["starts_with"]["detail"],
                  "partial word completion filters by prefix and keeps the compiler signature", word)

            members = complete("items.", 3)
            check(set(members) == ({"get", "length", "push"} if preview else {"contains", "join", "length", "push"}),
                  "list completion matches the requested language generation", members)
            check("push" not in complete("fixed_items.", 4), "fixed list omits the mutating method")
            check(not complete("missing.", 5), "unknown receivers omit unrelated suggestions")
            scoped = complete("say unrelated", 6)
            preview_only = {"alias", "doctrine", "dyn", "route", "variant", "uint", "tiny", "float", "float32", "char", "never"}
            check(set(scoped) & preview_only == (preview_only if preview else set()) and "unrelated" in scoped,
                  "scope completion keeps locals and gates preview declarations and types", scoped)
            check("big" not in scoped, "unfinished arbitrary precision is hidden in both modes", scoped)
            literal = complete('"Takeru".', 7)
            check("length" in literal, "word literals offer the same string methods as bindings", literal)
            check(set(complete("param.", 8)) == set(shape), "parameter receivers use their declared type")
            map_members = complete("calls.", 9)
            check(set(map_members) == ({"get", "length", "remove", "set"} if preview else set()),
                  "V4 Map members are distinct from Set and hidden in V3.5 mode", map_members)
            set_members = complete("seen.", 10)
            check(set(set_members) == ({"add", "contains", "length", "remove"} if preview else set()),
                  "V4 Set members are distinct from Map and hidden in V3.5 mode", set_members)
            named = complete('say call_sign("Takeru", 2)', 11, cursor=len('say call_sign("Takeru", '))
            check(("rank:" in named) == preview, "named argument completion requires V4 mode", named)
            if preview:
                check(members["get"]["detail"].endswith("(V4 preview)"),
                      "preview-only completion is labeled", members["get"])
            fixed = complete("fixed_jet.", 12)
            shared = complete("shared.", 13)
            check(set(fixed) == expected_members - {"replace"},
                  "immutable owned receivers omit mutable methods", fixed)
            check(set(shared) == ({"speed", "peek"} if preview else {"speed"}),
                  "shared receivers omit consuming and mutable methods", shared)
            for version, target in ((14, "DYNAMIC"), (15, "BOUND")):
                modes = complete("value.", version, target=target)
                check(set(modes) == ({"read"} if preview else set()),
                      "dyn and bound methods require the V4 preview", modes)
            word = complete("callsign.", 16)
            check(set(word) & {"bytes", "slice", "clone", "replace", "split", "trim"} ==
                  ({"bytes", "slice", "clone"} if preview else {"clone", "replace", "split", "trim"}),
                  "member completion distinguishes shipping word operations from V4 operations", word)
            check(not complete("-- callsign.st", 17), "comments omit code completion")
            check(set(complete('say "🚀"; callsign.st', 18)) == {"starts_with"},
                  "member prefixes after non-BMP text use the correct UTF-16 position")
            check(not complete("callsign_view.", 19), "stored word loans do not offer owned word intrinsics")
            keyword_field = {"max"} if preview else set()
            check(set(complete("keyword_field.ma", 20)) == keyword_field, "keyword fields require Maverick")
            check(set(complete("keyword_field.max", 21)) == keyword_field, "fully typed keyword fields stay receiver-scoped")
            check(set(complete("keyword_field.in", 22)) == {"index"}, "keyword prefixes still filter receiver members")
            check(not complete("value.", 23, target="LOANED"), "borrowed dyn receivers omit consuming doctrine methods")
            if preview:
                check(set(complete("items_view.", 24)) == {"get", "length"}, "borrowed lists retain supported read methods")
                closure = 'pilot value = "outer"; pilot inspect = |value: Jet| { say value. }'
                cursor = closure.index("value.") + len("value.")
                found = complete(closure, 25, cursor=cursor)
                check(set(found) == expected_members,
                      "typed closure parameters shadow outer receiver bindings", found)
                shadowed = 'pilot inspect = |value: Jet| { pilot value = "inner"; say value. }'
                cursor = shadowed.index("value.") + len("value.")
                check(not complete(shadowed, 26, cursor=cursor), "unpublished closure locals do not fall back to parameter types")
                closure_list = 'pilot append = |values: List<int>| { values. }'
                cursor = closure_list.index("values.") + len("values.")
                check(set(complete(closure_list, 27, cursor=cursor)) == {"get", "length", "push"},
                      "owned closure parameters offer mutating collection methods")
        finally:
            close(client)


# Allow for cold compiler startup on CI. Increase only if these single-file checks outgrow the budget.
SHIPPING_CHECK_TIMEOUT_SECONDS = 30


def run_shipping_member_acceptance(compiler: Path) -> None:
    # Check that the shipping compiler accepts the V3.5-only suggestions.
    source = '''task main() -> int {
    pilot callsign: word = "Takeru"
    pilot copied = callsign.clone()
    pilot trimmed = callsign.trim()
    pilot words = trimmed.split(",")
    pilot changed = callsign.replace("a", "o")
    pilot items: List<int> = [1, 2]
    pilot match = items.contains(2)
    pilot joined = items.join(",")
    give back 0
}
'''
    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / "shipping_members.fk"
        path.write_text(source, encoding="utf-8")
        command = [str(compiler.resolve()), "check", str(path)]
        accepted = subprocess.run(command, capture_output=True, text=True, timeout=SHIPPING_CHECK_TIMEOUT_SECONDS)
        check(accepted.returncode == 0, "shipping-only member suggestions compile", accepted.stdout + accepted.stderr)
        path.write_text(source.replace("callsign.trim()", "callsign.bytes()"), encoding="utf-8")
        rejected = subprocess.run(command, capture_output=True, text=True, timeout=SHIPPING_CHECK_TIMEOUT_SECONDS)
        check(rejected.returncode != 0 and "method 'bytes'" in rejected.stdout + rejected.stderr,
              "shipping compiler rejects the preview-only word.bytes suggestion", rejected.stdout + rejected.stderr)


def initialized(server: Path, options: dict, env: dict | None = None) -> Client:
    client = Client([str(server)], env)
    client.request("initialize", {"processId": None, "capabilities": {}, "initializationOptions": options})
    client.notify("initialized", {})
    return client


def close(client: Client) -> None:
    client.request("shutdown")
    client.notify("exit")
    client.proc.wait(timeout=10)


def run_multi_document_diagnostics(server: Path) -> None:
    client = initialized(server, {"compilerDiagnostics": False, "maverickDiagnostics": True})
    other_uri = "file:///workspace/other.fk"
    for uri in (URI, other_uri):
        client.notify("textDocument/didOpen", {
            "textDocument": {"uri": uri, "languageId": "freak", "version": 1, "text": SOURCE},
        })
        client.wait_notification("textDocument/publishDiagnostics")

    finished = threading.Event()

    def edit_other_document() -> None:
        try:
            for version in range(2, 22):
                client.notify("textDocument/didChange", {
                    "textDocument": {"uri": other_uri, "version": version},
                    "contentChanges": [{"text": SOURCE + f"-- edit {version}\n"}],
                })
                time.sleep(0.03)
        finally:
            finished.set()

    client.notify("textDocument/didChange", {
        "textDocument": {"uri": URI, "version": 2},
        "contentChanges": [{"text": SOURCE.replace("give back 0", 'give back "zero"')}],
    })
    editor = threading.Thread(target=edit_other_document, daemon=True)
    editor.start()
    while True:
        published = client.wait_notification("textDocument/publishDiagnostics")["params"]
        if published["uri"] == URI:
            break
    check(published["version"] == 2 and published["diagnostics"] and not finished.is_set(),
          "editing another buffer does not defer a settled document's diagnostics", published)
    editor.join()
    close(client)


def run_worker_recycling(server: Path) -> None:
    # A 1 MB budget replaces the analysis worker after every message, so each
    # answer below comes from a worker rebuilt by replaying initialize/didOpen.
    env = {**os.environ, "FREAK_LSP_WORKER_MB": "1"}
    client = initialized(server, {"compilerDiagnostics": False, "maverickDiagnostics": True}, env)
    doc = {"uri": URI}
    client.notify("textDocument/didOpen", {"textDocument": {**doc, "languageId": "freak", "version": 1, "text": SOURCE}})
    client.wait_notification("textDocument/publishDiagnostics")
    for version in range(2, 6):
        edited = SOURCE.replace("Takeru", "Sumika" * version)
        client.notify("textDocument/didChange", {"textDocument": {**doc, "version": version}, "contentChanges": [{"text": edited}]})
        published = client.wait_notification("textDocument/publishDiagnostics")["params"]
        check(published["version"] == version, f"worker replacement preserves diagnostic version {version}", published)
        hover = client.request("textDocument/hover", {"textDocument": doc, "position": position_of(edited, "greet", 1, 1)})
        check("greet" in ((hover.get("result") or {}).get("contents", {}).get("value", "")),
              f"hover survives worker replacement (edit {version})", hover)
    symbols = client.request("textDocument/documentSymbol", {"textDocument": doc})["result"]
    check({"Pilot", "greet", "main"} <= {item["name"] for item in symbols}, "replayed worker keeps the latest text", symbols)
    client.request("shutdown")
    client.notify("exit")
    check(client.proc.wait(timeout=10) == 0, "supervisor exits cleanly after recycling")

    if sys.platform != "win32":
        import signal
        client = initialized(server, {"compilerDiagnostics": False})
        client.notify("textDocument/didOpen", {"textDocument": {**doc, "languageId": "freak", "version": 1, "text": SOURCE}})
        client.wait_notification("textDocument/publishDiagnostics")
        client.request("textDocument/documentSymbol", {"textDocument": doc})
        def find_worker(previous: int = 0) -> int:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                children = subprocess.run(
                    ["pgrep", "-P", str(client.proc.pid)], capture_output=True, text=True,
                ).stdout.split()
                for pid in map(int, children):
                    if pid != previous:
                        return pid
                time.sleep(0.02)
            raise AssertionError("supervisor did not start a replacement worker")

        worker = find_worker()
        for attempt in range(3):
            os.kill(worker, signal.SIGKILL)
            crashed = client.request("textDocument/documentSymbol", {"textDocument": doc})
            check(crashed.get("error", {}).get("code") == -32603,
                  f"worker crash {attempt + 1} turns the request into an error", crashed)
            worker = find_worker(worker)
        again = client.request("textDocument/documentSymbol", {"textDocument": doc})
        check(again.get("result") == [], "the request after repeated crashes uses an empty worker", again)
        edited = SOURCE.replace("greet", "recovered_greet")
        client.notify("textDocument/didChange", {
            "textDocument": {**doc, "version": 2}, "contentChanges": [{"text": edited}],
        })
        again = client.request("textDocument/documentSymbol", {"textDocument": doc})
        check("recovered_greet" in {item["name"] for item in again["result"]},
              "the next full edit restores an open document after skipped replay", again)
        client.notify("textDocument/didChange", {
            "textDocument": {**doc, "version": 3}, "contentChanges": [{
                "range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 0}},
                "text": "partial",
            }],
        })
        again = client.request("textDocument/documentSymbol", {"textDocument": doc})
        check("recovered_greet" in {item["name"] for item in again["result"]},
              "invalid partial edits do not replace the full document", again)
        close(client)


def run_compiler_checks(server: Path, compiler: Path) -> None:
    bad = 'task main() {\n    pilot x: int = "nope"\n    say undefined_thing\n}\n'
    with tempfile.TemporaryDirectory(prefix="freak lsp ") as folder:
        path = Path(folder) / "bad file.fk"
        path.write_text(bad, encoding="utf-8")
        uri = path.resolve().as_uri()
        client = initialized(server, {"compilerPath": str(compiler)})
        client.notify("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": "freak", "version": 1, "text": bad}})
        found = client.wait_notification("textDocument/publishDiagnostics")["params"]["diagnostics"]
        messages = [item["message"] for item in found]
        check(len(found) == 2 and all(item["source"] == "freak check" for item in found),
              "didOpen runs freak check on the saved file (path with spaces)", found)
        check(messages[1] == "unknown binding 'undefined_thing'", "checker messages drop the (line N) suffix", messages)
        check(found[1]["range"]["start"] == {"line": 2, "character": 4}, "checker range underlines the statement", found[1])

        fixed = bad.replace("    say undefined_thing\n", "")
        client.notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": 2}, "contentChanges": [{"text": fixed}]})
        cleared = client.wait_notification("textDocument/publishDiagnostics")["params"]
        check(cleared["version"] == 2 and cleared["diagnostics"] == [],
              "an unsaved edit clears obsolete shipping compiler errors", cleared)
        check(path.read_text(encoding="utf-8") == bad, "the language server preserves the saved source")
        client.notify("textDocument/didSave", {"textDocument": {"uri": uri}})
        stale_save = client.wait_notification("textDocument/publishDiagnostics")["params"]
        check(stale_save["version"] == 2 and stale_save["diagnostics"] == [],
              "the shipping compiler report requires matching disk and editor contents", stale_save)

        path.write_bytes(fixed.replace("\n", "\r\n").encode())
        client.notify("textDocument/didSave", {"textDocument": {"uri": uri}})
        published = client.wait_notification("textDocument/publishDiagnostics")["params"]
        check(published["version"] == 2 and len(published["diagnostics"]) == 1,
              "didSave checks matching CRLF disk contents", published)

        syntax_error = 'task main() {\n    say "😀"; pilot done = 1\n}\n'
        path.write_text(syntax_error, encoding="utf-8")
        client.notify("textDocument/didChange", {
            "textDocument": {"uri": uri, "version": 3}, "contentChanges": [{"text": syntax_error}],
        })
        client.wait_notification("textDocument/publishDiagnostics")
        client.notify("textDocument/didSave", {"textDocument": {"uri": uri}})
        found = client.wait_notification("textDocument/publishDiagnostics")["params"]["diagnostics"]
        suggestion = found[0]["message"].partition("\nhelp: ")[2] if len(found) == 1 else ""
        # Older compilers ask for an identifier. Current V3.5 suggests a specific rename.
        check("identifier" in suggestion or "done_" in suggestion,
              "parser diagnostics include the compiler's suggestion", found)
        check(found[0]["range"] == {"start": {"line": 1, "character": 20}, "end": {"line": 1, "character": 24}},
              "parser diagnostics underline the token after a non-BMP character", found[0])
        close(client)

        # A check for the opened on-disk buffer can finish after a replacement
        # is already queued. Its result should never get to the client.
        client = initialized(server, {"compilerPath": str(compiler)})
        client.send_many([
            {
                "jsonrpc": "2.0", "method": "textDocument/didOpen",
                "params": {"textDocument": {"uri": uri, "languageId": "freak", "version": 1, "text": syntax_error}},
            },
            {
                "jsonrpc": "2.0", "method": "textDocument/didChange",
                "params": {"textDocument": {"uri": uri, "version": 2}, "contentChanges": [{"text": SOURCE}]},
            },
        ])
        published = client.wait_notification("textDocument/publishDiagnostics")["params"]
        check(published["version"] == 2 and published["diagnostics"] == [],
              "a queued edit prevents older in-flight checker results from reaching the client", published)
        close(client)

    client = initialized(server, {"compilerPath": str(Path(tempfile.gettempdir()) / "no-such-freak")})
    client.notify("textDocument/didOpen", {"textDocument": {"uri": URI, "languageId": "freak", "version": 1, "text": SOURCE}})
    logged = client.wait_notification("window/logMessage")["params"]["message"]
    check("not found" in logged, "a missing compiler is reported once in the log", logged)
    close(client)


def run_launcher(launcher: Path) -> None:
    expected = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    command = [str(launcher), "lsp"]
    version = subprocess.check_output(
        [*command, "--version"], text=True, timeout=LAUNCHER_VERSION_TIMEOUT_SECONDS
    ).strip()
    check(version == f"freak-lsp {expected}", "the bundled server reports the release version", version)
    client = Client(command)
    try:
        init = client.request("initialize", {"capabilities": {}})
        check(init["result"]["serverInfo"] == {"name": "freak-lsp", "version": expected},
              "the compiler forwards stdio to its bundled server", init)
        close(client)
    finally:
        if client.proc.poll() is None:
            client.proc.kill()
            client.proc.wait()


def main() -> int:
    args = sys.argv[1:]
    compiler = None
    if "--compiler" in args:
        at = args.index("--compiler")
        compiler = Path(args[at + 1])
        del args[at:at + 2]
    launcher = None
    if "--launcher" in args:
        at = args.index("--launcher")
        launcher = Path(args[at + 1])
        del args[at:at + 2]
    if args:
        server = Path(args[0])
    else:
        subprocess.run([sys.executable, str(ROOT / "src" / "compiler" / "v4" / "tools" / "build_lsp.py")], check=True)
        server = ROOT / "build" / ("freak-lsp.exe" if sys.platform.startswith("win") else "freak-lsp")
    run_member_completion(server)
    run(server)
    run_multi_document_diagnostics(server)
    run_worker_recycling(server)
    run_signature_help(server)
    if compiler is not None:
        run_shipping_member_acceptance(compiler)
        run_compiler_checks(server, compiler)
    if launcher is not None:
        run_launcher(launcher)
    print("freak-lsp contracts passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
