#!/usr/bin/env python3
"""Reconstruct the native CLI and verify the installed locked V4 command."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

import v3_word_foundation as foundation
from v4_locked_source import materialize
import v4_cli_route


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tracked_inputs(repo: Path) -> dict[str, str]:
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=repo)
    return {os.fsdecode(name): digest(repo / os.fsdecode(name))
            for name in names.split(b"\0") if name}


DEVELOPMENT_SMOKE = """shape Pilot { name: word, kills: int }

task total(lend xs: List<int>) -> int {
    pilot acc = 0
    for each x in xs {
        acc += x
    }
    give back acc
}

task main() -> int {
    pilot ace = Pilot { name: "V4_BUNDLE_OK", kills: 7 }
    pilot kills: List<int> = [3, 4, 5]
    kills.push(ace.kills)
    say ace.name
    say word_from_int(total(lend kills))
    give back 0
}
"""


TLS_PROBE = """extern task freak_tls_live_sessions() -> int

task main() -> int {
    say "V4_TLS_LINKED " + word_from_int(freak_tls_live_sessions())
    give back 0
}
"""


def tls_through_bundle(built: Path, root: Path, env: dict[str, str]) -> str:
    """The bundle links its std::tls units only for a module that declares a
    freak_tls_* symbol. The bundle passes no standard library root, so the
    probe declares a std::tls extern itself (tests/suite 13_tls runs the
    whole module through the V4 parity gate)."""
    print("Verifying the std::tls runtime units through the development bundle", flush=True)
    probe = root / "v4_tls_probe.fk"
    probe.write_text(TLS_PROBE)
    binary = root / "v4_tls_probe"
    compiled = subprocess.run([str(built / "freak-v4"), "build", str(probe), f"--output={binary}"],
                              cwd=root, env=env, timeout=300, capture_output=True, text=True)
    assert compiled.returncode == 0, ("bundled V4 std::tls link failed", compiled.stdout[-4000:], compiled.stderr[-4000:])
    ran = subprocess.run([str(binary)], cwd=root, timeout=60, capture_output=True, text=True)
    printed = ran.stdout.replace("\r", "").split()
    assert ran.returncode == 0 and printed == ["V4_TLS_LINKED", "0"], (ran.returncode, ran.stdout, ran.stderr)
    return "pass"


def development_bundle(cli: Path, repo: Path, output: Path, clang: str) -> dict:
    """Bootstrap the current V4 tree unlocked, as release.yml does, and run it."""
    root = output / "development-bundle"
    root.mkdir(mode=0o700)
    source = root / "v4-source"
    shutil.copytree(repo / "src/compiler/v4", source)
    # Same installed shape the bootstrap contracts use: freak beside runtime/ and std/.
    payload = root / "installed"
    shutil.copytree(repo / "freakc/runtime", payload / "runtime")
    vendor = repo / "third_party/llhttp"
    if vendor.exists():
        shutil.copytree(vendor, payload / "runtime/third_party/llhttp", dirs_exist_ok=True)
    shutil.copytree(repo / "std", payload / "std")
    installed = payload / cli.name
    shutil.copy2(cli, installed)
    env = {**os.environ, "FREAK_HOME": str(payload)}
    print("Verifying unlocked development V4 bundle (release path)", flush=True)
    # Inside FREAK_HOME, where `freak build --v4` looks for the bundle.
    built = payload / "v4"
    result = subprocess.run([str(installed), "bootstrap-v4", f"--source={source}", f"--output={built}"],
                            cwd=root, env=env, timeout=900, capture_output=True, text=True)
    assert result.returncode == 0, ("unlocked bootstrap-v4 failed", result.stdout[-4000:], result.stderr[-4000:])
    for name in ("freak-v4", "freak-v4-engine", "bootstrap-report.json", "runtime-sha256.manifest"):
        assert (built / name).is_file(), f"bootstrap-v4 produced no {name}"
    smoke = root / "v4_smoke.fk"
    smoke.write_text(DEVELOPMENT_SMOKE)
    binary = root / "v4_smoke"
    compiled = subprocess.run([str(built / "freak-v4"), "build", str(smoke), f"--output={binary}"],
                              cwd=root, env=env, timeout=300, capture_output=True, text=True)
    assert compiled.returncode == 0, ("bundled V4 build failed", compiled.stdout[-4000:], compiled.stderr[-4000:])
    ran = subprocess.run([str(binary)], cwd=root, timeout=60, capture_output=True, text=True)
    printed = ran.stdout.replace("\r", "").split()
    assert ran.returncode == 0 and printed == ["V4_BUNDLE_OK", "19"], (ran.returncode, ran.stdout, ran.stderr)
    tls = tls_through_bundle(built, root, env)
    print("Verifying freak build/run/check --v4 through the development bundle", flush=True)
    route = v4_cli_route.verify(installed, env, root / "cli-route", clang)
    crates = [line for line in (repo / "src/compiler/v4/crate-sources.manifest").read_text().splitlines() if line.strip()]
    return {"status": "pass", "crates": len(crates), "cli_route": route["checks"], "tls": tls}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clang", default="clang")
    parser.add_argument("--development-only", action="store_true",
                        help="skip the locked public contracts; build the CLI and the unlocked "
                             "development bundle and run the --v4 route on it (the Linux arm64 lane)")
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    build = output / "reconstruction"
    build.mkdir()
    clang = Path(shutil.which(args.clang) or args.clang).resolve(strict=True)
    started = time.monotonic()
    before = tracked_inputs(repo)
    report = {
        "status": "running",
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip(),
        "tree": subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=repo, text=True).strip(),
        "host": {"os": platform.system(), "machine": platform.machine()},
        "clang": {"path": str(clang), "sha256": digest(clang),
                  "version": subprocess.check_output([str(clang), "--version"], text=True).strip()},
        "tracked_inputs_before": before,
        "commands": [],
    }
    original_run = foundation.run

    def recorded_run(command: list[str], cwd: Path, env: dict[str, str] | None = None, timeout: int = 180):
        result = original_run(command, cwd, env, timeout)
        report["commands"].append({"argv": command, "cwd": str(cwd),
                                   "returncode": result.returncode,
                                   "stdout_sha256": hashlib.sha256(result.stdout.encode()).hexdigest(),
                                   "stderr_sha256": hashlib.sha256(result.stderr.encode()).hexdigest()})
        return result

    foundation.run = recorded_run
    try:
        cli = foundation.build_fresh_cli(clang=str(clang), repo=repo, root=build,
                                         runtime_root=repo / "freakc/runtime")
        report["cli_sha256"] = digest(cli)
        if not args.development_only:
            frozen_source, report["locked_source_profile"] = materialize(repo, output / "locked-source-checkout")
            command = [sys.executable, "-B", "-u", str(repo / "tests/v3_v35_bootstrap_native.py"),
                       str(cli), "--clang", str(clang), "--repo", str(repo),
                       "--source", str(frozen_source), "--git-checkout", str(frozen_source),
                       "--evidence", str(output / "public-contracts.json")]
            print("Verifying installed public locked V4 command", flush=True)
            result = subprocess.run(command, cwd=output, timeout=900)
            report["commands"].append({"argv": command, "cwd": str(output), "returncode": result.returncode})
            if result.returncode:
                raise RuntimeError("installed public bootstrap contracts failed")
        if platform.system() != "Windows":
            # The release bundles today's V4 with an unlocked bootstrap-v4 run,
            # so the development crate order must keep building end to end.
            # (Windows bundle directories need the release job's ACL setup.)
            report["development_bundle"] = development_bundle(cli, repo, output, str(clang))
        report["status"] = "pass"
    except BaseException as error:
        report["status"] = "fail"
        report["error"] = str(error)
        raise
    finally:
        foundation.run = original_run
        report["tracked_inputs_after"] = tracked_inputs(repo)
        report["inputs_unchanged"] = before == report["tracked_inputs_after"]
        report["clang_unchanged"] = report["clang"]["sha256"] == digest(clang)
        if not report["inputs_unchanged"] or not report["clang_unchanged"]:
            report["status"] = "fail"
        report["elapsed_seconds"] = time.monotonic() - started
        (output / "reconstruction.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({key: report[key] for key in ("status", "head", "elapsed_seconds", "inputs_unchanged")}), flush=True)
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
