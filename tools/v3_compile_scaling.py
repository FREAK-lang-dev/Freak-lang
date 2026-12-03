#!/usr/bin/env python3
"""Collect report-only V3.5 compile scaling evidence from serial Linux samples."""

from __future__ import annotations

import argparse
import contextlib
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import select
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time

from v3_performance_lab import _clean_environment


REPO = Path(__file__).resolve().parents[1]
SIZES = (128, 512, 1024, 2048)
DECLARATION_SIZES = SIZES[:-1]
RETURN_DEPTHS = (12, 16, 20)
COMPILER_PARTS = ('globals', 'helpers', 'lexer', 'parser', 'checker', 'emit_c', 'emit_llvm', 'main')
SCHEMA = 'freak-v3-compile-scaling/1'
ROUTES = {'c': ('--c',), 'text': ('--llvm-text',), 'irbuilder': ('--llvm',)}
ANSI = re.compile(rb'\x1b\[[0-?]*[ -/]*[@-~]')
HTTP_RESPONSE = (
    b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 28\r\n'
    b'Connection: close\r\n\r\n{"message":"FREAKING WORKS"}'
)


@dataclass(frozen=True)
class Case:
    name: str
    units: int | None
    entry: str
    files: dict[str, bytes]
    expected: bytes | None


@dataclass(frozen=True)
class Lane:
    case: str
    route: str
    opt: int | None = None

    @property
    def name(self) -> str:
        if self.route == 'self-host-c':
            return self.route
        return f'{self.case}-{self.route}' + (f'-O{self.opt}' if self.opt is not None else '')


def task_main(lines: list[str]) -> str:
    return 'task main() {\n' + ''.join('    ' + line + '\n' for line in lines) + '}\n'


def block_program(groups: int, *, nested: bool) -> str:
    # The same move/field/read groups as the original package-binding probe.
    # Nest chunks of sixteen so total work is held constant, but scope size varies.
    lines = ['pilot mut total: int = 0']
    for i in range(groups):
        if nested and i % 16 == 0:
            lines.append('{')
        indent = '    ' if nested else ''
        lines += [indent + f'pilot owner_{i} = Cell {{ label: "ready", score: {i} }}',
                  indent + f'pilot moved_{i} = owner_{i}', indent + f'total += moved_{i}.score']
        if nested and (i % 16 == 15 or i == groups - 1):
            lines.append('}')
    return 'shape Cell { label: word, score: int }\n\n' + task_main([*lines, 'say total'])


def task_program(count: int) -> str:
    definitions = ''.join(f'task inc_{i}(x: int) -> int {{ give back x + {i} }}\n'
                          for i in range(1, count + 1))
    return definitions + task_main(['pilot mut score: int = 0',
                                   *(f'score += inc_{i}(1)' for i in range(1, count + 1)),
                                   'say score'])


def shape_program(count: int) -> str:
    definitions = ''.join(f'shape Chip_{i} {{ value: int }}\n' for i in range(1, count + 1))
    lines = ['pilot mut score: int = 0']
    for i in range(1, count + 1):
        lines.extend((f'pilot cell_{i} = Chip_{i} {{ value: {i} }}', f'score += cell_{i}.value'))
    return definitions + task_main([*lines, 'say score'])


def nested_return_program(depth: int) -> str:
    # Hold the return type and the reachable final return constant while adding
    # both arms to each nested conditional. This is a type-flow workload, not
    # a measurement of binding a long flat statement list.
    return ('task probe(k: int) -> int {\n' + 'if k > 0 {\n' * depth + 'say "no"\n'
            + '} else { say "also no" }\n' * depth + 'give back 7\n}\n'
            + 'task main() { say probe(1) }\n')


def package_case() -> Case:
    return Case('package', 3, 'app/src/main.fk', {
        'app/hangar.toml': b'''[project]
name = "perf-app"
version = "1.0.0"
kind = "app"
entry = "src/main.fk"
[modules]
extra = "src/extra.fk"
[dependencies]
perf_dep = { path = "../dep" }
''',
        'app/src/main.fk': b'''use perf_dep::{public_value as imported}
use self::extra::{extra}
task main() { say imported() + extra() }
''',
        'app/src/extra.fk': b'task extra() -> int { give back 2 }\n',
        'dep/hangar.toml': b'''[project]
name = "perf_dep"
version = "1.0.0"
kind = "lib"
[modules]
core = "core.fk"
[exports]
public_value = "core::value"
''',
        'dep/core.fk': b'''task private_value() -> int { give back 40 }
task value() -> int { give back private_value() }
''',
    }, b'42\n')


def inventory(repo: Path) -> dict[str, Case]:
    fixture_dir = repo / 'benchmarks/v3'
    cases = {
        name: Case(name, None, 'probe.fk', {'probe.fk': (fixture_dir / source).read_bytes()}, want)
        for name, source, want in (('empty', 'startup_empty.fk', b''),
                                   ('hello', 'compile_hello.fk', b'FREAK_PERF_HELLO_V1\n'))
    }
    for n in SIZES:
        for kind in ('flat', 'nested'):
            name = f'{kind}-{n}'
            cases[name] = Case(name, n, 'probe.fk', {
                'probe.fk': block_program(n, nested=(kind == 'nested')).encode(),
            }, f'{n * (n - 1) // 2}\n'.encode())
    for n in DECLARATION_SIZES:
        for kind, render, extra in (('tasks', task_program, n), ('shapes', shape_program, 0)):
            name = f'{kind}-{n}'
            cases[name] = Case(name, n, 'probe.fk', {'probe.fk': render(n).encode()},
                               f'{n * (n + 1) // 2 + extra}\n'.encode())
    for depth in RETURN_DEPTHS:
        name = f'nested-return-{depth}'
        cases[name] = Case(name, depth, 'probe.fk', {
            'probe.fk': nested_return_program(depth).encode(),
        }, b'no\n7\n')
    cases['package'] = package_case()
    http_source = repo / 'packages/http-server/src/main.fk'
    cases['ordnance'] = Case('ordnance', None, 'main.fk', {'main.fk': http_source.read_bytes()}, HTTP_RESPONSE)
    compiler_parts = repo / 'src/compiler/v3'
    cases['self-host'] = Case('self-host', len(COMPILER_PARTS), 'freakc_v3.fk', {
        'freakc_v3.fk': b''.join((compiler_parts / f'{part}.fk').read_bytes() for part in COMPILER_PARTS),
    }, None)
    return cases


def lanes(*, smoke: bool, stage2: bool) -> list[Lane]:
    if smoke:
        return [Lane('empty', 'c', 0), Lane('hello', 'text', 0), Lane('hello', 'irbuilder', 0),
                Lane('flat-128', 'check'), Lane('nested-128', 'check'), Lane('tasks-128', 'text', 0),
                Lane('shapes-128', 'c', 0), Lane('package', 'c', 0), Lane('ordnance', 'c', 0),
                *([Lane('self-host', 'self-host-c')] if stage2 else [])]
    return [*[Lane(case, route, 0) for case in ('empty', 'hello') for route in ROUTES],
            *[Lane(f'{case}-{n}', 'check') for case in ('flat', 'nested') for n in SIZES],
            Lane('flat-128', 'c', 0), Lane('nested-128', 'c', 0),
            *[Lane(f'nested-return-{depth}', 'check') for depth in RETURN_DEPTHS],
            *[Lane(f'tasks-{n}', route, 0) for n in DECLARATION_SIZES for route in ('text', 'irbuilder')],
            *[Lane('tasks-128', route, opt) for route in ('text', 'irbuilder') for opt in (2, 3)],
            *[Lane(f'shapes-{n}', route, 0) for n in DECLARATION_SIZES for route in ('c', 'text')],
            Lane('package', 'check'), Lane('package', 'c', 0), Lane('package', 'text', 0),
            Lane('ordnance', 'c', 0), Lane('ordnance', 'text', 2), Lane('ordnance', 'irbuilder', 2),
            *([Lane('self-host', 'self-host-c')] if stage2 else [])]


def sha256_file(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def measured(command: list[str], cwd: Path, logs: Path, env: dict[str, str],
             timeout_exe: str, timeout_seconds: int) -> dict:
    # GNU timeout supplies a process-group deadline. Linux wait4 accounts for this
    # child and its reaped descendants, as in the original regression investigation.
    # Direct-to-file capture avoids pipe readers, per-process polling and recorder shims.
    with (logs / 'compile.stdout').open('wb') as stdout, (logs / 'compile.stderr').open('wb') as stderr:
        actions = [(os.POSIX_SPAWN_OPEN, 0, '/dev/null', os.O_RDONLY, 0),
                   (os.POSIX_SPAWN_DUP2, stdout.fileno(), 1), (os.POSIX_SPAWN_DUP2, stderr.fileno(), 2)]
        with contextlib.chdir(cwd):
            started = time.monotonic_ns()
            pid = os.posix_spawn(timeout_exe, [timeout_exe, '--kill-after=5s', f'{timeout_seconds}s',
                                              *command], env, file_actions=actions)
            try:
                _, status, usage = os.wait4(pid, 0)
            except BaseException:
                # Interactive interrupts should not strand a compiler or Clang on this host.
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGTERM)  # GNU timeout forwards TERM to its group.
                with contextlib.suppress(ChildProcessError):
                    os.wait4(pid, 0)
                raise
            elapsed = time.monotonic_ns() - started
    return {'exit_code': os.waitstatus_to_exitcode(status), 'wall_ns': elapsed,
            'user_cpu_seconds': usage.ru_utime, 'system_cpu_seconds': usage.ru_stime,
            'cpu_seconds': usage.ru_utime + usage.ru_stime,
            'peak_rss_kib': usage.ru_maxrss, 'filesystem_input_blocks': usage.ru_inblock,
            'filesystem_output_blocks': usage.ru_oublock}


def parse_timing(output: bytes, route: str) -> dict | None:
    if route == 'self-host-c':
        return None  # The standalone stage2 has no public phase timer.
    rows = [json.loads(line) for line in output.splitlines() if line.startswith(b'{"schema":"freak-timings/1"')]
    if len(rows) != 1:
        raise ValueError(f'expected one phase report, got {len(rows)}')
    result = rows[0]
    expected = 'check' if route == 'check' else 'build'
    if (result.get('command') != expected or result.get('outcome') != 'ok'
            or type(result.get('total_ns')) is not int or result['total_ns'] < 0
            or not isinstance(result.get('phases'), list) or not result['phases']):
        raise ValueError(f'unexpected or incomplete {expected} phase report')
    for phase in result['phases']:
        if (not isinstance(phase, dict) or not isinstance(phase.get('name'), str)
                or any(type(phase.get(key)) is not int or phase[key] < 0 for key in ('depth', 'ns'))):
            raise ValueError('invalid phase report row')
    return result


def observe_route(output: bytes, route: str) -> str | None:
    if route not in ('text', 'irbuilder'):
        return None
    observed = [line.strip() for line in output.splitlines() if line.strip().startswith(b'irbuilder:')]
    want = b'irbuilder: irbuilder' if route == 'irbuilder' else b'irbuilder: text (--llvm-text)'
    if observed != [want]:
        raise ValueError(f'expected {want!r}; observed {observed!r}')
    return want.decode()


def verify_http(binary: Path, logs: Path, env: dict[str, str], expected: bytes) -> None:
    # An ephemeral loopback port and exactly one ordinary request. No DNS, public
    # service, dependency download, fixture installation, or benchmark timing here.
    with subprocess.Popen([str(binary), '0', '1'], cwd=binary.parent, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        assert process.stdout is not None
        ready = tail = stderr = b''
        collected = False
        try:
            deadline = time.monotonic() + 10
            while b'\n' not in ready and len(ready) < 128:
                if not select.select([process.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
                    break
                data = os.read(process.stdout.fileno(), 128 - len(ready))
                if not data:
                    break
                ready += data
            match = re.fullmatch(rb'ORDNANCE_READY ([0-9]{1,5})\n', ready)
            if not match or not 1 <= int(match[1]) <= 65535:
                raise ValueError(f'HTTP fixture did not report a valid local listener: {ready!r}')
            response = bytearray()
            with socket.create_connection(('127.0.0.1', int(match[1])), timeout=5) as conn:
                conn.sendall(b'GET /hello HTTP/1.1\r\nHost: localhost\r\n\r\n')
                while len(response) <= len(expected):
                    chunk = conn.recv(len(expected) + 1 - len(response))
                    if not chunk:
                        break
                    response.extend(chunk)
            (logs / 'http.response').write_bytes(response)
            tail, stderr = process.communicate(timeout=10)
            collected = True
            if process.returncode != 0 or tail or stderr or response != expected:
                raise ValueError('HTTP executable exit, log or response differs from the fixture oracle')
        finally:
            if not collected:
                if process.poll() is None:
                    process.kill()
                tail, stderr = process.communicate()
            (logs / 'run.stdout').write_bytes(ready + tail)
            (logs / 'run.stderr').write_bytes(stderr)


def snapshot(case: Case, root: Path) -> list[dict]:
    records = []
    for name, data in case.files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        records.append({'path': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                        'lines': len(data.splitlines()), 'source': path.suffix == '.fk'})
    return records


def run_sample(lane: Lane, case: Case, trial: int, work: Path, logs: Path, env: dict[str, str],
               args: argparse.Namespace) -> dict:
    files = snapshot(case, work)
    entry = work / case.entry
    cwd = work / 'app' if case.name == 'package' else entry.parent
    binary = cwd / 'fixture-bin'
    package_flags = ['--offline'] if case.name == 'package' else []
    if lane.route == 'self-host-c':
        command = [str(args.stage2), str(entry), '--c']
    elif lane.route == 'check':
        command = [str(args.cli), 'check', str(entry), '--timings=json', *package_flags]
    else:
        command = [str(args.cli), 'build', str(entry), f'--opt={lane.opt}', '--timings=json',
                   *ROUTES[lane.route], f'--output={binary}', *package_flags]
    rec = {'lane': lane.name, 'case': case.name, 'route': lane.route, 'opt': lane.opt, 'trial': trial,
           'units': case.units, 'input_files': files, 'source_bytes': sum(x['bytes'] for x in files if x['source']),
           'source_lines': sum(x['lines'] for x in files if x['source']), 'argv': command,
           'logs': str(logs.relative_to(args.out)), 'timing': None, 'error': None,
           'program_oracle_sha256': hashlib.sha256(case.expected).hexdigest() if case.expected is not None else None}
    try:
        rec.update(measured(command, cwd, logs, env, args.timeout_exe, args.timeout))
        if rec['exit_code'] != 0:
            raise ValueError(f'compiler returned {rec["exit_code"]}')
        output = ANSI.sub(b'', (logs / 'compile.stdout').read_bytes() + b'\n' + (logs / 'compile.stderr').read_bytes())
        rec['timing'] = parse_timing(output, lane.route)
        rec['route_trace'] = observe_route(output, lane.route)
        if any(sha256_file(work / x['path']) != x['sha256'] for x in files):
            raise ValueError('compiler changed a source input')
        if lane.route == 'self-host-c':
            emitted = entry.with_suffix('.fk.c')
            actual = sha256_file(emitted)
            rec['artifact'] = {'bytes': emitted.stat().st_size, 'sha256': actual}
            if actual != args.stage2_reference_sha256:
                raise ValueError('self-hosted C differs from the C used to produce stage2')
            rec['verification'] = 'stage2-reference-c-identical'
        elif lane.route == 'check':
            if binary.exists() or any(work.rglob('*.fk.ll')) or any(work.rglob('*.fk.c')):
                raise ValueError('check produced a code generation artifact')
            rec['verification'] = 'check-exit-and-phases'
        else:
            if not binary.is_file() or not os.access(binary, os.X_OK):
                raise ValueError('compiler succeeded without a fresh executable')
            rec['artifact'] = {'bytes': binary.stat().st_size, 'sha256': sha256_file(binary)}
            assert case.expected is not None
            if case.name == 'ordnance':
                verify_http(binary, logs, env, case.expected)
                rec['verification'] = 'exact-loopback-http-200'
            else:
                result = subprocess.run([binary], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                        capture_output=True, timeout=15, check=False)
                (logs / 'run.stdout').write_bytes(result.stdout)
                (logs / 'run.stderr').write_bytes(result.stderr)
                if result.returncode or result.stdout != case.expected or result.stderr:
                    raise ValueError(f'executable exit {result.returncode} or its output differs from fixture')
                rec['verification'] = 'exact-executable-stdout'
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        rec['error'] = str(error)
    return rec


def phase_totals(report: dict | None) -> dict[str, int]:
    values: dict[str, int] = {}
    for phase in report['phases'] if report else ():
        if phase['depth'] == 0:  # nested toolchain probes are already in their parent cost
            values[phase['name']] = values.get(phase['name'], 0) + phase['ns']
    return values


def stats(values: list[float]) -> dict:
    return {'median': statistics.median(values), 'min': min(values), 'max': max(values)}


def summarize(samples: list[dict]) -> dict:
    summary = {}
    for name in sorted({sample['lane'] for sample in samples}):
        group = [sample for sample in samples if sample['lane'] == name]
        ok = [sample for sample in group if sample['error'] is None]
        row: dict = {'verified': len(ok), 'total': len(group)}
        if ok:
            for field in ('wall_ns', 'user_cpu_seconds', 'system_cpu_seconds', 'cpu_seconds', 'peak_rss_kib', 'source_bytes'):
                row[field] = stats([x[field] for x in ok])
            values = [phase_totals(x['timing']) for x in ok]
            row['top_level_phase_ns'] = {name: {**stats([x[name] for x in values if name in x]),
                                                'observed_samples': sum(name in x for x in values)}
                                         for name in sorted(set().union(*values))}
        summary[name] = row
    return summary


def render_summary(summary: dict) -> str:
    lines = ['## V3.5 compile scaling (report only)', '',
             'Wall and CPU include the timeout launcher. RSS is the largest reported child peak, not aggregate process-tree RSS.',
             'Failed correctness samples remain in the artifact and do not enter medians. No timing threshold is applied.', '',
             '| Lane | Verified | Wall median [min, max], ms | CPU median, s | RSS median, MiB | Source bytes | Parse / Type / Emit, ms |',
             '|---|---:|---:|---:|---:|---:|---:|']
    for name, row in summary.items():
        checked = f'{row["verified"]}/{row["total"]}'
        if not row['verified']:
            lines.append(f'| {name} | {checked} | n/a | n/a | n/a | n/a | n/a |')
            continue
        wall = row['wall_ns']
        latency = f'{wall["median"] / 1e6:.1f} [{wall["min"] / 1e6:.1f}, {wall["max"] / 1e6:.1f}]'
        cpu = row['cpu_seconds']['median']
        rss = row['peak_rss_kib']['median'] / 1024
        phases = row['top_level_phase_ns']
        emit_phase = 'Emit C' if 'Emit C' in phases else 'Emit LLVM IR'
        phase_label = ' / '.join(f'{phases[p]["median"] / 1e6:.1f}' if p in phases else 'n/a'
                                 for p in ('Parsing', 'Type checking', emit_phase))
        lines.append(f'| {name} | {checked} | {latency} | {cpu:.3f} | {rss:.1f} | '
                     f'{row["source_bytes"]["median"]:g} | {phase_label} |')
    return '\n'.join(lines) + '\n'


def command_output(command: list[str], env: dict[str, str], *, cwd: Path = REPO) -> str:
    return subprocess.check_output(command, cwd=cwd, env=env, text=True, timeout=20).strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cli', required=True, type=Path)
    parser.add_argument('--clang', required=True, type=Path)
    parser.add_argument('--clang-library-path', type=Path, help='optional loader path for a relocatable Clang')
    parser.add_argument('--freak-home', type=Path, help='optional explicit matching installed payload')
    parser.add_argument('--stage2', type=Path)
    parser.add_argument('--stage2-reference-c', type=Path)
    parser.add_argument('--out', required=True, type=Path, help='new evidence directory')
    parser.add_argument('--smoke', action='store_true', help='representative smaller matrix')
    parser.add_argument('--lane', action='append', help='restrict to an exact run name; repeatable')
    parser.add_argument('--samples', type=int, default=3)
    parser.add_argument('--timeout', type=int, default=120, help='per sample elapsed deadline in seconds')
    args = parser.parse_args()
    if sys.platform != 'linux':
        parser.error('wait4 compile scaling metrics are currently Linux-only')
    if not 1 <= args.samples <= 20 or not 1 <= args.timeout <= 600:
        parser.error('expected 1–20 samples and a timeout of 1–600 seconds')
    if bool(args.stage2) != bool(args.stage2_reference_c):
        parser.error('--stage2 and --stage2-reference-c must be used together')
    args.timeout_exe = '/usr/bin/timeout'
    if not os.access(args.timeout_exe, os.X_OK):
        parser.error('GNU /usr/bin/timeout is required')
    selected = lanes(smoke=args.smoke, stage2=args.stage2 is not None)
    if args.lane:
        unknown = set(args.lane) - {lane.name for lane in selected}
        if unknown:
            parser.error(f'unknown or unavailable lanes: {", ".join(sorted(unknown))}')
        selected = [lane for lane in selected if lane.name in args.lane]
    for name in ('cli', 'clang', 'stage2'):
        path = getattr(args, name)
        if path is not None:
            if not path.is_file() or not os.access(path, os.X_OK):
                parser.error(f'--{name} is not an executable: {path}')
            # Keep the original basename: Clang can select a driver by invocation name.
            setattr(args, name, path.absolute())
    args.stage2_reference_sha256 = None
    if args.stage2_reference_c:
        if not args.stage2_reference_c.is_file() or args.stage2_reference_c.stat().st_size == 0:
            parser.error('--stage2-reference-c must name the nonempty C used to link stage2')
        args.stage2_reference_sha256 = sha256_file(args.stage2_reference_c)
    args.out = args.out.resolve()
    args.out.mkdir(parents=True)
    print(f'Evidence: {args.out}', flush=True)
    with tempfile.TemporaryDirectory(prefix='freak-compile-scaling-') as scratch:
        root = Path(scratch)
        home = root / 'home'
        tmp = root / 'tmp'
        home.mkdir()
        tmp.mkdir()
        env = _clean_environment(args.clang)
        env.update(HOME=str(home), XDG_CACHE_HOME=str(home / '.cache'), TMPDIR=str(tmp), LC_ALL='C',
                   FREAK_STD='bundled', FREAK_RUNTIME_CACHE='off', FREAK_IRBUILDER_TRACE='1')
        if args.freak_home:
            env['FREAK_HOME'] = str(args.freak_home.resolve())
        if args.clang_library_path:
            env['LD_LIBRARY_PATH'] = str(args.clang_library_path.resolve())
        cases = inventory(REPO)
        ld_name = command_output([str(args.clang), '-print-prog-name=ld'], env)
        default_ld = shutil.which(ld_name, path=env.get('PATH'))
        optional_lld = shutil.which('ld.lld', path=env.get('PATH'))
        cpu_model = next((line.partition(':')[2].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                          if line.startswith('model name')), platform.processor() or None)
        (args.out / 'context.json').write_text(json.dumps({
            'schema': SCHEMA, 'commit': command_output(['git', 'rev-parse', 'HEAD'], env),
            'tracked_changes': command_output(['git', 'status', '--porcelain', '--untracked-files=no'], env),
            'platform': platform.platform(), 'affinity': sorted(os.sched_getaffinity(0)),
            'cpu_model': cpu_model, 'initial_load_average': list(os.getloadavg()),
            'image_os': os.environ.get('ImageOS'), 'image_version': os.environ.get('ImageVersion'),
            'clang': str(args.clang), 'clang_sha256': sha256_file(args.clang),
            'clang_version': command_output([str(args.clang), '--version'], env),
            'clang_default_linker': command_output([default_ld, '--version'], env).splitlines()[0] if default_ld else None,
            'path_lld': command_output([optional_lld, '--version'], env) if optional_lld else None,
            'compiler': str(args.cli), 'compiler_sha256': sha256_file(args.cli),
            'compiler_version': command_output([str(args.cli), '--version'], env),
            'runtime_cache': 'disabled', 'os_page_cache': 'uncontrolled', 'std': 'bundled',
            'freak_home': env.get('FREAK_HOME'), 'sample_timeout_seconds': args.timeout,
            'stage2_sha256': sha256_file(args.stage2) if args.stage2 else None,
            'stage2_reference_c_sha256': args.stage2_reference_sha256,
            'stamp_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        }, indent=2) + '\n', encoding='utf-8')
        for case in sorted({lane.case for lane in selected}):
            snapshot(cases[case], args.out / 'fixtures' / case)
        samples = []
        with (args.out / 'samples.jsonl').open('w', encoding='utf-8') as raw:
            for trial in range(1, args.samples + 1):
                order = selected.copy()
                random.Random(93357 + trial).shuffle(order)
                for lane in order:
                    name = f'{lane.name}-{trial}'
                    logs = args.out / 'logs' / name
                    logs.mkdir(parents=True)
                    with tempfile.TemporaryDirectory(prefix=f'{name}-', dir=root) as work:
                        record = run_sample(lane, cases[lane.case], trial, Path(work), logs, env, args)
                    samples.append(record)
                    raw.write(json.dumps(record) + '\n')
                    raw.flush()
                    print(name, f'{record.get("wall_ns", 0) / 1e6:.1f} ms', record['error'] or 'verified', flush=True)
    summary = summarize(samples)
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    (args.out / 'summary.md').write_text(render_summary(summary), encoding='utf-8')
    # Correctness/provenance failures are real workflow errors; time values are
    # never pass/fail gates, and this workflow is not part of PR checks.
    return int(any(sample['error'] is not None for sample in samples))


if __name__ == '__main__':
    raise SystemExit(main())
