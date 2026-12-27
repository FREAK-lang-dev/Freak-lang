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
import v4_compiler_choice
import launcher_places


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


def tls_through_bundle(built: Path, repo: Path, root: Path, env: dict[str, str]) -> str:
    """The bundle passes the install's std root and links its std::tls units
    only for a module that needs them: suite 13_tls (loopback client and
    server, `use std::tls` and `use std::crypto`) must build and match V3."""
    print("Verifying std::tls through the development bundle", flush=True)
    program = repo / "tests/suite/13_tls.fk"
    binary = root / "v4_tls"
    compiled = subprocess.run([str(built / "freak-v4"), "build", str(program), f"--output={binary}",
                               "--bootstrap-root"],
                              cwd=root, env=env, timeout=300, capture_output=True, text=True)
    assert compiled.returncode == 0, ("bundled V4 std::tls build failed", compiled.stdout[-4000:], compiled.stderr[-4000:])
    ran = subprocess.run([str(binary)], cwd=root, timeout=120, capture_output=True, text=True)
    expected = (repo / "tests/suite/13_tls.expected").read_text(encoding="utf-8")
    assert ran.returncode == 0 and ran.stdout.replace("\r", "") == expected, (ran.returncode, ran.stdout[-2000:], ran.stderr[-2000:])
    return "pass"


# The CI-only build of `freak build --v4` without Clang (B3): the launcher
# hands the module and the packaged runtime objects to freak_lb_build when
# FREAK_V4_BUILD_DRIVER names it. FREAK_CLANG points at a stand-in that
# records any call and fails, so the build proves no Clang links it.
def build_driver_route(installed: Path, env: dict[str, str], root: Path, build_driver: Path) -> list[str]:
    work = root / "build-driver-route"
    work.mkdir()
    marker = work / "clang-was-called"
    poison = work / "no-clang.sh"
    poison.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{marker}"\nexit 97\n', encoding="utf-8")
    poison.chmod(0o700)
    (work / "ok.fk").write_text(DRIVER_PROGRAM, encoding="utf-8")
    route_env = {**env, "FREAK_V4_BUILD_DRIVER": str(build_driver), "FREAK_CLANG": str(poison), "NO_COLOR": "1"}
    checks = []
    built = subprocess.run([str(installed), "build", "ok.fk", "--v4", "-o", "ok"], cwd=work, env=route_env,
                           timeout=600, capture_output=True, text=True)
    assert built.returncode == 0, ("build --v4 with freak_lb_build failed", built.stdout[-4000:], built.stderr[-4000:])
    assert not marker.exists(), ("the launcher called Clang although freak_lb_build was set", marker.read_text())
    ran = subprocess.run([str(work / "ok")], cwd=work, timeout=60, capture_output=True, text=True)
    assert ran.returncode == 3 and ran.stdout == "V4_NO_CLANG_OK 19\n", (ran.returncode, ran.stdout, ran.stderr)
    checks.append("build --v4 with FREAK_V4_BUILD_DRIVER: no Clang called, program runs")
    result = subprocess.run([str(installed), "run", "ok.fk", "--v4"], cwd=work, env=route_env,
                            timeout=600, capture_output=True, text=True)
    assert result.returncode == 3 and "V4_NO_CLANG_OK 19" in result.stdout, (result.returncode, result.stdout[-2000:],
                                                                              result.stderr[-2000:])
    assert not marker.exists(), ("freak run --v4 called Clang although freak_lb_build was set", marker.read_text())
    checks.append("run --v4 with FREAK_V4_BUILD_DRIVER: no Clang called, exit status and stdout")
    refused = subprocess.run([str(installed), "build", "ok.fk", "--v4", "--opt=3", "-o", "fast"], cwd=work,
                             env=route_env, timeout=600, capture_output=True, text=True)
    assert refused.returncode != 0 and "packaged-objects profile" in refused.stdout + refused.stderr, (
        refused.returncode, refused.stdout[-2000:], refused.stderr[-2000:])
    assert not marker.exists(), ("a refused profile fell back to Clang", marker.read_text())
    checks.append("other profiles with FREAK_V4_BUILD_DRIVER are refused by name, never sent to Clang")
    return checks


DRIVER_PROGRAM = """task square(x: int) -> int {
    give back x * x
}

task main() -> int {
    say "V4_NO_CLANG_OK " + word_from_int(square(4) + 3)
    give back 3
}
"""


def own(path: Path) -> None:
    """Make a folder the user's own on Windows, as the release job does: the
    bootstrap writes only there, and a CI token makes Administrators the owner."""
    if os.name == "nt":
        user = subprocess.check_output(["whoami"], text=True).strip()
        launcher_places.icacls(path, "/setowner", user)
        launcher_places.icacls(path, "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F",
                               "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F")


def development_bundle(cli: Path, repo: Path, output: Path, clang: str, build_driver: Path | None = None,
                       build_driver_only: bool = False) -> dict:
    """Bootstrap the current V4 tree unlocked, as release.yml does, and run it."""
    suffix = ".exe" if os.name == "nt" else ""
    root = output / "development-bundle"
    root.mkdir(mode=0o700)
    own(root)
    # A checkout of its own, so the bundle must name this HEAD and not the pin
    # in bootstrap.toml. The changed file outside src/compiler/v4 stands for
    # the generated files a release build leaves elsewhere in its checkout.
    checkout = root / "v4-checkout"
    source = checkout / "src/compiler/v4"
    shutil.copytree(repo / "src/compiler/v4", source)
    generated = checkout / "generated.txt"
    generated.write_text("before\n", encoding="utf-8")
    git = ["git", "-C", str(checkout), "-c", "user.name=FREAK CI", "-c", "user.email=ci@example.invalid",
           "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "V4 sources"], check=True)
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    generated.write_text("after\n", encoding="utf-8")
    # The shape of an install: freak beside runtime/, std/ and templates/.
    payload = root / "installed"
    shutil.copytree(repo / "freakc/runtime", payload / "runtime")
    vendor = repo / "third_party/llhttp"
    if vendor.exists():
        shutil.copytree(vendor, payload / "runtime/third_party/llhttp", dirs_exist_ok=True)
    shutil.copytree(repo / "std", payload / "std")
    shutil.copytree(repo / "templates", payload / "templates")
    installed = payload / cli.name
    shutil.copy2(cli, installed)
    env = {**os.environ, "FREAK_HOME": str(payload)}
    print("Verifying unlocked development V4 bundle (release path)", flush=True)
    # Inside FREAK_HOME, where `freak build --v4` looks for the bundle.
    own(payload)
    built = payload / "v4"
    result = subprocess.run([str(installed), "bootstrap-v4", f"--source={source}", f"--output={built}"],
                            cwd=root, env=env, timeout=900, capture_output=True, text=True)
    assert result.returncode == 0, ("unlocked bootstrap-v4 failed", result.stdout[-4000:], result.stderr[-4000:])
    for name in ("freak-v4" + suffix, "freak-v4-engine" + suffix, "bootstrap-report.json", "runtime-sha256.manifest"):
        assert (built / name).is_file(), f"bootstrap-v4 produced no {name}"
    named = json.loads((built / "bootstrap-report.json").read_text(encoding="utf-8"))["source_commit"]
    assert named == head, ("unlocked bootstrap-v4 names the wrong source commit", named, head)
    smoke = root / "v4_smoke.fk"
    smoke.write_text(DEVELOPMENT_SMOKE)
    binary = root / ("v4_smoke" + suffix)
    launcher = built / ("freak-v4" + suffix)
    compiled = subprocess.run([str(launcher), "build", str(smoke), f"--output={binary}"],
                              cwd=root, env=env, timeout=300, capture_output=True, text=True)
    assert compiled.returncode == 0, ("bundled V4 build failed", compiled.stdout[-4000:], compiled.stderr[-4000:])
    ran = subprocess.run([str(binary)], cwd=root, timeout=60, capture_output=True, text=True)
    printed = ran.stdout.replace("\r", "").split()
    assert ran.returncode == 0 and printed == ["V4_BUNDLE_OK", "19"], (ran.returncode, ran.stdout, ran.stderr)
    report: dict = {"status": "pass"}
    if build_driver is not None:
        print("Verifying freak build/run --v4 with freak_lb_build (no Clang)", flush=True)
        report["build_driver"] = build_driver_route(installed, env, root, build_driver)
        for check in report["build_driver"]:
            print("ok  " + check, flush=True)
    if build_driver_only:
        return report
    report["places"] = launcher_places.verify(launcher, env, root / "places")
    if os.name == "nt":
        # The TLS and CLI route checks are POSIX tests. This one covers what a
        # Windows user types: files, projects, new projects and `freak test`.
        print("Verifying the default compiler through the development bundle", flush=True)
        report["compiler_choice"] = v4_compiler_choice.verify(
            installed, {**env, "FREAK_CLANG": clang}, root / "choice")
        return report
    report["tls"] = tls_through_bundle(built, repo, root, env)
    print("Verifying freak build/run/check --v4 through the development bundle", flush=True)
    report["cli_route"] = v4_cli_route.verify(installed, env, root / "cli-route", clang)["checks"]
    crates = [line for line in (repo / "src/compiler/v4/crate-sources.manifest").read_text().splitlines() if line.strip()]
    report["crates"] = len(crates)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clang", default="clang")
    parser.add_argument("--development-only", action="store_true",
                        help="skip the locked public contracts; build the CLI and the unlocked "
                             "development bundle and run the --v4 route on it (the Linux arm64 lane)")
    parser.add_argument("--build-driver", type=Path, default=None, metavar="FREAK_LB_BUILD",
                        help="with --development-only: also build and run through freak_lb_build (no Clang; "
                             "build_llvm_bridge.py --build-driver makes it)")
    parser.add_argument("--build-driver-only", action="store_true",
                        help="with --build-driver: skip the std::tls and CLI route checks (the bridge job's step)")
    args = parser.parse_args()
    if (args.build_driver is not None or args.build_driver_only) and not args.development_only:
        parser.error("--build-driver needs --development-only")
    if args.build_driver_only and args.build_driver is None:
        parser.error("--build-driver-only needs --build-driver")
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
        # The release bundles today's V4 with an unlocked bootstrap-v4 run,
        # so the development crate order must keep building end to end.
        report["development_bundle"] = development_bundle(
            cli, repo, output, str(clang),
            build_driver=args.build_driver.resolve(strict=True) if args.build_driver else None,
            build_driver_only=args.build_driver_only)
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
