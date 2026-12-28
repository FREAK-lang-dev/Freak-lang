"""Count procedure entries and loop-condition evaluations in a disposable V4 compiler."""

import argparse
import json
from pathlib import Path
import re
import sys

import cases

sys.path.insert(0, str(Path.cwd()))
import v4_scale_bench as scale


def instrument(code):
    # These are V3.5's emitted C spellings on the audited revision. Number
    # loops per function in source order. The extra terminating check counts.
    names = []
    name, number = "init", 0

    def inject(match):
        nonlocal name, number
        if match[1]:
            name = match[1]
            number = 0
            names.append(name)
            return match[0] + "\n++visits[%d];" % (len(names) - 1)
        number += 1
        names.append(name + "#" + str(number))
        return "while (++visits[%d], " % (len(names) - 1)

    pattern = r"^\w+ __freak_user_(v4_\w+)\([^;\n]*\) \{|^while \("
    body = re.sub(pattern, inject, code, flags=re.M)
    entry = "int main(int argc, char** argv) {"
    if body.count(entry) != 1 or "v4_mir_call_args_payload_at#1" not in names:
        raise RuntimeError("Unexpected V3.5 output format")
    body = body.replace(entry, entry + "\natexit(report_counts);")
    preamble = ("#include <stdio.h>\nstatic unsigned long long visits[%d];\n" % len(names)
                + 'static void report_counts(void){for(int i=0;i<%d;i++)if(visits[i])'
                  'fprintf(stderr,"C %%d %%llu\\n",i,visits[i]);}\n' % len(names))
    return preamble + body, names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("cases", nargs="+", choices=list(scale.GENERATORS) + [
        "locals", "words", "branches", "reverse", "shapes", "names",
        "manywords", "fields", "backwards", "literal"])
    args = parser.parse_args()
    build = scale.load_build(Path.cwd())
    dst = args.output.resolve()
    src = args.compiler_dir.resolve()
    dst.mkdir(parents=True, exist_ok=False)
    code, names = instrument((src / "compiler-measured.c").read_text())
    (dst / "counter.c").write_text(code)
    (dst / "names.json").write_text(json.dumps(names))
    cmd = ["clang", "-O0", "-w", str(dst / "counter.c"), str(src / "runtime/freak_runtime.c"),
           "-I" + str(src / "runtime"), "-lm", "-o", str(dst / "counter")]
    result = scale.guarded_job(build, cmd, dst / "build", "counter build", 180, 1536)
    scale.require_success(result, "counter build")
    for shape in args.cases:
        for n in (64, 128, 256):
            directory = dst / (shape + str(n))
            directory.mkdir()
            source = (scale.GENERATORS[shape](n)[0] if shape in scale.GENERATORS
                      else cases.gen(shape, n))
            (directory / "source.fk").write_text(source)
            cmd = [str(dst / "counter"), str(directory / "source.fk"), build.host_target()]
            result = scale.guarded_job(build, cmd, directory, "counter " + directory.name, 90, 1536)
            scale.require_success(result, directory.name)
            if "v4-errors=0\n" not in result.stdout or "@@V4-MODULE\n" not in result.stdout:
                raise RuntimeError(f"No valid module for {directory}")
            counts = {names[int(i)]: int(value) for i, value in
                      re.findall(r"^C (\d+) (\d+)$", result.stderr, flags=re.M)}
            if not counts:
                raise RuntimeError(f"No counters for {directory}")
            (directory / "counts.json").write_text(json.dumps(counts))


if __name__ == "__main__":
    main()
