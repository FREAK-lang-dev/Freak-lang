#!/usr/bin/env python3
"""Check V3.5 return-flow diagnostics and scoped control targets."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile


def nested(depth: int, *, final_return: bool = True,
           else_arm: bool = True, returns_value: bool = True) -> str:
    end = '} else { say "also no" }\n' if else_arm else '}\n'
    return ('task probe(k: int)' + (' -> int' if returns_value else '') + ' {\n'
            + 'if k > 0 {\n' * depth + 'say "no"\n' + end * depth
            + ('give back 7\n' if final_return else '') + '}\n'
            + ('task main() { say probe(1) }\n' if returns_value
               else 'task main() { probe(1) }\n'))


# Positive coverage of shapes that used to feed both recursive queries.
VALID = '''\
task choose(k: int) -> int {
    if k > 0 { { give back 4 } } else { give back 5 }
}
task pick(k: int) -> int {
    when k { 0 -> { give back 6 } _ -> { give back 7 } }
}
task checked(path: word) -> int {
    check result fs::read_checked(path) {
        ok(value) -> { give back value.length() }
        err(error) -> { give back 8 }
    }
}
task loops() -> int {
    repeat 3 times with i {
        repeat 2 times { break }
        if i < 2 { continue }
        break
    }
    give back 9
}
task terminal() -> int { panic("not called") }
task exits() -> int { process::exit(13) }
task main() {
    say choose(1)
    say choose(0)
    say pick(0)
    say pick(2)
    say checked("data.txt")
    say checked("absent.txt")
    say loops()
}
'''
EXPECTED = b'4\n5\n6\n7\n3\n8\n9\n'
BAD = {
    'empty': 'task bad() -> int {}',
    'if_only': 'task bad(k: int) -> int { if k == 0 { give back 1 } }',
    'absent_wildcard': 'task bad(k: int) -> int { when k { 0 -> { give back 1 } } }',
    'wildcard_falls_through': 'task bad(k: int) -> int { when k { 0 -> { give back 1 } _ -> {} } }',
    'one_result_arm_falls_through': '''task bad() -> int {
        check result fs::read_checked("data.txt") { ok(value) -> { give back 1 } err(error) -> {} }
    }''',
    'return_in_loop_not_guaranteed': 'task bad() -> int { repeat 2 times { give back 1 } }',
    'unreachable_return_after_break': 'task bad() -> int { break; give back 1 }',
    'unreachable_return_after_continue': 'task bad() -> int { continue; give back 1 }',
}


def run(compiler: Path, root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    env = dict(os.environ, NO_COLOR='1', FREAK_RUNTIME_CACHE='off', FREAK_IRBUILDER_TRACE='1')
    return subprocess.run([compiler, *args], cwd=root, env=env, capture_output=True, timeout=90)


def diagnostic(result: subprocess.CompletedProcess[bytes]) -> bytes:
    merged = result.stdout + result.stderr
    merged = re.sub(rb'\x1b\[[0-?]*[ -/]*[@-~]', b'', merged)
    return b'\n'.join(line for line in merged.splitlines() if not re.search(rb'\d+ms\b', line))


def check(compiler: Path, root: Path, name: str, source: str, *,
          must_reject: bool = False, baseline: Path | None = None,
          function: str = "bad") -> None:
    target = root / (name + '.fk')
    target.write_text(source, encoding='utf-8')
    result = run(compiler, root, 'check', target.name)
    observed = diagnostic(result)
    if must_reject:
        assert result.returncode != 0, observed
        assert f"task '{function}' may finish without giving back int".encode() in observed, observed
        assert re.search(rb'(?:[/\\])?' + re.escape(target.name.encode()) + rb':1:1\b', observed), observed
    else:
        assert result.returncode == 0, observed
    if baseline:
        control = run(baseline, root, 'check', target.name)
        assert control.returncode == result.returncode, (name, diagnostic(control), observed)
        assert diagnostic(control) == observed, (name, diagnostic(control), observed)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compiler', type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--require-irbuilder', action='store_true')
    args = parser.parse_args()
    compiler = args.compiler.resolve(strict=True)
    baseline = args.baseline.resolve(strict=True) if args.baseline else None
    with tempfile.TemporaryDirectory(prefix='freak-return-flow-') as tmp:
        root = Path(tmp)
        (root / 'data.txt').write_bytes(b'abc')
        check(compiler, root, 'valid', VALID, baseline=baseline)
        for name, body in BAD.items():
            check(compiler, root, name, body + '\ntask main() {}\n',
                  must_reject=True, baseline=baseline)
        for depth in (4, 8, 12):
            check(compiler, root, f'deep_{depth}', nested(depth), baseline=baseline)
            check(compiler, root, f'missing_{depth}', nested(depth, final_return=False),
                  must_reject=True, baseline=baseline, function='probe')
        for depth in (24, 32, 64):
            check(compiler, root, f'deep_{depth}', nested(depth))
        if not args.check_only:
            for fixture, want in (('valid', EXPECTED), ('deep_32', b'no\n7\n')):
                for flags in (('--c',), ('--llvm-text',),
                              *((('--llvm',),) if args.require_irbuilder else ())):
                    name = 'app.exe' if os.name == 'nt' else 'app'
                    binary = root / name
                    binary.unlink(missing_ok=True)
                    result = run(compiler, root, 'build', fixture + '.fk',
                                 '--O0', f'--output={name}', *flags)
                    assert result.returncode == 0 and binary.is_file(), diagnostic(result)
                    if flags == ('--llvm',):
                        assert re.search(rb'^\s*irbuilder: irbuilder\s*$', result.stdout + result.stderr, re.MULTILINE), diagnostic(result)
                    actual = subprocess.run([binary], cwd=root, capture_output=True, timeout=10)
                    assert (actual.returncode, actual.stdout, actual.stderr) == (0, want, b''), actual
    print('V3.5 nested return flow: PASS')


if __name__ == '__main__':
    main()
