#!/usr/bin/env python3
"""Coordinate the checked ABI-1 library build behind freak runtime compile."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import tempfile

if sys.version_info < (3, 10):
    sys.exit("freak runtime compile: system Python 3.10 or later is required")

# The installed CLI invokes Python with -I -S. Load the exact sibling without
# adding its directory to sys.path or allowing a project's module to shadow it.
_spec = importlib.util.spec_from_file_location("admit", Path(__file__).with_name("admit.py"))
admit = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = admit
_spec.loader.exec_module(admit)

TARGET = "x86_64-unknown-linux-gnu"
SCHEMA = "runtime2freak-r1.5-plan-v1"
FACTS_HEADER = "FREAK-RUNTIME-LIBRARY-ABI-1"
MODULE = re.compile(r"[a-z][a-z0-9_]{0,11}\Z")
SYMBOL = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,79}\Z")
SOURCE_LIMIT = 128 * 1024
FACTS_LIMIT = 32 * 1024
ABI = {"i64": "i64", "opaque_const_ptr": "opaque-const*"}
C_COMPILER = Path("/usr/bin/gcc")
EMBEDDED = {"llvm": "embedded-text", "irbuilder": "native-irbuilder"}


class BuildError(ValueError):
    """No requested archive was published."""


def need(condition, reason):
    if not condition:
        raise BuildError(reason)


def bounded_bytes(path, limit):
    flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        a = os.fstat(stream.fileno())
        need(stat.S_ISREG(a.st_mode) and 0 < a.st_size <= limit,
             f"{path.name}: expected a bounded regular file")
        data = stream.read(a.st_size + 1)
        b = os.fstat(stream.fileno())
        need(len(data) == a.st_size and (a.st_dev, a.st_ino, a.st_size, a.st_mtime_ns, a.st_ctime_ns)
             == (b.st_dev, b.st_ino, b.st_size, b.st_mtime_ns, b.st_ctime_ns),
             f"{path.name}: file changed while reading")
    return data


def facts(raw):
    """Interpret the compiled front end's emitted ABI, never user claims."""
    try:
        text = raw.decode("ascii")
    except UnicodeError as exc:
        raise BuildError("compiler ABI facts are not ASCII") from exc
    rows = text.split("\n")
    need(3 <= len(rows) <= 66 and rows[0] == FACTS_HEADER and rows[-1] == "",
         "invalid compiler ABI facts header, count, or termination")
    result = {"exports": {}, "imports": {}}
    seen = set()
    for row in rows[1:-1]:
        fields = row.split("|")
        need(len(fields) == 4, "invalid compiler ABI fact record")
        direction, symbol, ret, raw_args = fields
        need(direction in ("export", "import") and SYMBOL.fullmatch(symbol)
             and symbol not in seen, f"invalid or duplicate ABI symbol: {symbol}")
        args = raw_args.split(",") if raw_args else []
        need(ret == "i64" and len(args) <= 6 and all(item in ABI for item in args),
             f"unsupported ABI fact for {symbol}")
        seen.add(symbol)
        result[direction+"s"][symbol] = ABI[ret] + "(" + ",".join(ABI[t] for t in args) + ")"
    need(result["exports"], "runtime module needs an explicit export")
    return result


def plan_for_modules(contracts):
    """Resolve declaration edges only between exact in-archive providers."""
    providers = {}
    for filename, contract in sorted(contracts.items()):
        for symbol in contract["exports"]:
            need(symbol not in providers, f"duplicate export: {symbol}")
            providers[symbol] = filename
    modules = []
    for filename, contract in sorted(contracts.items()):
        imports = {}
        for name, abi in contract["imports"].items():
            need(name in providers, f"unresolved declared import: {name}")
            imports[name] = {"provider": providers[name], "abi": abi}
        modules.append(dict(object=filename, exports=contract["exports"], imports=imports))
    plan = dict(schema=SCHEMA, target=TARGET, modules=modules)
    admit.validate_plan(plan)
    return plan


def run(argv, cwd, env):
    proc = subprocess.run([str(x) for x in argv], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=100, check=False)
    if proc.returncode:
        output = (proc.stdout+proc.stderr).decode("utf-8", "replace")
        raise BuildError(f"{Path(argv[0]).name} exited {proc.returncode}: {output[-4000:].strip()}")
    return proc.stdout


def producer_environment(work):
    home = work/"home"
    home.mkdir(mode=0o700)
    return dict(PATH="/usr/bin:/bin", LANG="C", LC_ALL="C", HOME=str(home), TMPDIR=str(work),
                SOURCE_DATE_EPOCH="0", NO_COLOR="1")


def build(*, sources, output, compiler, backend, opt, llvm_driver=None, railgun_driver=None, compiler_args=()):
    """Build and return (compiler-derived plan, native admission receipt)."""
    need(platform.system() == "Linux" and platform.machine() == "x86_64",
         "standalone runtime compilation supports Linux x86-64 only")
    need(1 <= len(sources) <= 32 and all(MODULE.fullmatch(name) for name in sources),
         "expected 1..32 canonical module names")
    need(backend in ("c", "llvm-text", "railgun", *EMBEDDED) and opt in ("0", "2", "3"),
         "unsupported backend or profile")
    need((backend == "llvm-text") == (llvm_driver is not None),
         "--backend llvm-text requires --llvm-driver /absolute/path/to/clang; other backends do not use it")
    need((backend == "railgun") == (railgun_driver is not None),
         "--backend railgun requires --railgun-driver /absolute/path/to/railgun; other backends do not use it")
    if backend == "c":
        need(C_COMPILER.is_file() and os.access(C_COMPILER, os.X_OK),
             "the C backend requires the system GCC at /usr/bin/gcc (and its assembler)")
    need(output.suffix in (".a", ".o"), "output must be an archive (.a) or standalone object (.o)")
    need(output.suffix != ".o" or len(sources) == 1, "standalone object output needs exactly one module")
    compiler = compiler.resolve(strict=True)
    if llvm_driver is not None:
        need(llvm_driver.is_absolute() and llvm_driver.is_file() and os.access(llvm_driver, os.X_OK),
             "--llvm-driver must be an absolute path to a trusted executable Clang")
        llvm_driver = llvm_driver.resolve(strict=True)
    if railgun_driver is not None:
        need(railgun_driver.is_absolute() and railgun_driver.is_file() and os.access(railgun_driver, os.X_OK),
             "--railgun-driver must be an absolute path to a trusted executable RAILGUN")
        railgun_driver = railgun_driver.resolve(strict=True)
    # Caller supplies a trusted producer and sends no toolchain search paths.
    # Work is private and disposable. The admission layer owns final publication.
    with tempfile.TemporaryDirectory(prefix="freak-r2f-r15-") as work_path:
        work = Path(work_path)
        env = producer_environment(work)
        staged = {}
        for module, path in sorted(sources.items()):
            need(path.suffix == ".fk", f"{module}: expected .fk source")
            source = work / (module+".fk")
            source.write_bytes(bounded_bytes(path, SOURCE_LIMIT))
            staged[module] = source
        native_route = EMBEDDED.get(backend)
        if backend == "llvm-text":
            # Use a caller-qualified LLVM driver; fail rather than discover a fallback.
            tool = llvm_driver
            code_ext = ".ll"
            flags = [f"--target={TARGET}", f"-O{opt}", "-g0", "-fPIC",
                     "-fno-stack-protector", "-fno-asynchronous-unwind-tables", "-fno-unwind-tables", "-fno-addrsig",
                     "-fno-vectorize", "-fno-slp-vectorize"]
        elif backend == "railgun":
            # Explicit RAILGUN binary only: SLAMFIRE+MUZZLE for -O0, APFSDS+MUZZLE for -O2/-O3.
            tool = railgun_driver
            code_ext = ".ll"
            flags = ["--release"] if opt in ("2", "3") else []
        elif backend == "c":
            tool = C_COMPILER
            code_ext = ".c"
            # ABI-1 is baseline x86-64, not a CET-marked or LTO object.
            # Some GCC distributions enable control-flow protection by default.
            flags = ["-m64", "-march=x86-64", "-mtune=generic", "-std=c11", f"-O{opt}",
                     "-g0", "-fPIC", "-fno-lto", "-fcf-protection=none", "-fno-stack-protector",
                     "-fno-asynchronous-unwind-tables", "-fno-unwind-tables", "-fno-ident",
                     "-fno-tree-vectorize"]
        stage = [compiler, *compiler_args]
        raw_backend = "--c" if backend == "c" else "--llvm"
        mode = [raw_backend, f"--target={TARGET}", "--strict-borrow", "--runtime-library-r15"]
        contracts, checked = {}, {}
        for module, source in staged.items():
            run([*stage, source.name, *mode, "--runtime-check-only"], work, env)
            contract_file = work / (source.name + ".r2f-check") / "abi"
            raw = bounded_bytes(contract_file, FACTS_LIMIT)
            checked[module] = raw
            contracts[module + ".o"] = facts(raw)
        # Bind types and reject declared cycles before backend code generation.
        plan = plan_for_modules(contracts)
        objects = {}
        for module, source in staged.items():
            stem = module + ".o"
            object_args = [f"--runtime-object={native_route}", f"--runtime-opt={opt}"] if native_route else []
            run([*stage, source.name, *mode, *object_args], work, env)
            emitted_dir = Path(source.name + ".r2f-emit")
            contract_file = work / emitted_dir / "abi"
            need(bounded_bytes(contract_file, FACTS_LIMIT) == checked[module],
                 f"{module}: ABI facts changed after preflight")
            if native_route:
                object_path = work / emitted_dir / "lowered.o"
            elif backend == "railgun":
                run([tool, "--import", emitted_dir / (source.name + code_ext), *flags, "-o", stem], work, env)
                object_path = work / stem
            else:
                run([tool, *flags, "-c", emitted_dir / (source.name + code_ext), "-o", stem], work, env)
                object_path = work / stem
            objects[stem] = bounded_bytes(object_path, admit.MAX_OBJECT)
        effective_modules = []
        for module in plan["modules"]:
            stem = module["object"]
            _, actual_imports = admit.elf_symbols(objects[stem])
            # Reconcile declared imports eliminated by dead-branch folding or
            # optimization; never add undeclared actual ELF imports.
            filtered = {sym: binding for sym, binding in module["imports"].items() if sym in actual_imports}
            effective_modules.append(dict(object=stem, exports=module["exports"], imports=filtered))
        effective_plan = dict(schema=SCHEMA, target=TARGET, modules=effective_modules)
        admit.validate_plan(effective_plan)
        publish = admit.publish_object if output.suffix == ".o" else admit.publish_archive
        return effective_plan, publish(effective_plan, objects, output)


def main(compiler, argv):
    parser = argparse.ArgumentParser(
        prog="freak runtime compile", allow_abbrev=False,
        description="Build a checked standalone Linux x86-64 object or static library (ABI-1).",
    )
    parser.add_argument("-o", "--output", required=True, type=Path, help="new .o or .a path")
    parser.add_argument("--backend", choices=("c", "llvm-text", "railgun", *EMBEDDED), default="c",
                        help="C via /usr/bin/gcc (default); llvm-text via explicit Clang; "
                             "railgun via explicit RAILGUN; llvm and irbuilder via opt-in embedded LLVM")
    parser.add_argument("--llvm-driver", type=Path, metavar="CLANG",
                        help="absolute Clang path (required for llvm-text; no PATH fallback)")
    parser.add_argument("--railgun-driver", type=Path, metavar="RAILGUN",
                        help="absolute RAILGUN path (required for railgun; no PATH fallback)")
    profile = parser.add_mutually_exclusive_group()
    for opt in ("0", "2", "3"):
        profile.add_argument("-O" + opt, dest="opt", action="store_const", const=opt,
                             help="optimization level" + (" (default)" if opt == "2" else ""))
    parser.set_defaults(opt="2")
    parser.add_argument("--report", action="store_true", help="print the ABI plan and admission receipt as JSON")
    parser.add_argument("sources", nargs="+", type=Path, metavar="INPUT.fk",
                        help="source stem: 1–12 lowercase ASCII letters, digits or underscore, starting with a letter")
    args = parser.parse_args(argv)
    try:
        sources = {}
        for source in args.sources:
            module = source.stem
            need(source.suffix == ".fk" and MODULE.fullmatch(module) and module not in sources,
                 f"{source.name}: expected a unique canonical module name ending in .fk")
            sources[module] = source
        plan, receipt = build(sources=sources, output=args.output, compiler=compiler, backend=args.backend,
                              opt=args.opt, llvm_driver=args.llvm_driver,
                              railgun_driver=args.railgun_driver,
                              compiler_args=("__runtime-library-stage",))
    except (BuildError, admit.Reject, OSError, subprocess.SubprocessError) as err:
        print(f"freak runtime compile: {err}", file=sys.stderr)
        return 2
    if args.report:
        print(json.dumps({"plan": plan, "receipt": receipt}, sort_keys=True, separators=(",", ":"), ensure_ascii=True))
    else:
        print(f"Published {args.output}")
    return 0


if __name__ == "__main__":
    # The first argument is from the CLI, not parsed as user-supplied options.
    if len(sys.argv) < 2:
        sys.exit("This helper is invoked by freak runtime compile")
    sys.exit(main(Path(sys.argv[1]), sys.argv[2:]))
