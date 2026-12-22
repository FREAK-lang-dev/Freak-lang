"""Public No-Clang Hangar pilot: declared local graph, verified cache, normal edit."""
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

from namespace_support import mount_list, prefix

BASE_ENV = dict(PATH="", LC_ALL="C", LANG="C", FREAK_STD="bundled",
                FREAK_IRBUILDER_TRACE="1", NO_COLOR="1", FREAK_PLAIN="1")
LANE_ENV = dict(BASE_ENV, FREAK_EXPERIMENTAL_ELF="phase2")
COMMAND_MARKERS = ("clang", "clang++", "clang-19", "clang-cl", "cc", "gcc", "g++", "as")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def create_project(root):
    root.mkdir(mode=0o700, parents=True)
    write(root / "hangar.toml", """[project]
name = "app"
version = "1.0.0"
kind = "app"
entry = "main.fk"

[dependencies]
left = { path = "deps/left" }
right = { path = "deps/right" }
""")
    write(root / "main.fk", """use left::{answer as score}
use right::{bonus}
task main() {
    say score() + bonus()
}
""")
    for package, export, value in (("left", "answer", 10), ("right", "bonus", 12)):
        dep = root / "deps" / package
        write(dep / "hangar.toml", f'''[project]
name = "{package}"
version = "1.0.0"
kind = "lib"

[modules]
m = "src/mod.fk"

[exports]
{export} = "m::{export}"

[dependencies]
shared = {{ path = "../shared" }}
''')
        write(dep / "src/mod.fk", f"""use shared::{{step}}
task {export}() -> int {{ give back step() + {value} }}
""")
    common = root / "deps/shared"
    write(common / "hangar.toml", """[project]
name = "shared"
version = "1.0.0"
kind = "lib"

[modules]
m = "src/mod.fk"

[exports]
step = "m::step"
""")
    write(common / "src/mod.fk", "task step() -> int { give back 10 }\n")


def main():
    install = Path(sys.argv[1]).resolve(strict=True)
    work = Path(sys.argv[2]).absolute()
    work.mkdir(mode=0o700)
    mounts = mount_list(install)
    freak = install / "bin/freak"
    rows = []

    def invoke(project, cmd, *, qualified=True, code=0):
        env = LANE_ENV if qualified else BASE_ENV
        start = time.monotonic()
        result = subprocess.run([*prefix(install, project, env, mounts), *cmd],
                                cwd=project, text=True, capture_output=True, timeout=180)
        rows.append(dict(args=list(map(str, cmd)), exit=result.returncode, elapsed_s=time.monotonic()-start,
                         stdout=result.stdout, stderr=result.stderr))
        (work / "evidence.json").write_text(json.dumps(rows, indent=2))
        if code == 0:
            assert result.returncode == 0, rows[-1]
        else:
            assert result.returncode != 0, rows[-1]
        return result.stdout

    verify_namespace = ("import os,shutil; tools=" + repr(COMMAND_MARKERS) +
                        "; assert not any(shutil.which(x) or os.path.lexists('/usr/bin/'+x)"
                        " or os.path.lexists('/bin/'+x) for x in tools)")
    invoke(work, ["/usr/bin/python3", "-I", "-c", verify_namespace])

    def freeze(project):
        invoke(project, [freak.with_name("hangar"), "install", "--offline"], qualified=False)
        lock = project / "hangar.lock"
        snapshot = ".freak/graphs/" + sha(lock) + ".lock"
        assert sha(project / snapshot) == sha(lock)
        return snapshot

    def execute(project, snapshot, value, *, route, hit, strict=False):
        receipt = project / "main.phase2.freak-phase2-receipt"
        artifact = project / "main.phase2"
        evidence = project / "main.phase2.link.json"
        files = (receipt, artifact, evidence)
        before = tuple((sha(p), p.stat().st_ino) for p in files) if hit else None
        opts = ["--strict-borrow"] if strict else []
        raw = invoke(project, [freak, "run", "main.fk", route, "--opt=2", "--lto=off",
                               "--frozen", "--graph-snapshot=" + snapshot, *opts])
        assert f"\n{value}\n" in raw and ("run cache hit" in raw)==hit, raw
        if not hit:
            trace = "irbuilder: irbuilder" if route == "--llvm" else "irbuilder: text (--llvm-text)"
            assert trace in raw, raw
        assert invoke(project, [artifact]) == f"{value}\n"
        if hit:
            assert before == tuple((sha(p), p.stat().st_ino) for p in files)
        proof = json.loads(evidence.read_bytes())
        rec = json.loads(receipt.read_bytes())
        assert rec["artifact"] == proof["artifact"] and rec["artifact"]["sha256"] == sha(artifact)
        assert rec["link_proof"] == sha(evidence) and proof["fingerprint"] == rec["fingerprint"]
        assert proof["package"]["graph_snapshot"] == snapshot
        assert proof["package"]["policy"] == "frozen-local-path-v1"
        return proof["fingerprint"]

    for route in ("--llvm-text", "--llvm"):
        project = work / route.removeprefix("--")
        create_project(project)
        snap = freeze(project)
        # Merely having a manifest does not authorize or change a standalone route.
        bad = invoke(project, [freak, "run", "main.fk", route, "--opt=2", "--lto=off"], code=1)
        assert "Phase 2 ELF" in bad and not (project / "main.phase2").exists()
        first = execute(project,snap,42,route=route,hit=False)
        assert first == execute(project,snap,42,route=route,hit=True)
        if route == "--llvm-text":
            fixed = execute(project,snap,42,route=route,hit=False,strict=True)
            assert fixed != first and fixed == execute(project,snap,42,route=route,hit=True,strict=True)
        # Ordinary edit to an actual transitive dependency. A frozen snapshot
        # deliberately cannot take it; update with ordinary Hangar then rerun.
        edited = project / "deps/shared/src/mod.fk"
        write(edited, "task step() -> int { give back 11 }\n")
        bad = invoke(project, [freak, "run", "main.fk", route, "--opt=2", "--lto=off", "--frozen",
                               "--graph-snapshot=" + snap], code=1)
        assert "Package error: frozen source input tree changed" in bad, bad
        assert "run cache hit" not in bad and "\n42\n" not in bad and "\n44\n" not in bad
        snap2 = freeze(project)
        assert snap2 != snap
        changed = execute(project,snap2,44,route=route,hit=False)
        assert changed != first and changed == execute(project,snap2,44,route=route,hit=True)
        build_only = work / (route.removeprefix("--") + "-build")
        create_project(build_only)
        build_snap = freeze(build_only)
        built = invoke(build_only, [freak, "build", "main.fk", route, "--opt=2", "--lto=off",
                                     "--frozen", "--graph-snapshot=" + build_snap])
        trace = "irbuilder: irbuilder" if route == "--llvm" else "irbuilder: text (--llvm-text)"
        assert trace in built, built
        built_proof = json.loads((build_only / "main.phase2.link.json").read_bytes())
        assert built_proof["artifact"]["sha256"] == sha(build_only / "main.phase2")
        assert built_proof["package"]["graph_snapshot"] == build_snap
        assert built_proof["package"]["policy"] == "frozen-local-path-v1"
        assert invoke(build_only, [build_only / "main.phase2"]) == "42\n"
        assert not (build_only / "main.phase2.freak-phase2-receipt").exists()
        print(route, "diamond graph: exact output, cold/warm, frozen refusal, cold/warm after explicit update",
              flush=True)


if __name__ == "__main__":
    main()
