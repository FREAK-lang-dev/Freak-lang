"""Private, trusted lab install only. Keep the system Clang link driver."""
import os
from pathlib import Path
import runpy
import select
import subprocess
import sys
import tempfile


def wait_checked(process, seconds):
    # Python 3.11/12 wait(timeout) uses exponential backoff up to 50 ms.
    # Linux pidfds let us keep a deadline without polling on a timer.
    if process.poll() is None:
        fd = os.pidfd_open(process.pid)
        try:
            events = select.poll()
            events.register(fd, select.POLLIN)
            if not events.poll(seconds * 1000):
                raise subprocess.TimeoutExpired(process.args, seconds)
        finally:
            os.close(fd)
    if process.wait():
        raise subprocess.CalledProcessError(process.returncode, process.args)


def verified_link(profile, finish):
    install = Path(__file__).resolve().parent
    lab = install / 'phase2'
    # Trust the freshly produced, private lab install and verifier. Neither
    # the fixture directory nor the signed pack supplies the public key.
    worker = runpy.run_path(str(lab / 'freak-phase2-worker'))
    pack = worker['pack']
    check = worker['require']
    examine = worker['examine']
    config = worker['readjson'](lab / 'lab-qualification.json')
    cwd = Path.cwd()
    worker['gooddir'](cwd)
    check(profile in ('O0', 'O2', 'O3') and 'r15' not in config, 'unsupported pack')
    check(examine(install / 'bin/freak') == config['compiler'], 'compiler changed')
    for name in ('runtime', 'std'):
        check(worker['tree'](install / name) == config[name], 'payload changed')
    for name in ('python', 'openssl'):
        tool = 'python3' if name == 'python' else name
        check(examine(Path('/usr/bin', tool).resolve()) == config[name], 'tool changed')
    sysroot = config['host']['sysroot']
    for pin in sysroot.values():
        worker['host_path'](pin)
    trust = pack.PackTrust(bytes.fromhex(config['public_der']), config['public_sha256'],
                           config['required_pack_version'])
    request = pack.PackRequest(pack.X86_64_TARGET, pack.X86_64_ABI, 'x86-64', '',
                               pack.FREAK_ABI, pack.RUNTIME_API, config['source_commit'],
                               profile, 'core', pack.sysroot_identity(sysroot))
    with tempfile.TemporaryDirectory(dir=cwd) as temp:
        pending = Path(temp) / 'application'
        with worker['select_pack'](cwd, config, request, trust) as selected:
            finish()
            selected.recheck()
            args = [os.environ['FREAK_CLANG'], '-g', '-o', pending, 'bench.obj.ib.o',
                    '-' + profile, '-w', *selected.runtime_paths, '-lm']
            with subprocess.Popen(args) as linker:
                try:
                    wait_checked(linker, 30)
                finally:
                    if linker.poll() is None:
                        linker.kill()
            selected.recheck()
            digest = selected.manifest_sha256
        check(pending.is_file() and pending.stat().st_size > 0 and
              os.access(pending, os.X_OK), 'missing executable')
        os.replace(pending, 'bench')
    print('LW verified', profile, digest)


def build(lane, profile, lowering):
    if lane not in ('cache', 'serial', 'overlap') or profile not in ('O0', 'O2', 'O3'):
        raise ValueError('unknown benchmark configuration')
    if lowering not in ('full', 'selective'):
        raise ValueError('unknown lowering mode')
    install = Path(__file__).resolve().parent
    if (Path.cwd().parent != install.parent or not Path.cwd().name.startswith('trial-')
            or not Path(os.environ['FREAK_CLANG']).is_absolute()):
        raise ValueError('unexpected benchmark environment')
    args = [install / 'bin/freak', 'build', 'bench.fk', '--llvm', '--' + profile, '--timings=json']
    if lowering == 'selective':
        args.append('--selective-stdlib')
    if os.environ.get('LW_PARALLEL') == '1':
        args.append('--parallel-probes')
    for name in ('bench', 'bench.obj.ib.o', 'bench.fk.ll'):
        Path(name).unlink(missing_ok=True)
    env = dict(os.environ, LW_BENCH_PACK='0' if lane == 'cache' else '1')
    with subprocess.Popen(args, env=env) as compiler:
        def finish():
            try:
                wait_checked(compiler, 120)
            except subprocess.CalledProcessError as error:
                raise RuntimeError('fixture compilation failed') from error
            if not Path('bench.obj.ib.o').is_file():
                raise RuntimeError('expected fresh IRBuilder object')

        try:
            if lane != 'overlap':
                finish()
            if lane != 'cache':
                verified_link(profile, finish)
        finally:
            if compiler.poll() is None:
                compiler.kill()
                compiler.wait()


if __name__ == '__main__':
    build(*sys.argv[1:])
