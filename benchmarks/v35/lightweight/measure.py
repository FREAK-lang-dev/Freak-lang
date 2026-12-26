"""Fresh Linux x86-64 benchmark, with one warm-up per arm in each group."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def invoke(root, work, lane, profile, lowering, expected):
    argv = ['/usr/bin/python3', '-I', '-B', root / 'fast/link.py', lane, profile, lowering]
    with (work / 'build.log').open('wb') as log:
        begin = time.monotonic_ns()
        with subprocess.Popen(argv, cwd=work, stdout=log, stderr=subprocess.STDOUT) as child:
            _, status, usage = os.wait4(child.pid, 0)
            wall = (time.monotonic_ns() - begin) / 1e6
            child.returncode = os.waitstatus_to_exitcode(status)
    trace = (work / 'build.log').read_text()
    require(child.returncode == 0 and 'irbuilder: irbuilder' in trace, trace)
    timing = next(json.loads(l) for l in trace.splitlines() if l.startswith('{"schema":"freak-timings'))
    emit = next(t['ns'] for t in timing['phases'] if t['name'] == 'Emit LLVM IR')
    cache = [l for l in trace.splitlines() if l.startswith('FREAK_RUNTIME_CACHE ')]
    manifest = None
    if lane != 'cache':
        manifest = digest(root / 'fast/phase2' / ('pack-' + profile) / 'manifest.json')
        require(not cache and 'LW object ready' in trace and
                f'LW verified {profile} {manifest}' in trace, trace)
    exe = work / 'bench'
    obj = work / 'bench.obj.ib.o'
    start = time.monotonic_ns()
    output = subprocess.check_output([exe, '1000000'], cwd=work, timeout=15)
    run = (time.monotonic_ns() - start) / 1e6
    require(output == expected, repr(output))
    return dict(lane=lane, profile=profile, lowering=lowering, cache=cache, manifest=manifest,
                wall_ms=wall, cpu_ms=(usage.ru_utime + usage.ru_stime) * 1000, emit_ms=emit / 1e6,
                rss_kib=usage.ru_maxrss, app_ms=run, obj=digest(obj), exe=digest(exe),
                obj_bytes=obj.stat().st_size, exe_bytes=exe.stat().st_size, timing=timing)


def measure(root, work, stream, count, include_wide):
    array = (root / 'src/examples/array_math.fk').read_bytes()
    answers = b'1000000\n511370976\n348876003424\n1333500000\n500000\n31500000\n2045481604\n'
    wide = ('task main() {\n' + ''.join(f'pilot value_{i} = {i}\n' for i in range(16384))
            + 'say value_0\n}\n').encode()
    inputs = {'array': (array, answers), 'wide': (wide, b'0\n'),
              'hello': (b'task main() { say "Hello" }\n', b'Hello\n')}
    lanes = ('cache', 'serial', 'overlap')
    for name, profile, lowering in [
            ('hello', 'O0', 'full'), ('wide', 'O0', 'full'), ('wide', 'O0', 'selective'),
            ('array', 'O0', 'full'), ('array', 'O0', 'selective'),
            ('array', 'O2', 'selective'), ('array', 'O3', 'selective')]:
        if name == 'wide' and not include_wide:
            continue
        source, expected = inputs[name]
        path = work / 'bench.fk'
        path.write_bytes(source)
        rows = []
        orders = list(itertools.permutations(lanes))
        for trial in range(-1, count):
            for lane in orders[trial % len(orders)]:
                row = invoke(root, work, lane, profile, lowering, expected)
                row.update(name=name, trial=trial, source=digest(path))
                print(json.dumps(row), file=stream, flush=True)
                if trial >= 0:
                    if lane == 'cache':
                        require(len(row['cache']) == 2 and all(' hit ' in e for e in row['cache']), row)
                    rows.append(row)
        require(len({r['obj'] for r in rows}) == 1, 'user objects differ')
        require(len({r['exe'] for r in rows if r['lane'] != 'cache'}) == 1, 'pack binaries differ')
        for lane in lanes:
            sample = [r for r in rows if r['lane'] == lane]
            require(len({r['exe'] for r in sample}) == 1, 'unstable executable')
            times = [r['wall_ms'] for r in sample]
            print(name, profile, lowering, lane, round(statistics.median(times), 2),
                  round(max(times), 2), sum(t > 500 for t in times), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('ledger', type=Path)
    parser.add_argument('--pairs', type=int, default=6)
    parser.add_argument('--wide', action='store_true', help='include the 16,384-local stress case')
    parser.add_argument('--parallel-probes', action='store_true', help='requires PR 480')
    args = parser.parse_args()
    os.environ['LW_PARALLEL'] = '1' if args.parallel_probes else '0'
    require(args.pairs > 0, 'need measured trials')
    os.environ.update(FREAK_STD='bundled', FREAK_IRBUILDER_TRACE='1',
                      FREAK_RUNTIME_CACHE_TRACE='1', NO_COLOR='1', FREAK_ASCII='1')
    for key in ('FREAK_HOME', 'FREAK_RUNTIME_CACHE', 'FREAK_IRBUILDER_SHADOW'):
        os.environ.pop(key, None)
    root = args.root.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=root, prefix='trial-') as work, args.ledger.open('x') as out:
        measure(root, Path(work), out, args.pairs, args.wide)
