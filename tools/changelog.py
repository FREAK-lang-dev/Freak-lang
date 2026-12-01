#!/usr/bin/env python3
"""Changelog fragments for FREAK releases.

Every pull request that changes something users can see adds one fragment
per change under ``changelog.d/``. At release time the fragments become the
``## X.Y.Z`` section of the root ``CHANGELOG.md``; the short announcement in
``docs/releases/vX.Y.Z.md`` stays hand-written. Format and rules:
``changelog.d/README.md``.

    python -u tools/changelog.py check [--files changed.txt] [--labels a,b]
    python -u tools/changelog.py status [--open] [--output FILE]
    python -u tools/changelog.py audit v0.16.0 origin/main
    python -u tools/changelog.py build 0.16.1 --codename "Name" [--date YYYY-MM-DD] [--dry-run]

``check`` only ever warns (exit 0) unless ``--strict`` is given. Standard
library only; ``gh`` is needed for PR lookups in ``status --open``, ``audit``
and ``build``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRAGMENT_DIR = ROOT / "changelog.d"
CHANGELOG = ROOT / "CHANGELOG.md"
REPO = "FREAK-lang-dev/Freak-lang"
OWNER = "FREAK-lang-dev"
NO_CHANGELOG_LABEL = "no-changelog"

# Order is the order of sections in CHANGELOG.md. Empty sections are omitted.
CATEGORIES: dict[str, str] = {
    "language": "Language and syntax",
    "v35": "V3.5 compiler",
    "v4": "V4 / Project 00-Unit",
    "runtime": "Runtime",
    "std": "Standard library",
    "apis": "New and stabilized APIs",
    "targets": "Compilation targets and platform support",
    "hangar": "Hangar",
    "tooling": "CLI and developer tooling",
    "editors": "Editor integration",
    "perf": "Performance",
    "security": "Security",
    "fixes": "Bug fixes",
    "compat": "Compatibility and migration",
    "limitations": "Known limitations",
}
HEADER_KEYS = {"category", "pr", "issues", "refs", "compat", "perf"}

# Paths whose changes reach users. A PR touching only other paths (CI,
# tests, benchmarks, docs owned by Freak-docs, planning files) needs no
# fragment. ``check`` only warns, so this list errs on the side of asking.
SHIPPED_PREFIXES = ("src/", "freakc/", "std/", "packaging/", "install.sh", "install.ps1")

REF = re.compile(r"^(?:([A-Za-z0-9_.-]+))?#([0-9]+)$")
LINK = re.compile(r"\]\(|https?://|`[^`]*\.(?:md|py|json)`")


@dataclass
class Fragment:
    path: Path
    category: str = ""
    pr: int | None = None
    issues: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)
    compat: str = ""
    perf: str = ""
    body: str = ""
    errors: list[str] = field(default_factory=list)


def _split_list(value: str) -> list[str]:
    return [part.strip() for part in value.replace(";", ",").split(",") if part.strip()]


def _norm_ref(raw: str) -> str:
    raw = raw.strip()
    return raw if "#" in raw else f"#{raw}"


def parse_fragment(path: Path) -> Fragment:
    frag = Fragment(path=path)
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    head, sep, body = text.partition("\n---\n")
    if not sep:
        frag.errors.append("missing the '---' line between header and text")
        return frag
    for number, line in enumerate(head.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, colon, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if not colon or key not in HEADER_KEYS:
            frag.errors.append(f"header line {number}: unknown key {key!r}")
            continue
        if key == "category":
            frag.category = value
        elif key == "pr":
            if not value.lstrip("#").isdigit():
                frag.errors.append(f"pr must be a number, got {value!r}")
            else:
                frag.pr = int(value.lstrip("#"))
        elif key == "issues":
            frag.issues = [_norm_ref(v) for v in _split_list(value)]
        elif key == "refs":
            frag.refs = [_norm_ref(v) for v in _split_list(value)]
        elif key == "compat":
            frag.compat = value
        elif key == "perf":
            frag.perf = value
    frag.body = body.strip()
    if frag.category not in CATEGORIES:
        frag.errors.append(f"category must be one of {', '.join(CATEGORIES)} (got {frag.category!r})")
    if frag.category == "compat":
        frag.errors.append("use 'compat:' on the fragment of the change itself, not category compat")
    if not frag.body:
        frag.errors.append("the text under '---' is empty")
    if frag.perf and not LINK.search(frag.perf):
        frag.errors.append("perf must point at its evidence (a link or a bench file)")
    for ref in frag.issues + frag.refs:
        if not REF.match(ref):
            frag.errors.append(f"bad reference {ref!r}; use 123, #123 or repo#123")
    return frag


def load_fragments(directory: Path | None = None) -> list[Fragment]:
    directory = directory or FRAGMENT_DIR
    if not directory.is_dir():
        return []
    return [parse_fragment(p) for p in sorted(directory.glob("*.md")) if p.name.lower() != "readme.md"]


def ref_link(ref: str, kind: str = "issues") -> str:
    match = REF.match(ref)
    if not match:
        return ref
    repo, number = match.groups()
    full = f"{OWNER}/{repo}" if repo else REPO
    label = f"{repo}#{number}" if repo else f"#{number}"
    return f"[{label}](https://github.com/{full}/{kind}/{number})"


def entry_refs(frag: Fragment) -> str:
    links = []
    if frag.pr is not None:
        links.append(ref_link(f"#{frag.pr}", "pull"))
    links += [ref_link(r, "pull") for r in frag.refs]
    links += [ref_link(r) for r in frag.issues]
    return f" ({', '.join(links)})" if links else ""


def _bullet(text: str) -> str:
    lines = text.strip().splitlines()
    return "\n".join(["- " + lines[0]] + ["  " + ln if ln.strip() else "" for ln in lines[1:]])


def render_section(version: str, fragments: list[Fragment], codename: str = "",
                   date: str = "", announcement: str = "") -> str:
    title = f"## {version}" + (f' "{codename}"' if codename else "")
    out = [title, ""]
    meta = []
    if date:
        meta.append(f"Released {date}.")
    if announcement:
        meta.append(f"Announcement: [{announcement}]({announcement}).")
    if meta:
        out += [" ".join(meta), ""]
    grouped: dict[str, list[str]] = {key: [] for key in CATEGORIES}
    for frag in fragments:
        text = frag.body
        if frag.perf:
            text += f" Measured: {frag.perf}"
        grouped[frag.category].append(_bullet(text + entry_refs(frag)))
        if frag.compat:
            grouped["compat"].append(_bullet(frag.compat + entry_refs(frag)))
    for key, title in CATEGORIES.items():
        if grouped[key]:
            out += [f"### {title}", ""] + grouped[key] + [""]
    return "\n".join(out).rstrip() + "\n"


def insert_section(changelog_text: str, section: str, version: str) -> str:
    if re.search(rf"^## {re.escape(version)}(\s|$)", changelog_text, re.M):
        raise SystemExit(f"CHANGELOG.md already has a ## {version} section")
    match = re.search(r"^## ", changelog_text, re.M)
    if not match:
        return changelog_text.rstrip() + "\n\n" + section
    return changelog_text[: match.start()] + section + "\n" + changelog_text[match.start():]


# --- git / gh helpers -------------------------------------------------------

def _run(args: list[str]) -> str:
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True).stdout


def _gh_json(path: str):
    return json.loads(_run(["gh", "api", path]))


def infer_pr(frag: Fragment) -> int | None:
    """PR that added the fragment: latest commit adding it, then GitHub's commit->PR link."""
    try:
        rel = frag.path.relative_to(ROOT).as_posix()
        shas = _run(["git", "log", "--diff-filter=A", "--format=%H", "--", rel]).split()
        if not shas:
            return None
        # git log is newest first; a reused slug must map to its latest addition.
        pulls = _gh_json(f"repos/{REPO}/commits/{shas[0]}/pulls")
        merged = [p["number"] for p in pulls if p.get("merged_at")]
        return merged[0] if merged else (pulls[0]["number"] if pulls else None)
    except (subprocess.CalledProcessError, OSError, ValueError, KeyError):
        return None


def _is_ancestor(commit: str, ref: str) -> bool:
    """git merge-base --is-ancestor, but a missing object aborts instead of reading as 'no'."""
    probe = subprocess.run(["git", "merge-base", "--is-ancestor", commit, ref], cwd=ROOT,
                           capture_output=True, text=True)
    if probe.returncode in (0, 1):
        return probe.returncode == 0
    raise SystemExit(f"cannot audit: git could not compare {commit} with {ref} "
                     f"({probe.stderr.strip() or probe.returncode}). Fetch full history "
                     "(git fetch --unshallow origin) and try again.")


def merged_prs_in_range(base: str, head: str) -> list[dict]:
    for ref in (base, head):
        if subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], cwd=ROOT,
                          capture_output=True).returncode != 0:
            raise SystemExit(f"cannot audit: {ref!r} is not a commit in this checkout")
    found = []
    page = 0
    while True:  # every closed PR: update order says nothing about the commit range
        page += 1
        batch = _gh_json(f"repos/{REPO}/pulls?state=closed&base=main&sort=updated"
                         f"&direction=desc&per_page=100&page={page}")
        if not batch:
            break
        for pr in batch:
            sha = pr.get("merge_commit_sha")
            if not pr.get("merged_at") or not sha:
                continue
            if _is_ancestor(sha, head) and not _is_ancestor(sha, base):
                found.append(pr)
    return sorted(found, key=lambda p: p["number"])


GITHUB_PR_FILES_LIMIT = 3000  # GitHub lists at most this many files per PR


def pr_files(number: int, include_removed: bool = True) -> list[str]:
    """Every file a PR changed; raises SystemExit if GitHub's listing limit truncates it."""
    files: list[str] = []
    page = 0
    while True:
        page += 1
        batch = _gh_json(f"repos/{REPO}/pulls/{number}/files?per_page=100&page={page}")
        files += [f["filename"] for f in batch if include_removed or f.get("status") != "removed"]
        if len(batch) < 100:
            return files
        if len(files) >= GITHUB_PR_FILES_LIMIT:
            raise SystemExit(f"cannot audit #{number}: GitHub lists only its first "
                             f"{GITHUB_PR_FILES_LIMIT} files; check it by hand")


def is_fragment_path(path: str) -> bool:
    """A changelog.d/*.md entry; README.md and next.toml are not fragments."""
    return (path.startswith("changelog.d/") and path.count("/") == 1 and path.endswith(".md")
            and path.lower() != "changelog.d/readme.md")


def needs_fragment(paths: list[str]) -> list[str]:
    return [p for p in paths if p.startswith(SHIPPED_PREFIXES)]


# --- commands ---------------------------------------------------------------

def cmd_check(args) -> int:
    problems = 0
    for frag in load_fragments():
        for err in frag.errors:
            problems += 1
            print(f"::warning file=changelog.d/{frag.path.name}::changelog fragment: {err}")
    labels = {s.strip() for s in (args.labels or "").split(",") if s.strip()}
    if args.files and Path(args.files).is_file():
        changed = [ln.strip() for ln in Path(args.files).read_text(encoding="utf-8").splitlines() if ln.strip()]
        # A fragment the PR deleted doesn't count: it must still be in the checkout.
        has_fragment = any(is_fragment_path(p) and (ROOT / p).is_file() for p in changed)
        shipped = needs_fragment(changed)
        if shipped and not has_fragment and NO_CHANGELOG_LABEL not in labels:
            problems += 1
            print("::warning title=No changelog fragment::This PR changes shipped files "
                  f"({', '.join(shipped[:3])}{', ...' if len(shipped) > 3 else ''}) without a "
                  "changelog.d/ fragment. Add one (see changelog.d/README.md) or label the PR "
                  f"'{NO_CHANGELOG_LABEL}' if users won't notice the change.")
    print(f"changelog check: {problems} warning(s)")
    return 1 if (args.strict and problems) else 0


def _load_plan() -> dict:
    plan_file = FRAGMENT_DIR / "next.toml"
    if not plan_file.is_file():
        return {}
    try:  # stdlib from Python 3.11; only `status` needs it
        import tomllib as toml_reader
    except ModuleNotFoundError:
        try:
            import tomli as toml_reader  # type: ignore[no-redef]
        except ModuleNotFoundError:
            raise SystemExit("reading changelog.d/next.toml needs Python 3.11+ or the tomli package")
    return toml_reader.loads(plan_file.read_text(encoding="utf-8"))


def _plan_lines(items: list[dict]) -> list[str]:
    lines = []
    for item in items:
        refs = ", ".join(ref_link(_norm_ref(r)) if REF.match(_norm_ref(r)) else r for r in item.get("refs", []))
        note = f" {item['note']}" if item.get("note") else ""
        text = f"{item['title']}{f' ({refs})' if refs else ''}"
        lines.append(f"- {text}{'' if text.endswith(('.', '!', '?')) else '.'}{note}")
    return lines


def cmd_status(args) -> int:
    fragments = load_fragments()
    plan = _load_plan()
    version = plan.get("version", "next")
    out = [f"# FREAK {version}: changelog in progress", "",
           ("Generated by `tools/changelog.py status`. Only the **Merged** part can be "
            "published; everything else is planning."), "", "## Merged", ""]
    good = [f for f in fragments if not f.errors]
    if good:
        for f in good:
            f.pr = f.pr or (infer_pr(f) if args.open else None)
        out.append(render_section(version, good).split("\n", 2)[2])
    else:
        out.append("Nothing yet.\n")
    in_progress = list(plan.get("in_progress", []))
    if args.open:
        for pr in _gh_json(f"repos/{REPO}/pulls?state=open&per_page=100"):
            frags = [f for f in pr_files(pr["number"], include_removed=False) if is_fragment_path(f)]
            if frags:
                in_progress.append({"title": pr["title"], "refs": [f"#{pr['number']}"],
                                    "note": f"Adds {len(frags)} fragment(s)."})
    for key, title in (("in_progress", "In progress"), ("proposed", "Proposed"), ("deferred", "Deferred")):
        items = in_progress if key == "in_progress" else plan.get(key, [])
        out += [f"## {title}", ""] + (_plan_lines(items) or ["Nothing listed."]) + [""]
    text = "\n".join(out).rstrip() + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def cmd_audit(args) -> int:
    missing = 0
    for pr in merged_prs_in_range(args.base, args.head):
        labels = {lab["name"] for lab in pr.get("labels", [])}
        if NO_CHANGELOG_LABEL in labels:
            continue
        files = pr_files(pr["number"])
        kept = pr_files(pr["number"], include_removed=False)
        if any(is_fragment_path(f) for f in kept) or not needs_fragment(files):
            continue
        missing += 1
        print(f"#{pr['number']}\t{pr['title']}")
    print(f"{missing} merged PR(s) change shipped files with no fragment and no '{NO_CHANGELOG_LABEL}' label")
    return 0


def cmd_build(args) -> int:
    fragments = load_fragments()
    bad = [f for f in fragments if f.errors]
    if bad:
        for f in bad:
            print(f"{f.path.name}: {'; '.join(f.errors)}", file=sys.stderr)
        return 1
    for frag in fragments:
        if frag.pr is None:
            frag.pr = infer_pr(frag)
            if frag.pr is None:
                print(f"warning: no PR found for {frag.path.name}; add 'pr:'", file=sys.stderr)
    date = args.date or _dt.date.today().isoformat()
    announcement = f"docs/releases/v{args.version}.md"
    section = render_section(args.version, fragments, args.codename, date, announcement)
    if args.dry_run:
        sys.stdout.write(section)
        return 0
    CHANGELOG.write_text(insert_section(CHANGELOG.read_text(encoding="utf-8"), section, args.version),
                         encoding="utf-8")
    for frag in fragments:
        frag.path.unlink()
    print(f"wrote ## {args.version} to CHANGELOG.md from {len(fragments)} fragment(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="validate fragments; warn when a PR lacks one")
    check.add_argument("--files", help="file listing the PR's changed paths, one per line")
    check.add_argument("--labels", help="comma-separated PR labels")
    check.add_argument("--strict", action="store_true", help="exit 1 on any warning")
    status = sub.add_parser("status", help="render the accumulating next-release changelog")
    status.add_argument("--open", action="store_true", help="also list open PRs that add fragments (uses gh)")
    status.add_argument("--output")
    audit = sub.add_parser("audit", help="merged PRs in BASE..HEAD with no fragment or label (uses gh)")
    audit.add_argument("base")
    audit.add_argument("head")
    build = sub.add_parser("build", help="write ## VERSION into CHANGELOG.md and consume fragments")
    build.add_argument("version")
    build.add_argument("--codename", default="")
    build.add_argument("--date")
    build.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    return {"check": cmd_check, "status": cmd_status, "audit": cmd_audit, "build": cmd_build}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
