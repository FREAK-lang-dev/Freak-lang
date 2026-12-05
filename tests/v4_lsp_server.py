#!/usr/bin/env python3
"""End-to-end JSON-RPC contracts for freak-lsp, the Maverick language server.

Usage:
    python tests/v4_lsp_server.py [path/to/freak-lsp] [--compiler path/to/freak]

Without a server path it is built first with src/compiler/v4/build_lsp.py.
With --compiler, `freak check` diagnostics are exercised too.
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
        body = json.dumps(payload).encode("utf-8")
        self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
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
    check(published["diagnostics"] == [], "valid program has no diagnostics", published["diagnostics"])

    hover = client.request("textDocument/hover", {"textDocument": doc, "position": position_of(SOURCE, "greet", 1, 1)})
    value = (hover.get("result") or {}).get("contents", {}).get("value", "")
    check("greet" in value and "Task" in value, "hover on a call shows the task", hover)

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
    check(len(published["diagnostics"]) >= 1 and published["diagnostics"][0]["severity"] == 1,
          "didChange re-checks live and reports the type error", published)
    first = published["diagnostics"][0]
    check(first["source"] == "maverick" and first["message"], "diagnostics carry source and message", first)

    unicode_text = 'task main() -> word {\n    pilot s = "ねこ"; pilot x = 1\n    give back s\n}\n'
    client.notify("textDocument/didChange", {"textDocument": {**doc, "version": 3}, "contentChanges": [{"text": unicode_text}]})
    client.wait_notification("textDocument/publishDiagnostics")
    hover = client.request("textDocument/hover", {"textDocument": doc, "position": {"line": 1, "character": 21}})
    check("result" in hover, "hover after multi-byte text answers without error", hover)

    unknown = client.request("freak/doesNotExist", {})
    check(unknown.get("error", {}).get("code") == -32601, "unknown requests get MethodNotFound", unknown)

    client.notify("textDocument/didClose", {"textDocument": doc})
    closed = client.wait_notification("textDocument/publishDiagnostics")["params"]
    check(closed["diagnostics"] == [], "didClose clears diagnostics", closed)

    started = time.monotonic()
    for version in range(4, 54):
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


def initialized(server: Path, options: dict, env: dict | None = None) -> Client:
    client = Client([str(server)], env)
    client.request("initialize", {"processId": None, "capabilities": {}, "initializationOptions": options})
    client.notify("initialized", {})
    return client


def close(client: Client) -> None:
    client.request("shutdown")
    client.notify("exit")
    client.proc.wait(timeout=10)


def run_member_completion(server: Path) -> None:
    options = {"compilerDiagnostics": False}
    for preview in (False, True):
        client = initialized(server, {**options, "languageVersion": "v4"} if preview else options)
        doc = {"uri": URI}
        fixture = """shape Jet { speed: int }

impl Jet {
    task fly(self) -> int { give back self.speed }
    task create() -> int { give back 0 }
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

task members(param: Jet, lend shared: Jet) -> void {
    pilot jet = Jet { speed: 10 }
    fixed pilot fixed_jet = Jet { speed: 10 }
    pilot callsign: word = "Takeru"
    pilot mut items: List<int> = [1, 2]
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
            for other in ("SUBJECT", "DYNAMIC", "BOUND"):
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
            expected_members = {"fly", "speed"} | ({"replace", "read"} if preview else set())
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
            for receiver in (fixed, shared):
                check(set(receiver) == expected_members - {"replace"},
                      "immutable and shared receivers omit mutable methods", receiver)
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
        finally:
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
        client.wait_notification("textDocument/publishDiagnostics")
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
        children = subprocess.run(["pgrep", "-P", str(client.proc.pid)], capture_output=True, text=True).stdout.split()
        os.kill(int(children[0]), signal.SIGKILL)
        time.sleep(0.2)
        crashed = client.request("textDocument/documentSymbol", {"textDocument": doc})
        check(crashed.get("error", {}).get("code") == -32603, "a crashed worker turns the request into an error", crashed)
        again = client.request("textDocument/documentSymbol", {"textDocument": doc})
        check(len(again.get("result") or []) >= 3, "the server recovers after a worker crash", again)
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
        path.write_text(fixed, encoding="utf-8")
        client.notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": 2}, "contentChanges": [{"text": fixed}]})
        client.wait_notification("textDocument/publishDiagnostics")
        client.notify("textDocument/didSave", {"textDocument": {"uri": uri}})
        found = client.wait_notification("textDocument/publishDiagnostics")["params"]["diagnostics"]
        check(len(found) == 1, "didSave re-runs freak check", found)
        close(client)

    client = initialized(server, {"compilerPath": str(Path(tempfile.gettempdir()) / "no-such-freak")})
    client.notify("textDocument/didOpen", {"textDocument": {"uri": URI, "languageId": "freak", "version": 1, "text": SOURCE}})
    logged = client.wait_notification("window/logMessage")["params"]["message"]
    check("not found" in logged, "a missing compiler is reported once in the log", logged)
    close(client)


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
        accepted = subprocess.run(command, capture_output=True, text=True, timeout=30)
        check(accepted.returncode == 0, "shipping-only member suggestions compile", accepted.stdout + accepted.stderr)
        path.write_text(source.replace("callsign.trim()", "callsign.bytes()"), encoding="utf-8")
        rejected = subprocess.run(command, capture_output=True, text=True, timeout=30)
        check(rejected.returncode != 0 and "method 'bytes'" in rejected.stdout + rejected.stderr,
              "shipping compiler rejects the preview-only word.bytes suggestion", rejected.stdout + rejected.stderr)


def main() -> int:
    args = sys.argv[1:]
    compiler = None
    if "--compiler" in args:
        at = args.index("--compiler")
        compiler = Path(args[at + 1])
        del args[at:at + 2]
    if args:
        server = Path(args[0])
    else:
        subprocess.run([sys.executable, str(ROOT / "src" / "compiler" / "v4" / "build_lsp.py")], check=True)
        server = ROOT / "build" / ("freak-lsp.exe" if sys.platform.startswith("win") else "freak-lsp")
    run(server)
    run_member_completion(server)
    run_worker_recycling(server)
    if compiler is not None:
        run_compiler_checks(server, compiler)
        run_shipping_member_acceptance(compiler)
    print("freak-lsp contracts passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
