#!/usr/bin/env python3
"""Synchronize and validate FREAK's repository-wide release version."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SEMVER = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


def read_version() -> str:
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not SEMVER.fullmatch(version):
        raise SystemExit(f"VERSION is not major.minor.patch: {version!r}")
    return version


BUILD_VERSION = re.compile(r'pilot FREAK_BUILD_VERSION = "([^"]*)"')


def dev_version(version: str) -> str:
    """Return what a build between `version` and the next release reports."""
    major, minor, patch = (int(part) for part in version.split("."))
    return f"{major}.{minor}.{patch + 1}-dev"


def globals_path() -> Path:
    return ROOT / "src" / "compiler" / "v3" / "globals.fk"


def build_version() -> str | None:
    match = BUILD_VERSION.search(globals_path().read_text(encoding="utf-8"))
    return match.group(1) if match else None


def replace_exact(path: Path, pattern: str, replacement: str) -> None:
    original = path.read_text(encoding="utf-8")
    updated, count = re.subn(pattern, replacement, original)
    if count == 0:
        raise SystemExit(f"could not update version contract in {path.relative_to(ROOT)}")
    path.write_text(updated, encoding="utf-8", newline="\n")


def set_version(version: str) -> None:
    if not SEMVER.fullmatch(version):
        raise SystemExit(f"version is not major.minor.patch: {version!r}")
    old_version = read_version()
    (ROOT / "VERSION").write_text(version + "\n", encoding="utf-8", newline="\n")
    replace_exact(
        ROOT / "src" / "compiler" / "v3" / "globals.fk",
        r'pilot FREAK_VERSION = "[0-9]+\.[0-9]+\.[0-9]+"',
        f'pilot FREAK_VERSION = "{version}"',
    )
    replace_exact(
        globals_path(),
        r'pilot FREAK_BUILD_VERSION = "[^"]*"',
        f'pilot FREAK_BUILD_VERSION = "{dev_version(version)}"',
    )
    replace_exact(
        ROOT / "packaging" / "homebrew" / "freak.rb",
        r'version "[0-9]+\.[0-9]+\.[0-9]+"',
        f'version "{version}"',
    )

    scoop_path = ROOT / "packaging" / "scoop" / "freak.json"
    scoop = json.loads(scoop_path.read_text(encoding="utf-8"))
    scoop["version"] = version
    scoop["url"] = f"https://github.com/FREAK-lang-dev/Freak-lang/releases/download/v{version}/freak-windows-x64.zip"
    scoop_path.write_text(json.dumps(scoop, indent=2) + "\n", encoding="utf-8", newline="\n")

    winget_root = ROOT / "packaging" / "winget" / "manifests" / "F" / "FREAK" / "freak"
    source_dir = winget_root / old_version
    target_dir = winget_root / version
    if not target_dir.exists():
        if not source_dir.is_dir():
            raise SystemExit(f"source WinGet manifest directory missing: {source_dir}")
        shutil.copytree(source_dir, target_dir)
    for manifest in target_dir.glob("*.yaml"):
        text = manifest.read_text(encoding="utf-8")
        text = text.replace(old_version, version)
        manifest.write_text(text, encoding="utf-8", newline="\n")

    agents = ROOT / "AGENTS.md"
    replace_exact(
        agents,
        r"Public release: \*\*v[0-9]+\.[0-9]+\.[0-9]+",
        f"Public release: **v{version}",
    )
    replace_exact(
        ROOT / "README.md",
        r"(\[!\[Version\]\(https://img\.shields\.io/badge/)v[0-9]+\.[0-9]+\.[0-9]+",
        rf"\g<1>v{version}",
    )
    replace_exact(
        ROOT / "CLAUDE.md",
        r"(current release \*\*v)[0-9]+\.[0-9]+\.[0-9]+",
        rf"\g<1>{version}",
    )
    check_version(version)
    print(f"FREAK release version synchronized: {version}")


def require(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def check_version(version: str, tag: str | None = None) -> None:
    errors: list[str] = []
    globals_text = (ROOT / "src" / "compiler" / "v3" / "globals.fk").read_text(encoding="utf-8")
    cli_text = (ROOT / "src" / "cli" / "version.fk").read_text(encoding="utf-8")
    require(f'pilot FREAK_VERSION = "{version}"' in globals_text, "FREAK_VERSION differs from VERSION", errors)
    reported = build_version()
    # Unstamped sources report the next patch as a prerelease; only the tagged
    # release workflow stamps the exact release number (see `stamp`).
    allowed = {dev_version(version)} | ({version} if tag is not None else set())
    require(reported in allowed,
            f"FREAK_BUILD_VERSION is {reported!r}; expected {' or '.join(sorted(allowed))}", errors)
    require("pilot FREAKC_VERSION = FREAK_BUILD_VERSION" in globals_text,
            "FREAKC_VERSION does not derive from FREAK_BUILD_VERSION", errors)
    require("pilot CLI_VERSION = FREAK_BUILD_VERSION" in cli_text,
            "CLI_VERSION does not derive from FREAK_BUILD_VERSION", errors)

    homebrew = (ROOT / "packaging" / "homebrew" / "freak.rb").read_text(encoding="utf-8")
    require(f'version "{version}"' in homebrew, "Homebrew version differs from VERSION", errors)
    scoop = json.loads((ROOT / "packaging" / "scoop" / "freak.json").read_text(encoding="utf-8"))
    require(scoop.get("version") == version, "Scoop version differs from VERSION", errors)
    require(f"/v{version}/freak-windows-x64.zip" in scoop.get("url", ""), "Scoop URL differs from VERSION", errors)
    require(
        scoop.get("depends") == "mingw-mstorsjo-llvm-ucrt",
        "Scoop LLVM dependency is not the canonical Scoop Main package",
        errors,
    )

    winget_dir = ROOT / "packaging" / "winget" / "manifests" / "F" / "FREAK" / "freak" / version
    manifests = sorted(winget_dir.glob("*.yaml")) if winget_dir.is_dir() else []
    require(len(manifests) == 3, f"WinGet {version} must contain exactly three manifests", errors)
    for manifest in manifests:
        text = manifest.read_text(encoding="utf-8")
        require(f"PackageVersion: {version}" in text, f"{manifest.name} PackageVersion differs", errors)
        for url_version in re.findall(r"/v([0-9]+\.[0-9]+\.[0-9]+)", text):
            require(url_version == version, f"{manifest.name} release URL differs from VERSION", errors)

    agents_text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    require(f"Public release: **v{version}" in agents_text, "AGENTS.md public release differs from VERSION", errors)
    readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
    require(
        f"[![Version](https://img.shields.io/badge/v{version}-" in readme_text,
        "README.md version badge differs from VERSION",
        errors,
    )
    release_notes = ROOT / "docs" / "releases" / f"v{version}.md"
    if release_notes.is_file():
        notes_text = release_notes.read_text(encoding="utf-8")
        require(notes_text.startswith(f"# FREAK {version}\n"),
                "release notes title differs from VERSION", errors)
        changelog = ROOT / "CHANGELOG.md"
        changelog_text = changelog.read_text(encoding="utf-8") if changelog.is_file() else ""
        require(re.search(rf"^## {re.escape(version)}(\s|$)", changelog_text, re.M) is not None,
                f"CHANGELOG.md has no ## {version} section (tools/changelog.py build)", errors)
        require(f"{version} development candidate" not in readme_text,
                "README.md still calls the release a development candidate", errors)
        prerelease_notes = ROOT / "docs" / "v015-prerelease-notes.md"
        if prerelease_notes.is_file():
            prerelease_text = prerelease_notes.read_text(encoding="utf-8")
            require("historical" in prerelease_text.partition("\n")[0].lower(),
                    "superseded prerelease notes must be marked historical", errors)
            require("This is a draft for the future release" not in prerelease_text,
                    "superseded prerelease notes still declare a future release", errors)
    claude_text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    require(
        f"current release **v{version}" in claude_text,
        "CLAUDE.md current release differs from VERSION",
        errors,
    )
    require(
        "python -u tools/release_version.py set <major.minor.patch>" in claude_text,
        "CLAUDE.md does not document the authoritative release bump command",
        errors,
    )
    require(
        "hardcoded in **two files**" not in claude_text,
        "CLAUDE.md still documents obsolete hand-maintained version mirrors",
        errors,
    )
    if tag is not None:
        require(tag == f"v{version}", f"Git tag {tag!r} must equal v{version}", errors)
    if errors:
        raise SystemExit("release version invariant failed:\n- " + "\n- ".join(errors))


def stamp_release(tag: str) -> None:
    """Make this checkout's build report exactly the tagged release version."""
    version = read_version()
    check_version(version, tag)
    replace_exact(
        globals_path(),
        r'pilot FREAK_BUILD_VERSION = "[^"]*"',
        f'pilot FREAK_BUILD_VERSION = "{version}"',
    )
    check_version(version, tag)
    print(f"FREAK release build stamped: {version}")


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    check = subparsers.add_parser("check")
    check.add_argument("--tag")
    set_parser = subparsers.add_parser("set")
    set_parser.add_argument("version")
    stamp = subparsers.add_parser("stamp")
    stamp.add_argument("--tag", required=True)
    args = parser.parse_args()
    if args.command == "set":
        set_version(args.version)
    elif args.command == "stamp":
        stamp_release(args.tag)
    else:
        version = read_version()
        check_version(version, args.tag)
        print(f"FREAK release version invariant: {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
