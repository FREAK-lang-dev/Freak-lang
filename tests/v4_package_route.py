#!/usr/bin/env python3
"""Hangar packages through `freak build|run|check|test --v4` and build_v4.py.

One project depends on a Git package (a local repository; it has a path
dependency inside the same repository), a registry package (a loopback
server) and a path package. The package sources are valid for V3.5 and V4,
so every case runs `freak build` with and without --v4: both must print the
same program output, and both must refuse a missing, stale or altered
hangar.lock, store or entry with the same words. build_v4.py then builds the
project from what Hangar left. No network: Git's https URL is
redirected to the local repository, and the registry is 127.0.0.1.

tests/v4_cli_route.py calls verify(); POSIX only, like that test.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANSI = re.compile(r"\x1b\[[0-9;]*m")
GIT_URL = "https://fixture.invalid/ledger"

# The Git repository: package ledger at its root, package coin in coin/.
GIT_FILES = {
    "hangar.toml": """[project]
name = "ledger"
version = "2.0.0"
kind = "lib"

[modules]
book = "src/book.fk"

[dependencies]
coin = { path = "coin" }

[exports]
Entry = "book::Entry"
balance = "book::balance"
""",
    "src/book.fk": """use coin::{face as face_value}

shape Entry { coins: int }

task helper(n: int) -> int { give back n * face_value() }

task balance(entry: Entry) -> int { give back helper(entry.coins) }
""",
    "coin/hangar.toml": """[project]
name = "coin"
version = "1.1.0"
kind = "lib"

[modules]
mint = "mint.fk"

[exports]
face = "mint::face"
""",
    "coin/mint.fk": "task face() -> int { give back 25 }\n",
}

REGISTRY_FILES = {
    "hangar.toml": """[project]
name = "beacon-kit"
version = "0.1.0"
kind = "lib"

[modules]
signal = "src/signal.fk"

[exports]
beacon_value = "signal::beacon_value"
""",
    "src/signal.fk": """task helper(n: int) -> int { give back n + 2 }

task beacon_value() -> int { give back helper(40) }
""",
}

PATH_FILES = {
    "hangar.toml": """[project]
name = "hull"
version = "0.3.0"
kind = "lib"

[modules]
plates = "plates.fk"

[exports]
plates = "plates::count"
""",
    "plates.fk": "task count() -> int { give back 6 }\n",
}

APP_MANIFEST = f"""[project]
name = "fleet"
version = "0.1.0"
kind = "app"
entry = "src/main.fk"

[modules]
report = "src/report.fk"
tool = "src/tool.fk"

[dependencies]
ledger = {{ git = "{GIT_URL}", rev = "v1" }}
beacon-kit = "^0.1.0"
hull = {{ path = "../hull" }}
"""

APP_FILES = {
    "hangar.toml": APP_MANIFEST,
    "src/main.fk": """use ledger::{balance, Entry}
use beacon_kit as beacon
use hull::{plates}
use self::report::{show}

task helper(n: int) -> int { give back n }

task main() {
    show("balance", balance(Entry { coins: 3 }))
    show("beacon", beacon::beacon_value())
    show("hull", helper(plates()))
}
""",
    # V4 imports a project module's launched items; V3.5 has no `launch`, so
    # its copies drop the word (v35_sources).
    "src/report.fk": """launch task show(label: word, n: int) {
    say label + " " + word_from_int(n)
}
""",
    # A second program, declared as a module.
    "src/tool.fk": "use hull::{plates}\n\ntask main() {\n    say \"TOOL \" + word_from_int(plates())\n}\n",
    # Not in hangar.toml: neither compiler builds it.
    "src/loose.fk": "task main() {\n    say \"LOOSE\"\n}\n",
    "tests/packages_test.fk": """use ledger::{balance, Entry}
use beacon_kit::{beacon_value}

task main() -> int {
    pilot total = balance(Entry { coins: 2 }) + beacon_value()
    if total != 92 { give back 1 }
    say "PACKAGES_TEST_OK"
    give back 0
}
""",
}

# Literal, not read back from either compiler.
EXPECTED = "balance 75\nbeacon 42\nhull 6\n"
# The packages the lock must place in Hangar's store, and how.
STORE_PACKAGES = {"ledger": "git", "coin": "git", "beacon-kit": "registry"}


def write_tree(root: Path, files: dict[str, str]) -> None:
    for relative, body in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")


def git_repository(root: Path) -> None:
    write_tree(root, GIT_FILES)
    for command in (["init", "--quiet"], ["add", "--", "."],
                    ["-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                     "commit", "--quiet", "-m", "Fixture"], ["tag", "v1"]):
        subprocess.run(["git", *command], cwd=root, check=True, capture_output=True, timeout=60,
                       env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"})


def git_redirect(directory: Path, repository: Path) -> Path:
    """A git that fetches GIT_URL from the local repository, and fails every
    fetch while FREAK_TEST_OFFLINE is set. Hangar allows https only; the
    redirect is the fixture's, not a Hangar option."""
    script = directory / "git-redirect.sh"
    script.write_text(f"""#!/bin/sh
count=$#
while [ "$count" -gt 0 ]; do
    argument=$1
    shift
    if [ "$argument" = fetch ] && [ -n "$FREAK_TEST_OFFLINE" ]; then exit 71; fi
    if [ "$argument" = "{GIT_URL}" ]; then argument="{repository}"; fi
    set -- "$@" "$argument"
    count=$((count - 1))
done
GIT_ALLOW_PROTOCOL=https:file exec "{shutil.which('git')}" "$@"
""", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def registry_archive() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, body in REGISTRY_FILES.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(body.encode())
            entry.mode = 0o644
            archive.addfile(entry, io.BytesIO(body.encode()))
    return buffer.getvalue()


class Registry(BaseHTTPRequestHandler):
    """The three unit routes Hangar reads (tests/v3_v35_registry_install.py
    covers the registry protocol itself)."""
    archive = b""

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        import hashlib
        unit = "/api/v1/units/beacon-kit"
        replies = {
            unit: json.dumps({"name": "beacon-kit", "versions": [{"version": "0.1.0"}]}).encode(),
            unit + "/0.1.0": json.dumps({"name": "beacon-kit", "version": "0.1.0",
                                         "sha256": hashlib.sha256(self.archive).hexdigest()}).encode(),
            unit + "/0.1.0/download": self.archive,
        }
        body = replies.get(self.path)
        self.send_response(200 if body is not None else 404)
        body = body if body is not None else b'{"error":"not found"}'
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def verify(cli: Path, env: dict[str, str], work: Path) -> list[str]:
    work.mkdir(parents=True, exist_ok=False)
    # Hangar's anchored directories refuse a symlinked parent (macOS /var).
    work = work.resolve()
    pristine = work / "pristine"
    write_tree(pristine, APP_FILES)
    write_tree(work / "hull", PATH_FILES)
    git_repository(work / "ledger-repository")
    Registry.archive = registry_archive()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Registry)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    home = work / "home"
    home.mkdir()
    env = {**env, "NO_COLOR": "1", "HOME": str(home), "HANGAR_CONFIG_DIR": str(home / ".hangar"),
           "HANGAR_REGISTRY": f"http://127.0.0.1:{server.server_address[1]}/api/v1",
           "FREAK_GIT": str(git_redirect(work, work / "ledger-repository"))}
    env.pop("HANGAR_TOKEN", None)
    offline = {**env, "FREAK_TEST_OFFLINE": "1"}
    checks: list[str] = []

    # hangar is the same binary under its own name, as every install ships it.
    hangar = work / "bin" / f"hangar{cli.suffix}"
    hangar.parent.mkdir()
    shutil.copy2(cli, hangar)

    def freak(*args: str, cwd: Path, expect: int = 0, env: dict[str, str] = env, tool: Path = cli,
              stdout_only: bool = False) -> str:
        """The command's output, checked for its exit status. stdout_only is for
        comparing it whole: on macOS Clang warns on stderr about the target."""
        result = subprocess.run([str(tool), *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=900)
        output = ANSI.sub("", (result.stdout + result.stderr).decode("utf-8", "replace"))
        assert result.returncode == expect, (args, result.returncode, output[-4000:])
        return ANSI.sub("", result.stdout.decode("utf-8", "replace")) if stdout_only else output

    def program(path: Path) -> str:
        ran = subprocess.run([str(path)], capture_output=True, timeout=60)
        assert ran.returncode == 0, ran
        return ran.stdout.decode("utf-8")

    def copy(name: str, source: Path) -> Path:
        project = work / name
        shutil.copytree(source, project)
        return project

    def v35_sources(project: Path) -> None:
        report = project / "src/report.fk"
        report.write_text(APP_FILES["src/report.fk"].replace("launch ", ""), encoding="utf-8")

    def both_refuse(name: str, source: Path, change, needle: str, *flags: str, file: str = "src/main.fk",
                    env: dict[str, str] = offline) -> None:
        """The same change to two copies: `freak build` and `freak build
        --v4` both fail with needle, and neither leaves a program."""
        for route in ((), ("--v4",)):
            project = copy(name + ("-v4" if route else "-v35"), source)
            if not route:
                v35_sources(project)
            change(project)
            output = freak("build", file, *route, *flags, "-o", "refused", cwd=project, expect=1, env=env)
            assert needle in output, (name, route, needle, output)
            assert not (project / "refused").exists(), (name, route)

    # A mutable Git revision with no lock is refused before any fetch.
    unlocked = "unlocked mutable Git revision requires explicit hangar install/add/update: root -> ledger"
    both_refuse("uninstalled", pristine, lambda project: None, unlocked)
    checks.append("no hangar.lock: a mutable Git dependency is refused by both routes")

    installed = copy("installed", pristine)
    # hangar install only takes a Git revision that is a commit or already
    # locked; hangar update resolves the tag and fills the same store.
    freak("update", cwd=installed, tool=hangar)
    server.shutdown()
    lock = tomllib.loads((installed / "hangar.lock").read_text(encoding="utf-8"))
    store = {node["name"]: installed / ".freak" / "store" / node["tree_sha256"]
             for node in lock["node"].values() if node["kind"] != "local"}
    assert {node["name"]: node["kind"] for node in lock["node"].values() if node["kind"] != "local"} == STORE_PACKAGES, lock["node"]
    assert (store["ledger"] / "src/book.fk").read_text(encoding="utf-8") == GIT_FILES["src/book.fk"]
    assert not (installed / "hangar_modules").exists()

    # From here on nothing can be fetched: every build reads the store.
    v35 = copy("run-v35", installed)
    v35_sources(v35)
    freak("build", "-o", "fleet", cwd=v35, env=offline)
    assert program(v35 / "fleet") == EXPECTED
    v4 = copy("run-v4", installed)
    freak("build", "--v4", "-o", "fleet", cwd=v4, env=offline)
    assert program(v4 / "fleet") == EXPECTED
    for flags in (("--locked",), ("--offline",), ("--frozen",)):
        freak("build", "src/main.fk", "--v4", *flags, "-o", "fleet" + flags[0], cwd=v4, env=offline)
        assert program(v4 / ("fleet" + flags[0])) == EXPECTED, flags
    # From src/, "main.fk" is still the declared src/main.fk.
    output = freak("run", "main.fk", "--v4", cwd=v4 / "src", env=offline, stdout_only=True)
    assert output == EXPECTED, output
    # A second project outside the first: the walk starts at the source.
    output = freak("check", str(v4 / "src/main.fk"), "--v4", cwd=work, env=offline, stdout_only=True)
    assert output == f"FREAK V4 preview: checked {v4 / 'src/main.fk'}\n", output
    # Through a link the source is still the declared one, spelled whole.
    (work / "linked-src").symlink_to(v4 / "src", target_is_directory=True)
    # (-o, because the preview refuses to write its output through a link.)
    linked = work / f"linked{'.exe' if os.name == 'nt' else ''}"
    freak("build", "linked-src/main.fk", "--v4", "-o", str(linked), cwd=work, env=offline)
    ran = subprocess.run([str(linked)], capture_output=True, timeout=60)
    assert ran.stdout.decode().replace("\r\n", "\n") == EXPECTED, ran.stdout
    checks.append(f"Git, in-repository path, registry and path packages: V3.5 and V4 print the same {len(EXPECTED.splitlines())} lines, offline from .freak/store")
    checks.append("--locked, --offline, --frozen, run from a subdirectory and through a link, and check with an absolute path")

    output = freak("test", "--v4", cwd=v4, env=offline)
    assert "TEST packages_test [tests/packages_test.fk]: passed" in output and "PACKAGES_TEST_OK" in output, output
    checks.append("freak test --v4 builds a test that uses packages")

    # The lock rules, in both routes' words.
    def edit(relative: str, old: str, new: str):
        def change(project: Path) -> None:
            path = project / relative
            body = path.read_text(encoding="utf-8")
            assert old in body, (relative, old)
            path.write_text(body.replace(old, new, 1), encoding="utf-8")
        return change

    def in_store(name: str, relative: str) -> str:
        return (store[name] / relative).relative_to(installed).as_posix()

    def replace_store_file(name: str, relative: str, body: str):
        def change(project: Path) -> None:
            path = project / in_store(name, relative)
            path.chmod(0o600)
            path.write_text(body, encoding="utf-8")
        return change

    def without_store(name: str):
        def change(project: Path) -> None:
            shutil.rmtree(project / store[name].relative_to(installed))
        return change

    version = edit("hangar.toml", 'version = "0.1.0"', 'version = "0.1.1"')
    remove_lock = lambda project: (project / "hangar.lock").unlink()  # noqa: E731
    refusals = [
        ("lock-missing", remove_lock, unlocked, ()),
        ("lock-missing-locked", remove_lock, "locked/frozen graph requires a valid existing lock v2", ("--locked",)),
        ("lock-stale", version, "locked root manifest fingerprint changed; run hangar update explicitly", ("--locked",)),
        ("lock-stale-edge", edit("hangar.toml", 'rev = "v1"', 'rev = "v2"'), unlocked, ()),
        ("lock-invalid", edit("hangar.lock", "lock.schema = 2", "lock.schema = 1"),
         "invalid or legacy hangar.lock; explicitly regenerate with hangar update", ()),
        ("lock-digest", edit("hangar.lock", REGISTRY_TREE_KEY(lock), REGISTRY_TREE_KEY(lock, "0" * 64)),
         "offline registry cache miss: beacon-kit@0.1.0", ("--offline",)),
        ("path-stale", lambda project: write_tree(work / "hull", {"hangar.toml": PATH_FILES["hangar.toml"].replace("0.3.0", "0.3.1")}),
         "locked package identity or manifest changed: root -> hull", ("--locked",)),
        ("git-altered", replace_store_file("ledger", "src/book.fk", GIT_FILES["src/book.fk"].replace("n * face", "n + face")),
         "Git raw input tree disagrees with locked canonical integrity: root -> ledger", ()),
        ("git-manifest-altered", replace_store_file("coin", "hangar.toml", GIT_FILES["coin/hangar.toml"] + "\n"),
         "cached Git manifest bytes disagree with the resolved lock", ()),
        ("registry-altered", replace_store_file("beacon-kit", "src/signal.fk", REGISTRY_FILES["src/signal.fk"].replace("40", "41")),
         "registry package inputs disagree with locked canonical integrity: root -> beacon_kit", ()),
        ("git-uncached", without_store("ledger"), "offline Git cache miss for exact resolved source: root -> ledger", ("--offline",)),
        ("registry-uncached", without_store("beacon-kit"), "offline registry cache miss: beacon-kit@0.1.0", ("--offline",)),
    ]
    for name, change, needle, flags in refusals:
        both_refuse(name, installed, change, needle, *flags)
        write_tree(work / "hull", PATH_FILES)
    checks.append(f"{len(refusals)} missing, stale or altered locks and store packages: `freak build` and `freak build --v4` refuse with the same words")

    # Without --locked a manifest edit that moves no pin is not stale in
    # V3.5, which writes a new lock; the V4 route is no stricter.
    stale = copy("stale-unlocked-v4", installed)
    version(stale)
    before = (stale / "hangar.lock").read_bytes()
    freak("build", "--v4", "-o", "fleet", cwd=stale, env=offline)
    assert program(stale / "fleet") == EXPECTED
    assert (stale / "hangar.lock").read_bytes() != before
    freak("build", "--v4", "--locked", "-o", "fleet", cwd=stale, env=offline)
    checks.append("an unlocked build renews the lock after a manifest edit, as V3.5's does")

    undeclared = "selected source is not declared by project.entry, modules, or tests"
    both_refuse("undeclared", installed, lambda project: None, undeclared, file="src/loose.fk")
    freak("build", "src/tool.fk", "--v4", "-o", "tool", cwd=v4, env=offline)
    assert program(v4 / "tool") == "TOOL 6\n"
    freak("build", "tests/packages_test.fk", "--v4", "-o", "as-test", cwd=v4, env=offline)
    assert program(v4 / "as-test") == "PACKAGES_TEST_OK\n"
    checks.append("an undeclared source is refused by both routes; a [modules] row and a default test are declared")

    # A diagnostic in another module names and quotes that module's file.
    broken = copy("broken", installed)
    edit("src/report.fk", "say label", "pilot x: int = label\n    say label")(broken)
    output = freak("build", "src/main.fk", "--v4", "-o", "fleet", cwd=broken, env=offline, expect=1)
    assert ("error: local declaration type mismatch\n --> src/report.fk:2:5\n  |\n2 |     pilot x: int = label\n"
            "  |     ^^^^^^^^^^^^^^^^^^^^ ") in output, output
    missing = copy("missing-export", installed)
    edit("src/main.fk", "{balance, Entry}", "{balance, Entry, helper as inner}")(missing)
    output = freak("build", "src/main.fk", "--v4", "-o", "fleet", cwd=missing, env=offline, expect=1)
    assert "error: package does not export this item\n --> src/main.fk:1:1\n" in output, output
    checks.append("diagnostics point into the module they belong to")

    checks += developer_route(work, installed, version, in_store, env)
    return checks


def REGISTRY_TREE_KEY(lock: dict, digest: str = "") -> str:
    """The lock line that pins the registry package's store tree."""
    index, node = next((index, node) for index, node in lock["node"].items() if node["name"] == "beacon-kit")
    return f'node.{index}.tree_sha256 = "{digest or node["tree_sha256"]}"'


def developer_route(work: Path, installed: Path, version, in_store, env: dict[str, str]) -> list[str]:
    """build_v4.py on the same installed project, with the bundle's engine as
    its compiler: it reads the lock and store Hangar wrote, and never fetches."""
    tool = Path(__file__).resolve().parents[1] / "src/compiler/v4/tools/build_v4.py"
    engine = Path(env["FREAK_HOME"]) / "v4" / "freak-v4-engine"

    def build(project: Path, expect: int = 0) -> str:
        result = subprocess.run([sys.executable, "-B", str(tool), str(project / "src/main.fk"), "-o", str(project / "dev"),
                                 "--compiler", str(engine)], cwd=work, env=env, capture_output=True, timeout=900)
        output = (result.stdout + result.stderr).decode("utf-8", "replace")
        assert result.returncode == expect, (project, result.returncode, output[-4000:])
        assert (project / "dev").exists() == (expect == 0), project
        return output

    # A copy Hangar has not touched: its lock holds the old absolute paths.
    moved = work / "developer-moved"
    shutil.copytree(installed, moved)
    build(moved)
    ran = subprocess.run([str(moved / "dev")], capture_output=True, timeout=60)
    assert ran.returncode == 0 and ran.stdout.decode() == EXPECTED, ran
    cases = [
        ("missing", lambda project: (project / "hangar.lock").unlink(), "dependency needs Hangar's package graph"),
        ("stale", version, "locked root manifest fingerprint changed; run hangar update explicitly"),
        ("altered", lambda project: (project / in_store("coin", "mint.fk")).write_text("task face() -> int { give back 1 }\n"),
         "immutable source input digest changed: mint.fk of coin"),
        ("uncached", lambda project: shutil.rmtree(project / ".freak" / "store"), "run hangar install"),
        ("unprepared", lambda project: shutil.rmtree(project / ".freak" / "graphs"), "hangar.lock was not prepared in this checkout"),
    ]
    for name, change, needle in cases:
        project = work / ("developer-" + name)
        shutil.copytree(installed, project)
        change(project)
        output = build(project, expect=1)
        assert needle in output, (name, output[-4000:])
    return [f"build_v4.py builds the installed project from its lock and store; {len(cases)} named refusals"]
