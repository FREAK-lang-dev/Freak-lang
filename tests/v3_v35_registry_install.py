#!/usr/bin/env python3
"""Install a package from a registry and run a program that imports it.

A small in-process HTTP server stands in for Ordnance's read-only unit
routes, so this runs on every CI platform without network access. Windows is
the case that matters most: Hangar unpacks archives with the system tar, which
must be able to enter Hangar's private staging folder.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from windows_private_fixture import WindowsPrivateFixture

ANSI = re.compile(r"\x1b\[[0-9;]*m")

LIB_MANIFEST = """[project]
name = "beacon-kit"
version = "0.1.0"
kind = "lib"

[modules]
signal = "src/signal.fk"

[exports]
beacon_value = "signal::beacon_value"
"""
LIB_SOURCE = "task beacon_value() -> int {\n    give back 42\n}\n"
APP_SOURCE = """use beacon_kit::{beacon_value}

task main() {
    pilot value = beacon_value()
    say "beacon {value}"
}
"""


class Zeros(io.RawIOBase):
    """A stream of zero bytes, so a huge entry costs no memory."""

    def __init__(self, size: int) -> None:
        self.left = size

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        count = min(len(buffer), self.left)
        buffer[:count] = bytes(count)
        self.left -= count
        return count


def archive(kind: str = "good") -> bytes:
    manifest = LIB_MANIFEST.replace("beacon-kit", kind) if kind != "good" else LIB_MANIFEST
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz", compresslevel=1, format=tarfile.GNU_FORMAT,
                      encoding="utf-8", errors="surrogateescape") as tar:
        for name, text in (("hangar.toml", manifest), ("src/signal.fk", LIB_SOURCE)):
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            # Real archives carry owner names; one with spaces must not
            # shift the listing fields Hangar reads sizes from.
            info.uname, info.gname = "runner", "build staff"
            tar.addfile(info, io.BytesIO(data))
        if kind == "linky":
            link = tarfile.TarInfo("src/escape.fk")
            link.type = tarfile.SYMTYPE
            link.linkname = "../../outside.fk"
            tar.addfile(link)
        if kind in ("bomb", "badname"):
            # 300 MiB of zeros: a tiny download that would fill a disk. The
            # badname copy hides it behind a name that is not valid UTF-8.
            name = "assets/filler.bin" if kind == "bomb" else "assets/filler\udcff.bin"
            big = tarfile.TarInfo(name)
            big.size = 300 * 1024 * 1024
            # A group name shaped like "1 5" once made GNU tar's listing
            # read as a 5-byte file.
            big.uname, big.gname = "a", "1 5"
            tar.addfile(big, Zeros(big.size))
    return buffer.getvalue()


class Registry(BaseHTTPRequestHandler):
    payloads: dict[str, bytes] = {}
    requests: list[str] = []
    authorized: list[str] = []
    published: list[dict] = []
    logout_status = 500
    extra_versions: dict[str, list[str]] = {}
    # When set, only this many more version listings succeed; later ones get 500.
    listing_budget: int | None = None
    # name -> sha256 the version detail publishes, when it isn't the payload's.
    published_digests: dict[str, str] = {}
    # name -> raw version-detail body, for registries that answer with garbage.
    detail_bodies: dict[str, bytes] = {}
    publish_reply: tuple[int, dict] | None = None

    def log_message(self, *args) -> None:
        pass

    def reply(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        Registry.requests.append(self.path)
        if self.headers.get("Authorization"):
            Registry.authorized.append(self.path)
        parts = self.path.split("/")
        # /api/v1/units/<name> and /api/v1/units/<name>/0.1.0/download
        name = parts[4] if len(parts) > 4 else ""
        if self.path.startswith("/api/v1/units?"):
            from urllib.parse import parse_qs, urlsplit
            query = parse_qs(urlsplit(self.path).query).get("query", [""])[0]
            units = [{"name": n, "latest_version": "0.1.0", "description": f"{n} test unit"}
                     for n in sorted(Registry.payloads) if query in n]
            self.reply(200, json.dumps({"units": units, "total": len(units)}).encode(), "application/json")
        elif name in Registry.payloads and len(parts) == 5 and Registry.listing_budget == 0:
            self.reply(500, b'{"error":"listing unavailable"}', "application/json")
        elif name in Registry.payloads and len(parts) == 5:
            if Registry.listing_budget is not None:
                Registry.listing_budget -= 1
            versions = ["0.1.0", *Registry.extra_versions.get(name, [])]
            body = {"name": name, "versions": [{"version": v} for v in versions]}
            self.reply(200, json.dumps(body).encode(), "application/json")
        elif name in Registry.payloads and parts[5:] == ["0.1.0"] and name != "beacon-kit":
            # Version detail with the archive digest (beacon-kit plays a
            # registry from before digests and has no detail route).
            if name in Registry.detail_bodies:
                self.reply(200, Registry.detail_bodies[name], "application/json")
                return
            digest = Registry.published_digests.get(name, hashlib.sha256(Registry.payloads[name]).hexdigest())
            body = {"name": name, "version": "0.1.0", "sha256": digest}
            self.reply(200, json.dumps(body).encode(), "application/json")
        elif name in Registry.payloads and parts[5:] == ["0.1.0", "download"]:
            self.reply(200, Registry.payloads[name], "application/gzip")
        elif self.path == "/api/v1/auth/logout" and self.command == "POST":
            self.reply(Registry.logout_status, b'{}', "application/json")
        elif self.path == "/api/v1/auth/whoami":
            self.reply(401, b'{"error":"unauthorized"}', "application/json")
        else:
            self.reply(404, b'{"error":"not found"}', "application/json")

    def do_POST(self) -> None:
        if self.path != "/api/v1/publish":
            self.do_GET()
            return
        Registry.requests.append(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        Registry.published.append(body)
        if Registry.publish_reply is not None:
            status, reply = Registry.publish_reply
            self.reply(status, json.dumps(reply).encode(), "application/json")
            return
        reply = {"name": body.get("name"), "version": body.get("version"), "published_by": "tester"}
        self.reply(201, json.dumps(reply).encode(), "application/json")


def run(argv: list[str], cwd: Path, env: dict[str, str], label: str, expect: int = 0) -> str:
    result = subprocess.run(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=600)
    output = ANSI.sub("", (result.stdout + result.stderr).decode("utf-8", "replace"))
    if result.returncode != expect:
        raise AssertionError(f"{label} exited {result.returncode}:\n{output}")
    return output


def refused(argv: list[str], cwd: Path, env: dict[str, str], label: str, needle: str) -> None:
    output = run(argv, cwd, env, label, expect=1)
    if needle not in output:
        raise AssertionError(f"{label}: expected '{needle}' in:\n{output}")


def write_project(path: Path, manifest: str, private: WindowsPrivateFixture) -> None:
    path.mkdir()
    (path / "src").mkdir()
    private.claim_fresh_directories(path, path / "src")
    (path / "hangar.toml").write_text(manifest, encoding="utf-8")
    (path / "src" / "main.fk").write_text("task main() {\n    say 1\n}\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freak", required=True, type=Path)
    parser.add_argument("--hangar", required=True, type=Path)
    args = parser.parse_args()
    freak = str(args.freak.resolve())
    hangar = str(args.hangar.resolve())

    Registry.payloads = {"beacon-kit": archive(), "linky": archive("linky"), "bomb": archive("bomb"),
                        "badname": archive("badname"), "digested": archive("digested"),
                        "swapped": archive("swapped"), "garbled": archive("garbled"),
                        "numbered": archive("numbered")}
    Registry.published_digests = {"swapped": "0" * 64}
    Registry.detail_bodies = {"garbled": b'{"name": "garbled", "sha256": "ab', "numbered": b'{"sha256": 42}'}
    server = ThreadingHTTPServer(("127.0.0.1", 0), Registry)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(prefix="freak-registry-install-") as raw:
            # macOS puts temp dirs under /var, a symlink to /private/var, and
            # Hangar's anchored scratch directories refuse symlinked parents.
            root = Path(raw).resolve()
            # Windows Hangar only writes into folders with a private owner ACL.
            private = WindowsPrivateFixture(root)
            home = root / "home"
            project = root / "consumer"
            home.mkdir()
            project.mkdir()
            private.claim_fresh_directories(home, project)
            env = dict(os.environ)
            env.update({
                "HOME": str(home), "USERPROFILE": str(home),
                "HANGAR_CONFIG_DIR": str(home / ".hangar"),
                "HANGAR_REGISTRY": f"http://127.0.0.1:{server.server_address[1]}/api/v1",
                "NO_COLOR": "1",
            })
            env.pop("HANGAR_TOKEN", None)

            # An unknown command must fail so scripts notice typos.
            unknown = subprocess.run([freak, "frobnicate"], env=env, capture_output=True, timeout=60)
            if unknown.returncode != 1:
                raise AssertionError(f"freak frobnicate exited {unknown.returncode}, expected 1")

            run([hangar, "init"], project, env, "hangar init")
            (project / "src").mkdir(exist_ok=True)
            (project / "src" / "main.fk").write_text(APP_SOURCE, encoding="utf-8")
            run([hangar, "add", "beacon-kit", "^0.1.0"], project, env, "hangar add from registry")
            lock = (project / "hangar.lock").read_text(encoding="utf-8")
            if "beacon-kit" not in lock or "0.1.0" not in lock:
                raise AssertionError(f"lock does not pin beacon-kit 0.1.0:\n{lock}")
            if "/api/v1/units/beacon-kit/0.1.0/download" not in Registry.requests:
                raise AssertionError(f"archive was never downloaded: {Registry.requests}")
            output = run([freak, "run"], project, env, "freak run")
            if "beacon 42" not in output:
                raise AssertionError(f"program output is missing 'beacon 42':\n{output}")
            leftovers = [p for p in project.rglob(".registry-*")]
            if leftovers:
                raise AssertionError(f"registry staging was not cleaned: {leftovers}")
            # A fresh install from the lock must reuse the cache offline.
            run([hangar, "install", "--offline"], project, env, "hangar install --offline")

            # hangar tree draws the locked graph; hangar search queries the registry.
            output = run([hangar, "tree"], project, env, "hangar tree")
            if "beacon" not in output or "0.1.0" not in output:
                raise AssertionError(f"hangar tree did not draw the locked dependency:\n{output}")
            asked = len(Registry.requests)
            output = run([hangar, "search", "beacon", "kit"], project, env, "hangar search")
            if Registry.requests[asked:] != ["/api/v1/units?per_page=20&query=beacon%20kit"]:
                raise AssertionError(f"hangar search sent {Registry.requests[asked:]}")
            output = run([hangar, "search", "bea"], project, env, "hangar search match")
            if "beacon" not in output:
                raise AssertionError(f"hangar search lost the matching unit:\n{output}")

            # #201, #202: outdated reads the lock, so a fresh clone with no
            # package cache works, and a release the constraint excludes is
            # not offered as an update.
            Registry.extra_versions = {"beacon-kit": ["0.2.0"]}
            clone = root / "clone"
            clone.mkdir()
            private.claim_fresh_directories(clone)
            for item in ("hangar.toml", "hangar.lock"):
                shutil.copyfile(project / item, clone / item)
            output = run([hangar, "outdated"], clone, env, "outdated on a fresh clone")
            if "latest 0.2.0 is outside ^0.1.0" not in output or "-> 0.2.0" in output:
                raise AssertionError(f"outdated offered an update its constraint forbids:\n{output}")
            if "hangar.toml changed since hangar.lock" in output:
                raise AssertionError(f"outdated called an unchanged hangar.toml stale:\n{output}")
            # An edited hangar.toml is reported: the lock's constraints are not current.
            manifest_text = (clone / "hangar.toml").read_text(encoding="utf-8")
            (clone / "hangar.toml").write_text(manifest_text + "\n", encoding="utf-8")
            output = run([hangar, "outdated"], clone, env, "outdated after a hangar.toml edit")
            if "hangar.toml changed since hangar.lock" not in output or "change hangar.toml to take it" in output:
                raise AssertionError(f"outdated hid that hangar.toml changed since the lock:\n{output}")
            (clone / "hangar.toml").write_text(manifest_text, encoding="utf-8")
            # A failed constrained lookup is a failure, not a held-back package.
            Registry.listing_budget = 1
            output = run([hangar, "outdated"], clone, env, "outdated with a failing second lookup", expect=1)
            Registry.listing_budget = None
            if "outside ^0.1.0" in output:
                raise AssertionError(f"outdated hid a failed lookup as held back:\n{output}")
            # A lock from another registry is never looked up on the active one.
            asked = len(Registry.requests)
            elsewhere = dict(env, HANGAR_REGISTRY="http://127.0.0.1:9/api/v1")
            refused([hangar, "outdated"], clone, elsewhere, "outdated against another registry", "not the active registry")
            if len(Registry.requests) != asked:
                raise AssertionError("outdated queried a registry the lock did not come from")
            Registry.extra_versions = {}
            # #203: a mistyped update target fails instead of reporting success,
            # and leaves hangar.lock untouched.
            lock_before = (project / "hangar.lock").read_bytes()
            refused([hangar, "update", "beacon-kti"], project, env, "update with a typo",
                    "no dependency is named 'beacon-kti'")
            if (project / "hangar.lock").read_bytes() != lock_before:
                raise AssertionError("a rejected update rewrote hangar.lock")
            run([hangar, "update", "beacon-kit"], project, env, "update a named dependency")
            # #198: two keys that import under the same alias are refused.
            manifest = (project / "hangar.toml").read_text(encoding="utf-8")
            collide = root / "collide"
            write_project(collide, manifest.replace("beacon-kit", "beacon_kit") + "beacon-kit = \"^0.1.0\"\n", private)
            refused([hangar, "install"], collide, env, "install with colliding aliases", "imports as 'beacon_kit', like an earlier entry")

            # #193 and links: hostile archives are refused before unpacking.
            refused([hangar, "add", "linky", "^0.1.0"], project, env, "add archive with a link", "link or special file")
            refused([hangar, "add", "bomb", "^0.1.0"], project, env, "add archive bomb", "MiB")
            run([hangar, "add", "badname", "^0.1.0"], project, env, "add archive with a non-UTF-8 name", expect=1)
            if any(root.rglob("filler*")) or (root / "outside.fk").exists():
                raise AssertionError("a refused archive was unpacked")

            # The first fetch checks the archive against the sha256 the
            # registry published for that version, before the lock pins it.
            run([hangar, "add", "digested", "^0.1.0"], project, env, "add an archive whose digest matches")
            if "/api/v1/units/digested/0.1.0" not in Registry.requests:
                raise AssertionError(f"the published digest was never read: {Registry.requests}")
            refused([hangar, "add", "swapped", "^0.1.0"], project, env, "add an archive that doesn't match its digest",
                    "does not match the sha256 the registry published")
            # Version detail that isn't valid JSON, or whose sha256 isn't a
            # string, is a failed lookup, not a registry without digests.
            refused([hangar, "add", "garbled", "^0.1.0"], project, env, "add with malformed version detail",
                    "malformed version detail")
            refused([hangar, "add", "numbered", "^0.1.0"], project, env, "add with a non-string sha256",
                    "malformed sha256")
            for name in ("garbled", "numbered"):
                if f"/api/v1/units/{name}/0.1.0/download" in Registry.requests:
                    raise AssertionError(f"{name} was downloaded after a failed digest lookup")

            # Plain http only reaches a registry on this machine, unless asked.
            remote = dict(env, HANGAR_REGISTRY="http://registry.invalid/api/v1")
            plain = root / "plain-http"
            write_project(plain, '[project]\nname = "plain-http"\nversion = "0.1.0"\nkind = "app"\nentry = "src/main.fk"\n\n[dependencies]\n', private)
            refused([hangar, "add", "zou", "^0.5.0"], plain, remote, "add from a plain-http registry",
                    "without https")
            # The loopback exception reads the real host: userinfo that looks
            # like localhost (curl would connect to registry.invalid) is refused.
            for disguised in ("http://localhost:80@registry.invalid/api/v1",
                              "http://127.0.0.1@registry.invalid/api/v1",
                              "http://localhost.registry.invalid/api/v1"):
                refused([hangar, "add", "zou", "^0.5.0"], plain, dict(env, HANGAR_REGISTRY=disguised),
                        f"add from {disguised}", "without https")

            # #197: a mistyped publish option never publishes.
            requests = len(Registry.requests)
            refused([hangar, "publish", "--dryrun"], project, env, "publish --dryrun", "Nothing was published")
            if len(Registry.requests) != requests:
                raise AssertionError("publish with an unknown option contacted the registry")

            # #196: a bare pre-0.15.1 token is only for the default registry.
            (home / ".hangar").mkdir(exist_ok=True)
            (home / ".hangar" / "credentials").write_text("legacy-secret-token\n", encoding="utf-8")
            run([hangar, "auth", "status"], project, env, "auth status with legacy token", expect=1)
            if Registry.authorized:
                raise AssertionError(f"legacy token was sent to a custom registry: {Registry.authorized}")
            (home / ".hangar" / "credentials").unlink()

            # A logout the registry doesn't confirm keeps the sign-in so it can
            # be retried; --local forgets it anyway; 2xx and 401 both forget it.
            credentials = home / ".hangar" / "credentials"
            stored = f"session=logout-token\nusername=tester\nregistry={env['HANGAR_REGISTRY']}\n"
            for status, argv, code, kept in ((500, ["auth", "logout"], 1, True),
                                             (500, ["auth", "logout", "--local"], 0, False),
                                             (200, ["logout"], 0, False),
                                             (401, ["auth", "logout"], 0, False)):
                credentials.write_text(stored, encoding="utf-8")
                Registry.logout_status = status
                run([hangar, *argv], project, env, f"{' '.join(argv)} with HTTP {status}", expect=code)
                if credentials.exists() != kept:
                    raise AssertionError(f"{' '.join(argv)} with HTTP {status}: credentials kept={credentials.exists()}")
            if credentials.exists():
                credentials.unlink()

            # #195: a lockless project from the old hangar init still installs.
            legacy = root / "legacy"
            write_project(legacy, '[project]\nname = "legacy"\nversion = "0.1.0"\n\n[dependencies]\n', private)
            run([hangar, "install"], legacy, env, "install in a legacy project")

            # An explicit empty kind is a declaration, so it is reported, not
            # silently treated as a legacy project.
            empty_kind = root / "empty-kind"
            write_project(empty_kind, '[project]\nname = "empty-kind"\nversion = "0.1.0"\nkind = ""\n', private)
            run([hangar, "install"], empty_kind, env, "install with an empty kind", expect=1)

            # #194: a symlinked module is refused before upload.
            library = root / "linked-lib"
            write_project(library, '[project]\nname = "linked-lib"\nversion = "0.1.0"\nkind = "lib"\n\n'
                          '[modules]\nsignal = "src/signal.fk"\n\n[exports]\nvalue = "signal::value"\n',
                          private)
            (root / "real.fk").write_text("task value() -> int {\n    give back 1\n}\n", encoding="utf-8")
            try:
                (library / "src" / "signal.fk").symlink_to(root / "real.fk")
            except OSError:
                print("registry install: symlinks unavailable here, skipped the publish link case")
            else:
                refused([hangar, "publish", "--dry-run"], library, env, "publish a symlinked module", "regular file")

            # Every published version needs a changelog entry for itself,
            # checked before anything is packed or sent.
            changed = root / "changed-lib"
            write_project(changed, LIB_MANIFEST.replace('name = "beacon-kit"', 'name = "changed-lib"')
                          .replace('version = "0.1.0"', 'version = "0.2.0"'), private)
            (changed / "src" / "signal.fk").write_text(LIB_SOURCE, encoding="utf-8")
            requests = len(Registry.requests)
            refused([hangar, "publish", "--dry-run"], changed, env, "publish without a changelog", "no CHANGELOG.md")
            (changed / "CHANGELOG.md").write_text("# Changelog\n\n## 0.1.0\n\n* First.\n", encoding="utf-8")
            refused([hangar, "publish", "--dry-run"], changed, env, "publish with a stale changelog", "no entry for 0.2.0")
            (changed / "CHANGELOG.md").write_text("## 0.2.0\n\n## 0.1.0\n\n* First.\n", encoding="utf-8")
            refused([hangar, "publish", "--dry-run"], changed, env, "publish with an empty entry", "no entry for 0.2.0")
            (changed / "CHANGELOG.md").write_text("# Changelog\n\n````md\n```\n## 0.2.0\n* example\n```\n````\n\n"
                                                  "## v0.2.0x\n\n* no\n", encoding="utf-8")
            refused([hangar, "publish", "--dry-run"], changed, env, "publish with a look-alike entry", "no entry for 0.2.0")
            # Markdown allows up to 3 spaces before a heading, both for the
            # entry and for the heading that ends it.
            (changed / "CHANGELOG.md").write_text("## 0.2.0\n\n   ## 0.1.0\n\n* First.\n", encoding="utf-8")
            refused([hangar, "publish", "--dry-run"], changed, env, "publish with an indented next heading", "no entry for 0.2.0")
            (changed / "CHANGELOG.md").write_text("## 0.2.0\n##\n## 0.1.0\n\n* First.\n", encoding="utf-8")
            refused([hangar, "publish", "--dry-run"], changed, env, "publish with an empty heading after the entry", "no entry for 0.2.0")
            if len(Registry.requests) != requests:
                raise AssertionError("a publish refused for its changelog contacted the registry")
            (changed / "CHANGELOG.md").write_text("   ## 0.2.0\n\n* Indented.\n", encoding="utf-8")
            run([hangar, "publish", "--dry-run"], changed, env, "publish --dry-run with an indented heading")
            # Em and en dashes are separators even with no spaces around them.
            for dash in ("\u2014", "\u2013"):
                (changed / "CHANGELOG.md").write_text(f"## 0.2.0{dash}Highlights\n\n* Dashes.\n", encoding="utf-8")
                run([hangar, "publish", "--dry-run"], changed, env, f"publish --dry-run with a U+{ord(dash):04X} heading")
            (changed / "CHANGELOG.md").write_text("## 0.2.0\u2014x\u20130.1.0\n\n* Dashes.\n", encoding="utf-8")
            run([hangar, "publish", "--dry-run"], changed, env, "publish --dry-run with dash-joined versions")
            entry = "# Changelog\r\n\r\n## [0.2.0] - 2026-11-24\r\n\r\n* Beacons blink.\r\n\r\n## 0.1.0\r\n\r\n* First.\r\n"
            (changed / "CHANGELOG.md").write_bytes(entry.encode())
            run([hangar, "publish", "--dry-run"], changed, env, "publish --dry-run with a changelog")
            run([hangar, "publish"], changed, dict(env, HANGAR_TOKEN="test-session"), "publish with a changelog")
            sent = Registry.published[-1] if Registry.published else {}
            if sent.get("version") != "0.2.0" or sent.get("changelog") != entry:
                raise AssertionError(f"publish did not send the changelog: {sorted(sent)} {sent.get('changelog')!r}")
            # project.changelog names another file, and ships it in the archive.
            (changed / "docs").mkdir()
            (changed / "docs" / "HISTORY.md").write_text("### v0.2.0\n\n* From docs.\n", encoding="utf-8")
            manifest = (changed / "hangar.toml").read_text(encoding="utf-8")
            (changed / "hangar.toml").write_text(manifest.replace('kind = "lib"', 'kind = "lib"\nchangelog = "docs/HISTORY.md"'),
                                                 encoding="utf-8")
            listing = run([hangar, "publish", "--dry-run"], changed, env, "publish --dry-run with project.changelog")
            if "docs/HISTORY.md" not in listing:
                raise AssertionError(f"the declared changelog is not packed:\n{listing}")
            # The same file may also stay under [assets] for hangar 0.15.x.
            manifest = (changed / "hangar.toml").read_text(encoding="utf-8")
            (changed / "hangar.toml").write_text(manifest + '\n[assets]\nchangelog = "docs/HISTORY.md"\n', encoding="utf-8")
            listing = run([hangar, "publish", "--dry-run"], changed, env, "publish --dry-run with the changelog also an asset")
            if "docs/HISTORY.md" not in listing:
                raise AssertionError(f"the changelog asset is not packed:\n{listing}")

            # AI review consent is sent only when the publisher states it.
            signed_in = dict(env, HANGAR_TOKEN="test-session")
            refused([hangar, "publish", "--ai-review", "--no-ai-review"], changed, signed_in,
                    "publish with both review flags", "not both")
            for flags, expected in (([], None), (["--ai-review"], True), (["--no-ai-review"], False)):
                run([hangar, "publish", *flags], changed, signed_in, f"publish {' '.join(flags) or 'without a review flag'}")
                sent = Registry.published[-1]
                if sent.get("ai_review") is not expected or (expected is None and "ai_review" in sent):
                    raise AssertionError(f"publish {flags}: sent ai_review={sent.get('ai_review', 'absent')!r}")
            # A registry that holds versions for review answers 202.
            digest = "ab" * 32
            Registry.publish_reply = (202, {"status": "submitted", "sha256": digest,
                                            "status_url": "/api/v1/submissions/7"})
            output = run([hangar, "publish"], changed, signed_in, "publish held for review")
            if "for review" not in output or digest not in output or "/api/v1/submissions/7" not in output:
                raise AssertionError(f"a held publish did not say where to follow it:\n{output}")
            # A refused archive lists every reason.
            Registry.publish_reply = (422, {"error": "archive refused: 2 problem(s)", "problems": [
                {"code": "path.dot_segment", "message": "src/../x.fk climbs out of the package"},
                {"code": "entries.link", "message": "src/l is a link"}]})
            refused([hangar, "publish"], changed, signed_in, "publish refused by the archive checks",
                    "src/../x.fk climbs out of the package")
            output = run([hangar, "publish"], changed, signed_in, "publish refused again", expect=1)
            if "Publish refused" not in output or "src/l is a link" not in output:
                raise AssertionError(f"a refused publish hid its problems:\n{output}")
            Registry.publish_reply = None
    finally:
        server.shutdown()
    print("registry install: passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
