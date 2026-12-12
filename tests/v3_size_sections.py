#!/usr/bin/env python3
"""Verify Linux native size options with a constructor and callback."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile


NATIVE_HOOKS = '''
static int value;
static void register_value(int initial) { value = initial; }
static void (*volatile callback)(int) = register_value;
__attribute__((constructor)) static void start(void) { callback(42); }
int hooks_value(void) { return value; }
'''

PROGRAM = '''
extern [C, link="hooks"] {
    task hooks_value() -> c_int
}
task main() { say word_from_int(hooks_value()) }
'''


def run(command, project, env, expected=0):
    result = subprocess.run(command, cwd=project, env=env, capture_output=True, timeout=180)
    assert result.returncode == expected, (command, result.returncode, result.stdout, result.stderr)
    return result


def verify(freak, clang, project):
    env = dict(os.environ, FREAK_CLANG=clang, FREAK_RUNTIME_CACHE='off', FREAK_IRBUILDER_SHADOW='1')
    source = project / 'main.fk'
    source.write_text(PROGRAM, encoding='utf-8')
    native = project / 'hooks.c'
    native.write_text(NATIVE_HOOKS, encoding='utf-8')
    obj = project / 'hooks.o'
    library = project / 'libhooks.a'
    run([clang, '-O0', '-c', '-ffunction-sections', '-fdata-sections', native, '-o', obj], project, env)
    run(['ar', 'rcs', library, obj], project, env)
    binary = project / 'program'
    base = [freak, 'build', source, '--O0', f'--lib-dir={project}', f'--output={binary}']
    for backend, suffix in (('--c', '.c'), ('--llvm-text', '.ll'), ('--llvm', '.ll')):
        command = [*base, backend]
        run(command, project, env)
        debug = ['readelf', '--debug-dump=info', binary]
        assert b'freak_runtime.c' in run(debug, project, env).stdout, backend
        size = binary.stat().st_size
        artifact = binary.with_suffix(suffix)
        contents = artifact.read_bytes()
        assert run([binary], project, env).stdout == b'42\n', backend
        run([*command, '--size-sections'], project, env)
        assert 0 < binary.stat().st_size < size, backend
        assert run([binary], project, env).stdout == b'42\n', backend
        assert artifact.read_bytes() == contents, backend
        assert b'.debug_info' in run(['readelf', '-SW', binary], project, env).stdout, backend
        print(f'PASS {backend} section GC, constructor, callback and debug information', flush=True)

        # The independent Clang option leaves user LLVM metadata alone.
        # Inspect the runtime compilation unit, not just the section name.
        run([*command, '--no-clang-debug'], project, env)
        assert b'freak_runtime.c' not in run(debug, project, env).stdout, backend
        assert artifact.read_bytes() == contents, backend
        assert run([binary], project, env).stdout == b'42\n', backend
        print(f'PASS {backend} Clang debug opt-out', flush=True)
    previous = binary.read_bytes()
    for args in ([*base, '--target=x86_64-unknown-linux-gnu'], [freak, 'run', source]):
        rejected = run([*args, '--no-clang-debug'], project, env, expected=1)
        assert b'--no-clang-debug' in rejected.stdout + rejected.stderr
        assert binary.read_bytes() == previous
    for incompatible in ('--lto=thin', '--target=x86_64-unknown-linux-gnu'):
        rejected = run([*base, '--c', '--size-sections', incompatible], project, env, expected=1)
        assert b'--size-sections requires' in rejected.stdout + rejected.stderr
        assert binary.read_bytes() == previous


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('freak', type=lambda path: Path(path).resolve())
    parser.add_argument('--clang', default=os.environ.get('FREAK_CLANG', 'clang'))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='freak-size-sections-') as directory:
        verify(args.freak, args.clang, Path(directory))
