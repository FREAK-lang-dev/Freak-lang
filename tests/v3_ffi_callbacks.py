"""C callbacks (bible 16.5): C calls FREAK, FREAK calls C function pointers.

Run by tests/v3_ffi.py, which passes itself in for the shared helpers.
Everything here goes through the freak CLI, on the LLVM and C backends.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "ffi"

# The IRBuilder (or the text module where the CLI has no LLVM), the text
# module, optimized code, and the C backend.
BACKENDS = ([], ["--llvm-text"], ["--opt=3"], ["--c"])

EXPECTED = [
    "apply: 42",
    "nested: 43",
    "direct: 23",
    "pump: 2",
    "seen: 256/0/0 257/2/-1 258/4/-2",
    "state: 771",
    "dispatch: 47",
    "stored: 16",
    # 'A'+1, 250+10 wrapped to a byte, -300*2, 65535, not true, 4000000000
    # folded into one number by cb_widths.
    "widths: 66007400655351",
    "floats: 1.5",
    "many: 654378",
    "sub: 42",
    "mul: 42",
    "is sub: true false",
    "round trip: 5",
    "param: 8 12",
    "global: 3",
    "reassigned: 25",
    "picked: 7 12",
    "shape: sum 33",
    "shape arg: 2",
    "ticks: 3",
    "name: yuuko",
    "sorted: -3 0 5 7 9",
]

# A package that owns a C library, exports a callback, a task that takes
# one, and a task that gives one back.
PACKAGE = '''use std::ffi
extern [C, load="callbacks"] {
    task cb_apply(f: extern [C] task(c_int, c_int) -> c_int, a: c_int, b: c_int) -> c_int
}
-- The application has an on_pair of its own.
@extern_callback("C")
task on_pair(a: c_int, b: c_int) -> c_int { give back a * 100 + b }
pilot current = on_pair
task apply(f: extern [C] task(c_int, c_int) -> c_int, a: int, b: int) -> int {
    give back cb_apply(f, a, b)
}
task set_current(f: extern [C] task(c_int, c_int) -> c_int) -> void { current = f }
task call_current(a: int, b: int) -> int { give back current(a, b) + apply(current, 0, 0) }
task own_callback() -> extern [C] task(c_int, c_int) -> c_int { give back on_pair }
'''

PACKAGE_EXPORTS = ("on_pair", "apply", "set_current", "call_current", "own_callback")

APP = '''use std::ffi
use hooks::{on_pair as theirs, apply, set_current, call_current, own_callback}
use self::more::{on_diff}
@extern_callback("C")
task on_pair(a: c_int, b: c_int) -> c_int { give back a + b }
pilot table = on_pair
fixed pilot frozen: extern [C] task(c_int, c_int) -> c_int = on_diff
task main() -> void {
    say "own: " + word_from_int(apply(on_pair, 3, 4))
    say "imported: " + word_from_int(apply(theirs, 3, 4))
    say "module: " + word_from_int(apply(on_diff, 9, 4))
    say "current: " + word_from_int(call_current(1, 2))
    set_current(on_diff)
    say "set: " + word_from_int(call_current(1, 2))
    pilot given = own_callback()
    say "given: " + word_from_int(given(5, 6))
    say "table: " + word_from_int(table(7, 8))
    table = theirs
    say "table now: " + word_from_int(table(7, 8))
    say "frozen: " + word_from_int(frozen(1, 1))
    -- A local hides the callback of the same name.
    pilot on_pair = 5
    say "hidden: " + word_from_int(on_pair)
}
'''

APP_MODULE = '''use std::ffi
@extern_callback("C")
task on_diff(a: c_int, b: c_int) -> c_int { give back a - b }
'''

APP_EXPECTED = [
    "own: 7", "imported: 304", "module: 5", "current: 102", "set: -1",
    "given: 506", "table: 15", "table now: 708", "frozen: 0", "hidden: 5",
]

# A failing callback ends the program: nothing unwinds through the C frames.
FAILING = '''use std::ffi
extern [C, load="callbacks"] {
    task cb_apply(f: extern [C] task(c_int, c_int) -> c_int, a: c_int, b: c_int) -> c_int
}
@extern_callback("C")
task divide(a: c_int, b: c_int) -> c_int { give back a / b }
task main() -> void {
    say "before " + word_from_int(cb_apply(divide, 8, 2))
    say "after " + word_from_int(cb_apply(divide, 8, 0))
}
'''

BAD_SIGNATURES = '''use std::ffi
@extern_callback
task no_abi(a: c_int) -> c_int { give back a }
@extern_callback("stdcall")
task std_abi(a: c_int) -> c_int { give back a }
@extern_callback("rust")
task odd_abi(a: c_int) -> c_int { give back a }
@extern_callback("C")
task no_return(a: c_int) { say "x" }
@extern_callback("C")
task lent(lend s: word) -> void { say "x" }
@extern_callback("C")
task words(s: word) -> void { say "x" }
@extern_callback("C")
task freak_int(a: int) -> c_int { give back a }
@extern_callback("C")
task generic<T>(a: c_int) -> c_int { give back a }
@extern_callback("C")
task rest(a: c_int, more: ...) -> c_int { give back a }
@extern_callback("C")
shape Wrong { a: int }
@extern_callback("C", "x")
task two(a: c_int) -> c_int { give back a }
task takes(f: extern [stdcall] task(c_int) -> c_int) -> void { say "x" }
task takes_words(f: extern [C] task(word) -> c_int) -> void { say "x" }
'''

BAD_SIGNATURE_MESSAGES = [
    "@extern_callback needs an ABI",
    "calling convention stdcall is not supported by V3.5 yet in @extern_callback task std_abi",
    "@extern_callback ABI is invalid in @extern_callback task odd_abi",
    "@extern_callback return type is not FFI-safe",
    "@extern_callback parameter type is not FFI-safe",
    "word is not FFI-safe in @extern_callback parameter 's' of words",
    "type 'int' is a FREAK type, not a C type, in @extern_callback parameter 'a' of freak_int",
    "@extern_callback tasks cannot be generic",
    "@extern_callback tasks cannot be variadic",
    "@extern_callback applies only to tasks",
    "@extern_callback takes one ABI",
    "calling convention stdcall is not supported by V3.5 yet in extern task type",
    "word is not FFI-safe in callback parameter 1 of an extern task type",
]

BAD_VALUES = '''use std::ffi
extern [C] {
    task run_it(f: extern [C] task(c_int) -> c_int, x: c_int) -> c_int
}
@extern_callback("C")
task good(a: c_int) -> c_int { give back a }
@extern_callback("system")
task sys(a: c_int) -> c_int { give back a }
@extern_callback("C")
task wide(a: isize) -> c_int { give back 0 }
task plain(a: int) -> int { give back a }
task main() -> void {
    pilot a = run_it(plain, 1)
    pilot b = run_it(sys, 1)
    pilot c = run_it(wide, 1)
    pilot d = run_it(7, 1)
    pilot e = ffi::extern_task(0)
    pilot f = ffi::address(5)
    pilot held: extern [C] task(c_int) -> c_int = good
    pilot g = held(1, 2)
    pilot h = held("x")
    pilot i: int = good
    held = sys
    say held
    pilot listed = [good]
}
'''

C_SLOT = "extern [C] task(c_int) -> c_int"

BAD_VALUE_MESSAGES = [
    f"call to 'run_it' argument 1 expects {C_SLOT}; 'plain' is a FREAK task. Mark it @extern_callback(\"C\")",
    f"call to 'run_it' argument 1 expects {C_SLOT}; the value is extern [system] task(c_int) -> c_int",
    f"call to 'run_it' argument 1 expects {C_SLOT}; the value is extern [C] task(isize) -> c_int",
    f"call to 'run_it' argument 1 expects {C_SLOT}, got int",
    "ffi::extern_task needs a declared extern task type: annotate binding 'e'",
    "ffi::address takes an extern task value (an @extern_callback task or an extern task binding), got int",
    "callback call arity mismatch: held expects 1 arguments but got 2",
    "call argument type mismatch: held argument 1 expects int but got word",
    f"cannot initialize int binding 'i' with {C_SLOT}",
    f"assignment expects {C_SLOT}; the value is extern [system] task(c_int) -> c_int",
    f"say expects a scalar value, got {C_SLOT}",
    "an extern task value cannot be a list element; store its address with ffi::address(f)",
]

SHADOWED = '''use std::ffi
@extern_callback("C")
task good(a: c_int) -> c_int { give back a }
task main() -> void {
    pilot good = 3
    say word_from_int(good(1))
}
'''

# 32-bit x86 Windows: "system" means stdcall there, which V3.5 cannot emit.
SYSTEM_CALLBACK = '''use std::ffi
@extern_callback("system")
task on_event(a: c_int) -> c_int { give back a }
task main() -> void { say word_from_int(on_event(1)) }
'''


def library_files(ffi: ModuleType, directory: Path) -> list[Path]:
    names = [name.replace("greet", "callbacks") for name in ffi.library_names()]
    names += ["callbacks.lib", "libcallbacks.dll.a"]
    return [directory / name for name in names if (directory / name).exists()]


def check_fixture(ffi: ModuleType, freak: str, directory: Path) -> None:
    source = (FIXTURES / "ffi_callbacks.fk").read_text(encoding="utf-8")
    ffi.require('link="callbacks"' in source, "ffi_callbacks.fk must bind the callbacks library")
    for mode in ("link", "load"):
        folder = directory / f"callbacks_{mode}"
        folder.mkdir()
        for library in library_files(ffi, directory):
            shutil.copy(library, folder / library.name)
        (folder / "app.fk").write_text(source.replace('link="callbacks"', f'{mode}="callbacks"'), encoding="utf-8")
        for backend in BACKENDS if mode == "link" else ([], ["--c"]):
            label = f"callbacks {mode}= {' '.join(backend) or '--llvm'}"
            env = dict(os.environ, FREAK_IRBUILDER_TRACE="1")
            built = ffi.run([freak, "build", "app.fk", *backend], folder, env)
            ffi.require(built.returncode == 0, f"{label}: build failed", built)
            if ffi.REQUIRE_IRBUILDER and backend in ([], ["--opt=3"]):
                ffi.require("irbuilder: irbuilder" in built.stdout, f"{label}: did not build through the IRBuilder", built)
            ran = ffi.run([str(ffi.executable(folder, "app"))], ROOT)
            ffi.require(ran.returncode == 0, f"{label}: program exited {ran.returncode}", ran)
            lines = [line.rstrip() for line in ffi.output_lines(ran.stdout)]
            ffi.require(lines == EXPECTED, f"{label}: unexpected output", ran)
            print(f"ok {label}")


def check_packages(ffi: ModuleType, freak: str, directory: Path) -> None:
    root = directory / "callback_packages"
    hooks, app = root / "hooks", root / "app"
    (hooks / "src").mkdir(parents=True)
    (app / "src").mkdir(parents=True)
    exports = "".join(f'{name} = "core::{name}"\n' for name in PACKAGE_EXPORTS)
    (hooks / "hangar.toml").write_text(
        '[project]\nname = "hooks"\nversion = "0.1.0"\nkind = "lib"\n\n[modules]\ncore = "src/core.fk"\n\n'
        f'[exports]\n{exports}\n[native]\ncallbacks = "load"\n', encoding="utf-8")
    (hooks / "src" / "core.fk").write_text(PACKAGE, encoding="utf-8")
    (app / "hangar.toml").write_text(
        '[project]\nname = "hook-app"\nversion = "0.1.0"\nkind = "app"\nentry = "src/main.fk"\n\n'
        '[modules]\nmore = "src/more.fk"\n\n[dependencies]\nhooks = { path = "../hooks" }\n', encoding="utf-8")
    (app / "src" / "main.fk").write_text(APP, encoding="utf-8")
    (app / "src" / "more.fk").write_text(APP_MODULE, encoding="utf-8")
    for library in library_files(ffi, directory):
        shutil.copy(library, app / "src" / library.name)
    updated = ffi.run([freak, "hangar", "update"], app)
    ffi.require(updated.returncode == 0, "callback packages: hangar update failed", updated)
    for backend in ([], ["--c"]):
        label = f"callbacks across packages {' '.join(backend) or '--llvm'}"
        built = ffi.run([freak, "build", "src/main.fk", *backend], app)
        ffi.require(built.returncode == 0, f"{label}: build failed", built)
        ran = ffi.run([str(ffi.executable(app / "src", "main"))], ROOT)
        ffi.require(ran.returncode == 0, f"{label}: program exited {ran.returncode}", ran)
        ffi.require(ffi.output_lines(ran.stdout) == APP_EXPECTED, f"{label}: unexpected output", ran)
        print(f"ok {label}")


def check_failure(ffi: ModuleType, freak: str, directory: Path) -> None:
    folder = directory / "callback_failure"
    folder.mkdir()
    (folder / "failing.fk").write_text(FAILING, encoding="utf-8")
    for library in library_files(ffi, directory):
        shutil.copy(library, folder / library.name)
    for backend in ([], ["--c"]):
        label = f"failing callback {' '.join(backend) or '--llvm'}"
        built = ffi.run([freak, "build", "failing.fk", *backend], folder)
        ffi.require(built.returncode == 0, f"{label}: build failed", built)
        ran = ffi.run([str(ffi.executable(folder, "failing"))], ROOT)
        ffi.require(ran.returncode == 1, f"{label}: expected exit 1, got {ran.returncode}", ran)
        ffi.require("before 4" in ran.stdout and "after" not in ran.stdout, f"{label}: unexpected output", ran)
        print(f"ok {label} ends the program")


def check_refusals(ffi: ModuleType, freak: str, directory: Path) -> None:
    folder = directory / "callback_refusals"
    folder.mkdir()
    cases = (
        ("signatures", BAD_SIGNATURES, [], BAD_SIGNATURE_MESSAGES),
        ("values", BAD_VALUES, [], BAD_VALUE_MESSAGES),
        ("shadowed", SHADOWED, [], ["unknown callable 'good': local value shadows this name"]),
        ("system32", SYSTEM_CALLBACK, ["--target=i686-pc-windows-msvc"],
         ["calling convention system is stdcall on 32-bit x86 Windows, which V3.5 does not support yet"]),
    )
    for name, source, flags, messages in cases:
        (folder / f"{name}.fk").write_text(source, encoding="utf-8")
        command = "build" if flags else "check"
        checked = ffi.run([freak, command, f"{name}.fk", *flags], folder)
        ffi.require(checked.returncode != 0, f"callback {name}: must be refused", checked)
        for message in messages:
            ffi.require(message in checked.stdout, f"callback {name}: missing diagnostic: {message}", checked)
        print(f"ok callback refusals: {name}")


def check(ffi: ModuleType, freak: str, clang: str, directory: Path) -> None:
    shutil.copy(FIXTURES / "callbacks.c", directory / "callbacks.c")
    ffi.build_library(clang, directory, "callbacks")
    check_fixture(ffi, freak, directory)
    check_packages(ffi, freak, directory)
    check_failure(ffi, freak, directory)
    check_refusals(ffi, freak, directory)
