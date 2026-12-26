"""Cross-target verifier and exact diagnostic comparisons for local V4 tools."""

import argparse
import hashlib
from pathlib import Path
import shutil

from paired import ORDER, checked_manifest, scale

NEGATIVE = {
    "moved": ("""task consume(text: word) -> int { give back text.length() }
task main() -> int {
    pilot value = "x"
    pilot n = consume(value)
    give back n + consume(value)
}
""", "Meiya refuses a use of an unavailable word binding"),
    "mutable": ("""task exclusive(lend mut first: word, lend second: word) -> int { give back 0 }
task main() -> int {
    pilot mut text = "owned"
    give back exclusive(lend mut text, lend text)
}
""", "Meiya refuses overlapping mutable lends"),
    "missing": ("""shape Item { first: int, second: int }
task main() -> int {
    pilot item = Item { first: 1 }
    give back item.first
}
""", "second"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    tools = [args.baseline.resolve(), args.candidate.resolve()]
    for tool in tools:
        checked_manifest(tool)
    work = args.results.resolve()
    work.mkdir(parents=True, exist_ok=False)
    build = scale.load_build(Path.cwd())
    opt = shutil.which("opt")
    if not opt:
        raise RuntimeError("LLVM opt is required")

    def compare(name, source, triple, extra=(), error=None):
        output = []
        for i, tool in enumerate(tools):
            cmd = [str(tool), str(source), triple, *extra]
            r = scale.guarded_job(build, cmd, work / f"{name}-{i}", name, 120, 1536)
            scale.require_success(r, name)
            output.append(r.stdout)
        if output[0] != output[1]:
            raise RuntimeError(f"Different compiler output in {name}")
        header, marker, module = output[0].partition("@@V4-MODULE\n")
        if error:
            if marker or error not in header or "v4-aborted-after=" not in header:
                raise RuntimeError(f"{name} unexpected rejection {header[:900]}")
            print("REJECT", name, [line for line in header.splitlines() if "|" in line])
        else:
            if "v4-errors=0\n" not in header or not marker:
                raise RuntimeError(f"{name} compilation failed {header[:900]}")
            path = work / (name + ".ll")
            path.write_text(module)
            cmd = [opt, "-passes=verify", "-disable-output", str(path)]
            result = scale.guarded_job(build, cmd, work / (name + "-verify"), name, 90, 1024)
            scale.require_success(result, name)
            print("VERIFY", name, hashlib.sha256(module.encode()).hexdigest())

    source = work / "order.fk"
    source.write_text(ORDER)
    targets = build.checks.NativeLayoutTriples
    for triple in (*targets.BASE, targets.WASM):
        compare(triple, source, triple)
    for name, (text, error) in NEGATIVE.items():
        source = work / (name + ".fk")
        source.write_text(text)
        compare(name, source, build.host_target(), error=error)
    extra = ("unwind", "bootstrap", "std=" + str(Path.cwd() / "std"))
    for name in ("std_prelude_native.fk", "std_prelude_imports/main.fk"):
        source = Path.cwd() / "src/compiler/v4/examples" / name
        compare(name.replace("/", "-"), source, build.host_target(), extra)
    # Characterize the pre-existing glob bug separately from passing semantics.
    (work / "helper.fk").write_text("launch task int_to_hex(n: int) -> int { give back 42 }\n")
    for name, selection in (("named", "{int_to_hex}"), ("glob", "*")):
        source = work / (name + ".fk")
        source.write_text("use helper::" + selection + "\nsay int_to_hex(1)\n")
        error = "name is imported from two modules" if name == "glob" else None
        compare(name, source, build.host_target(), extra, error)


if __name__ == "__main__":
    main()
