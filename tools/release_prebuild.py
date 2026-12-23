"""Release files that were built before the tag.

``.github/workflows/release-prebuild.yml`` builds a release commit without
publishing it. When the tag arrives, ``release.yml`` runs ``find`` to publish
those files instead of building them again. ``assets`` checks that a release
is complete; both workflows use the same list. The process is described in
``docs/releasing.md``.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

REPO = os.environ.get("GITHUB_REPOSITORY", "FREAK-lang-dev/Freak-lang")
WORKFLOW = "release-prebuild.yml"

# The build matrix of release-build.yml: target, archive suffix, binary suffix.
TARGETS = (
    ("linux-x64", ".tar.gz", ""),
    ("linux-arm64", ".tar.gz", ""),
    ("macos-arm64", ".tar.gz", ""),
    ("windows-x64", ".zip", ".exe"),
)
# Artifacts release.yml publishes from: one per target, plus the editors.
ARTIFACTS = frozenset({f"freak-{target}" for target, _, _ in TARGETS} | {"editor-packages"})


def release_assets(version: str) -> list[str]:
    """Every published file, relative to the prepared artifacts directory."""
    assets = [f"freak-{target}{archive}" for target, archive, _ in TARGETS]
    for target, _, exe in TARGETS:
        assets += [f"freak-{target}/{name}-{target}{exe}" for name in ("freak", "hangar")]
    assets += [
        f"editor-packages/freak-vscode-{version}.vsix",
        f"editor-packages/freak-zed-{version}.zip",
        f"editor-packages/freak-vim-{version}.zip",
        f"editor-packages/freak-litexl-{version}.zip",
        "SHA256SUMS",
        "package-manager/freak.rb",
        "package-manager/freak.json",
        "package-manager/winget/FREAK.freak.yaml",
        "package-manager/winget/FREAK.freak.installer.yaml",
        "package-manager/winget/FREAK.freak.locale.en-US.yaml",
    ]
    return assets


def checked_assets(artifacts: Path, version: str) -> list[Path]:
    assets = [artifacts / path for path in release_assets(version)]
    for asset in assets:
        if not asset.is_file() or asset.stat().st_size == 0:
            raise RuntimeError(f"Missing or empty release asset: {asset}")
    # GitHub flattens downloads to their file names.
    if len({asset.name for asset in assets}) != len(assets):
        raise RuntimeError("Expected uniquely named release assets")
    return assets


def successful_runs(runs: list[dict], commit: str) -> list[dict]:
    """Green prebuilds of exactly this commit, newest first.

    A run of the same commit has the tag's own sources and workflow files, so
    it builds what the tag run would, whichever branch it was started from.
    """
    usable = [run for run in runs
              if run["head_sha"] == commit
              and run["event"] in ("push", "workflow_dispatch")
              and run["status"] == "completed" and run["conclusion"] == "success"]
    return sorted(usable, key=lambda run: run["created_at"], reverse=True)


def complete(artifacts: list[dict]) -> bool:
    return ARTIFACTS <= {artifact["name"] for artifact in artifacts if not artifact["expired"]}


def _api(path: str):
    return json.loads(subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout)


def find(commit: str) -> tuple[str, str]:
    """Run id to publish from ("" for none) and one sentence saying why."""
    runs = _api(f"repos/{REPO}/actions/workflows/{WORKFLOW}/runs?head_sha={commit}&per_page=100")["workflow_runs"]
    green = successful_runs(runs, commit)
    for run in green:
        if complete(_api(f"repos/{REPO}/actions/runs/{run['id']}/artifacts?per_page=100")["artifacts"]):
            return str(run["id"]), f"Publishing the files built ahead of time by {run['html_url']}."
    if green:
        return "", "The files built ahead of time have expired; building again."
    return "", f"No finished prebuild of {commit}; building now."


def cmd_find(args) -> int:
    try:
        run_id, summary = find(args.commit)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as error:
        # Building again is always safe, so a failed lookup never stops a release.
        detail = getattr(error, "stderr", None) or repr(error)
        run_id, summary = "", f"Could not look for a prebuild; building now. {' '.join(detail.split())}"
        print("::warning::prebuild lookup failed")
    print(summary)
    for variable, text in (("GITHUB_OUTPUT", f"run_id={run_id}\n"), ("GITHUB_STEP_SUMMARY", summary + "\n")):
        if os.environ.get(variable):
            with open(os.environ[variable], "a", encoding="utf-8") as handle:
                handle.write(text)
    return 0


def cmd_assets(args) -> int:
    for asset in checked_assets(args.artifacts, args.version):
        print(f"{asset.stat().st_size:>12}  {asset.name}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    finder = commands.add_parser("find")
    finder.add_argument("--commit", required=True)
    finder.set_defaults(run=cmd_find)
    assets = commands.add_parser("assets")
    assets.add_argument("--version", required=True)
    assets.add_argument("--artifacts", required=True, type=Path)
    assets.set_defaults(run=cmd_assets)
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
