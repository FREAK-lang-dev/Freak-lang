"""Use the repository's guarded, stage-instrumented V4 benchmark on two trusted local builds."""

import argparse
import json
from pathlib import Path
import resource
import statistics
import sys

import cases

sys.path.insert(0, str(Path.cwd()))
import v4_scale_bench as scale

ORDER = """shape Box { a: int, b: int, c: int, d: int, e: int }
task mark(v: int) -> int {
    say v
    give back v
}
task main() -> int {
    pilot box = Box { d: mark(4), a: mark(1), e: mark(5), c: mark(3) + 10, b: mark(2) }
    say box.a
    say box.b
    say box.c
    say box.d
    say box.e
    give back 0
}
"""
SUITES = {
    "wide": [(k, n) for k in ("fields", "backwards", "literal") for n in (128, 256, 512)],
    "flow": [(k, n) for k in ("branches", "loops") for n in (256, 512, 1024)] + [("words", 256)],
    "controls": [(k, 256) for k in scale.GENERATORS if k != "loops"],
    "repeat": [(k, 256) for k in scale.GENERATORS if k != "loops"] + [("words", 256), ("branches", 512)],
    "verify": [(k, 32) for k in list(scale.GENERATORS) + [
        "order", "example_shapes", "example_aggregates", "example_routes",
        "example_fill_cloneable", "example_drops", "fields", "backwards",
        "literal", "branches", "words", "locals"]],
    "native": [(k, 512) for k in ("fields", "backwards", "literal", "branches", "loops")],
}


def fixture(name, n, checks):
    if name in scale.GENERATORS:
        return scale.GENERATORS[name](n)
    if name == "order":
        return ORDER, 0, "4\n1\n5\n3\n2\n1\n2\n13\n4\n5\n"
    if name.startswith("example_"):
        k = name.removeprefix("example_")
        path = Path("src/compiler/v4/examples") / f"{k}_native.fk"
        return path.read_text(), 0, getattr(checks, "NATIVE_" + k.upper() + "_EXPECTED")
    code = {"literal": 1, "branches": n % 200, "locals": sum(i % 7 for i in range(n)) % 200}
    return cases.gen(name, n), code.get(name, 0), ""


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def checked_manifest(tool):
    manifest = json.loads(tool.with_suffix(".manifest.json").read_text())
    if scale.sha256(tool) != manifest["tool_sha256"] or manifest["profile"]:
        raise ValueError(f"Incorrect or profiled compiler {tool}")
    for path, digest in manifest["runtime_object_hashes"].items():
        if scale.sha256(Path(path)) != digest:
            raise ValueError(f"Runtime object changed {path}")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("suite", choices=SUITES)
    args = parser.parse_args()
    build = scale.load_build(Path.cwd())
    tools = [args.baseline.resolve(), args.candidate.resolve()]
    manifests = [checked_manifest(tool) for tool in tools]
    if manifests[0]["generated_c_sha256"] == manifests[1]["generated_c_sha256"]:
        raise ValueError("Both builds used the same generated compiler C. Unset FREAK_V4_COMPILER and rebuild.")
    for key in ("clang_version", "compiler_flags", "runtime_hashes", "measurement_stages"):
        if manifests[0][key] != manifests[1][key]:
            raise ValueError(f"Compiler manifests disagree on {key}")
    work = args.results.resolve()
    work.mkdir(parents=True, exist_ok=False)
    check_native = args.suite in ("verify", "native")
    repeats = 8 if args.suite == "repeat" else 3
    rows = []
    for j, (name, n) in enumerate(SUITES[args.suite]):
        text, code, out = fixture(name, n, build.checks)
        source = work / f"{name}-{n}.fk"
        source.write_text(text)
        module = None
        pair = []
        for rep in range(1 if check_native else repeats):
            for i in ((0, 1) if (j + rep) % 2 == 0 else (1, 0)):
                path = work / f"{name}-{n}-{rep}-{i}"
                path.mkdir()
                start = cpu()
                row = scale.measure(build, tools[i], source, build.host_target(), 120, 1536, 64,
                                    path, False, manifests[i]["measurement_stages"])
                row.update(cpu=cpu() - start, source_sha256=scale.sha256(source),
                           side=i, rep=rep, shape=name, n=n)
                if row["status"] != "ok":
                    raise RuntimeError(f"{path} failed {row['status']}")
                current = (path / "module.ll").read_bytes()
                row["module_bytes"] = len(current)
                if module is not None and current != module:
                    raise RuntimeError(f"IR mismatch at {path}")
                module = current
                pair.append(row)
                rows.append(row)
        if check_native:
            for row in pair:
                i = row["side"]
                path = work / f"{name}-{n}-0-{i}"
                row["check"] = scale.check_program(build, manifests[i], path, code, out, 180)
                if row["check"] != "pass":
                    raise RuntimeError(f"{path} failed {row['check']}")
        (work / "rows.json").write_text(json.dumps(rows, indent=2))
        times = [statistics.median(r["total"] for r in pair if r["side"] == i) for i in (0, 1)]
        print("MATCH", name, n, *[round(t, 4) for t in times], round(times[0] / times[1], 2), flush=True)


if __name__ == "__main__":
    main()
