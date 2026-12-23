#!/usr/bin/env python3
"""Plan, describe, prune and promote FREAK dev releases.

A dev release is a GitHub pre-release of a ``main`` commit whose nightly was
green, tagged ``v<next version>-dev.<N>``. ``.github/workflows/dev-release.yml``
drives the first three commands; a maintainer runs the last one. The whole
process is described in ``docs/dev-releases.md``.

    python -u tools/dev_release.py plan [--manual]
    python -u tools/dev_release.py notes --version V --previous TAG --output FILE
    python -u tools/dev_release.py prune
    python -u tools/dev_release.py check-promotion v0.17.0-dev.3 [--commit HEAD]

Standard library only; ``plan`` and ``prune`` need ``gh``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import changelog  # noqa: E402
import release_version  # noqa: E402

REPO = changelog.REPO

# Workflows whose nightly runs test the full three-OS matrix. Both must be
# green on the same commit. Keep in step with nightly-report.yml.
NIGHTLY_WORKFLOWS = ("ci.yml", "v4-ci.yml")
# The other events of those workflows run a reduced matrix.
FULL_MATRIX_EVENTS = ("schedule", "workflow_dispatch")

# One dev release every three nightlies. The nightly starts hours early or
# late, so half a day of slack keeps the third one from being "too soon".
MIN_AGE = dt.timedelta(days=2, hours=12)

# How many dev releases stay downloadable. Their tags are never deleted: the
# tag protection ruleset forbids it, and a tag keeps its number from being
# reused and its commit easy to find.
KEEP = 5

DEV_TAG = re.compile(r"^v([0-9]+\.[0-9]+\.[0-9]+)-dev\.([0-9]+)$")

# What release prep may change on top of a promoted dev build: the files
# `release_version.py set` and `changelog.py build` write, and the notes.
PROMOTION_PATHS = (
    "VERSION", "CHANGELOG.md", "README.md", "AGENTS.md", "CLAUDE.md",
    "changelog.d/", "docs/releases/",
    "packaging/homebrew/", "packaging/scoop/", "packaging/winget/",
)
# Compiled sources that carry the version and codename: only those lines.
PROMOTION_LINES = {
    "src/compiler/v3/globals.fk": re.compile(r'^pilot (FREAK_VERSION|FREAK_BUILD_VERSION|FREAKC_CODENAME) = "[^"]*"$'),
    "src/cli/version.fk": re.compile(r'^pilot CLI_CODENAME = "[^"]*"$'),
}


class Skip(Exception):
    """No dev release this time; the message says why."""


@dataclass
class Plan:
    commit: str
    version: str
    previous: str  # tag of the newest published release, dev or stable


def _run(*args: str) -> str:
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True).stdout


def _api(path: str):
    return json.loads(_run("gh", "api", path))


def _time(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


# --- planning ---------------------------------------------------------------

def green_nightly(runs: dict[str, list[dict]]) -> str:
    """Commit whose newest full-matrix run is green in every nightly workflow."""
    commits = set()
    for workflow, listed in runs.items():
        full = [run for run in listed if run["event"] in FULL_MATRIX_EVENTS]
        if not full:
            raise Skip(f"no full-matrix run of {workflow} found")
        newest = max(full, key=lambda run: run["created_at"])
        if newest["status"] != "completed":
            raise Skip(f"the newest nightly of {workflow} is still running")
        if newest["conclusion"] != "success":
            raise Skip(f"the newest nightly of {workflow} is not green ({newest['conclusion']}): {newest['html_url']}")
        commits.add(newest["head_sha"])
    if len(commits) != 1:
        raise Skip("the newest nightlies tested different commits")
    return commits.pop()


def next_version(released: str, planned: str) -> str:
    """The planned next version (changelog.d/next.toml), or the next minor if that plan is stale."""
    if release_version.SEMVER.fullmatch(planned) and _key(planned) > _key(released):
        return planned
    major, minor, _ = _key(released)
    return f"{major}.{minor + 1}.0"


def next_dev_version(base: str, tags: list[str]) -> str:
    used = [int(m.group(2)) for m in map(DEV_TAG.match, tags) if m and m.group(1) == base]
    return f"{base}-dev.{max(used, default=0) + 1}"


def shipped_changes(paths: list[str], manifest: str) -> list[str]:
    """The changed paths that end up in a release archive."""
    packaged = {line.split("|")[0].strip() for line in manifest.splitlines() if not line.startswith("#")}
    return [path for path in paths if path.startswith(changelog.SHIPPED_PREFIXES) or path in packaged]


def published(releases: list[dict]) -> list[dict]:
    """Published releases, newest first."""
    return sorted((r for r in releases if not r["draft"]), key=lambda r: r["published_at"], reverse=True)


def dev_releases(releases: list[dict]) -> list[dict]:
    return [r for r in published(releases) if r["prerelease"] and DEV_TAG.match(r["tag_name"])]


def require_due(releases: list[dict], now: dt.datetime) -> None:
    made = dev_releases(releases)
    if made and now - _time(made[0]["published_at"]) < MIN_AGE:
        raise Skip(f"{made[0]['tag_name']} is less than {MIN_AGE.total_seconds() / 3600:.0f} hours old")


def list_releases() -> list[dict]:
    found: list[dict] = []
    page = 0
    while True:
        page += 1
        batch = _api(f"repos/{REPO}/releases?per_page=100&page={page}")
        found += batch
        if len(batch) < 100:
            return found


def make_plan(manual: bool, dry_run: bool = False) -> Plan:
    releases = list_releases()
    if not manual:
        require_due(releases, dt.datetime.now(dt.timezone.utc))
    commit = green_nightly({
        workflow: _api(f"repos/{REPO}/actions/workflows/{workflow}/runs?branch=main&per_page=50")["workflow_runs"]
        for workflow in NIGHTLY_WORKFLOWS
    })
    tree = _run("git", "ls-tree", "--name-only", commit, "tools/dev_release.py")
    if not tree.strip():
        raise Skip(f"nightly commit {commit[:8]} predates dev releases")
    # The workflow token may not create a tag on a commit whose workflow files
    # differ from the default branch's, so do not build what can't be tagged.
    # A dry run creates no tag.
    if not dry_run and _run("git", "diff", "--name-only", commit, "HEAD", "--", ".github/workflows").strip():
        raise Skip("workflow files changed on main since the nightly; the next nightly can be published")
    previous = published(releases)[0]["tag_name"]
    changed = _run("git", "diff", "--no-renames", "--name-only", f"refs/tags/{previous}", commit).splitlines()
    manifest = _run("git", "show", f"{commit}:packaging/distribution-files.manifest")
    if not shipped_changes(changed, manifest):
        raise Skip(f"nothing that ships changed since {previous}")
    released = _run("git", "show", f"{commit}:VERSION").strip()
    planned = re.search(r'^version = "([^"]*)"', _run("git", "show", f"{commit}:changelog.d/next.toml"), re.M)
    base = next_version(released, planned.group(1) if planned else "")
    return Plan(commit, next_dev_version(base, _run("git", "tag", "--list").split()), previous)


def cmd_plan(args) -> int:
    try:
        plan = make_plan(args.manual, args.dry_run)
    except Skip as reason:
        outputs = {"build": "false"}
        summary = f"No dev release: {reason}."
    else:
        outputs = {"build": "true", "commit": plan.commit, "version": plan.version, "previous": plan.previous}
        summary = f"Dev release {plan.version} from {plan.commit} (last release: {plan.previous})."
    print(summary)
    for variable, text in (("GITHUB_OUTPUT", "".join(f"{k}={v}\n" for k, v in outputs.items())),
                           ("GITHUB_STEP_SUMMARY", summary + "\n")):
        if os.environ.get(variable):
            with open(os.environ[variable], "a", encoding="utf-8") as handle:
                handle.write(text)
    return 0


# --- publishing -------------------------------------------------------------

def render_notes(version: str, commit: str, previous: str, fragments: list[changelog.Fragment]) -> str:
    tag = f"v{version}"
    raw = f"https://raw.githubusercontent.com/{REPO}/{tag}"
    good = [f for f in fragments if not f.errors]
    # render_section starts with its own "## <version>" title; drop it.
    changes = changelog.render_section(version, good).split("\n", 2)[2] if good else "No changelog entries yet.\n"
    # Fragments link files relative to the repository; a release page can't.
    changes = re.sub(r"\]\((?!https?://|#)", f"](https://github.com/{REPO}/blob/{tag}/", changes)
    return f"""Experimental build of `main` at {commit}. It passed the nightly matrix on Linux, macOS and Windows, but it is not a release: anything in it may still change.

**Linux / macOS**
```bash
curl -fsSL {raw}/install.sh | FREAK_RELEASE_TAG={tag} bash
```
**Windows (PowerShell)**
```powershell
$env:FREAK_RELEASE_TAG = "{tag}"; irm {raw}/install.ps1 | iex
```

Go back to the latest release by running the installer without `FREAK_RELEASE_TAG`. Only the last {KEEP} dev releases stay downloadable.

[Commits since {previous}](https://github.com/{REPO}/compare/{previous}...{tag})

## Coming in the next release

{changes}"""


def cmd_notes(args) -> int:
    commit = _run("git", "rev-parse", "HEAD").strip()
    text = render_notes(args.version, commit, args.previous, changelog.load_fragments())
    Path(args.output).write_text(text, encoding="utf-8")
    return 0


def cmd_prune(args) -> int:
    for release in dev_releases(list_releases())[KEEP:]:
        print(f"Deleting old dev release {release['tag_name']} (its tag stays)")
        _run("gh", "api", "-X", "DELETE", f"repos/{REPO}/releases/{release['id']}")
    return 0


# --- promotion --------------------------------------------------------------

def promotion_problems(changed: dict[str, list[str]]) -> list[str]:
    """Changes (path -> added and removed lines) that are more than release prep."""
    problems = []
    for path, lines in changed.items():
        allowed = PROMOTION_LINES.get(path)
        if allowed:
            problems += [f"{path}: {line}" for line in lines if not allowed.match(line)]
        elif not any(path == p or (p.endswith("/") and path.startswith(p)) for p in PROMOTION_PATHS):
            problems.append(path)
    return problems


def cmd_check_promotion(args) -> int:
    if not DEV_TAG.match(args.tag):
        raise SystemExit(f"not a dev release tag: {args.tag}")
    base = f"refs/tags/{args.tag}"
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, args.commit], cwd=ROOT).returncode != 0:
        raise SystemExit(f"{args.commit} is not built on top of {args.tag}")
    changed: dict[str, list[str]] = {}
    for path in _run("git", "diff", "--no-renames", "--name-only", base, args.commit).splitlines():
        body = _run("git", "diff", "--no-renames", "-U0", base, args.commit, "--", path).partition("\n@@")[2]
        changed[path] = [line[1:].rstrip("\r") for line in body.splitlines() if line[:1] in ("+", "-")]
    problems = promotion_problems(changed)
    if problems:
        raise SystemExit(f"{args.commit} changes more than release prep on top of {args.tag}:\n- "
                         + "\n- ".join(problems))
    print(f"{args.commit} is {args.tag} plus release prep only")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan")
    plan.add_argument("--manual", action="store_true", help="ignore the three-day interval")
    plan.add_argument("--dry-run", action="store_true", help="nothing will be tagged, so allow changed workflow files")
    plan.set_defaults(run=cmd_plan)
    notes = commands.add_parser("notes")
    notes.add_argument("--version", required=True)
    notes.add_argument("--previous", required=True)
    notes.add_argument("--output", required=True)
    notes.set_defaults(run=cmd_notes)
    commands.add_parser("prune").set_defaults(run=cmd_prune)
    promotion = commands.add_parser("check-promotion")
    promotion.add_argument("tag")
    promotion.add_argument("--commit", default="HEAD")
    promotion.set_defaults(run=cmd_check_promotion)
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
