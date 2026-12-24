"""Temporary probe (not for merge): loop the multi-worker fan-out of
tests/v3_v35_http.py on Windows and, when a client stalls, record which
phase stalled, the TCP table for the port, and every server process stack."""
import os, shutil, socket, subprocess, sys, tempfile, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests'))
import v3_v35_http as h

CDB = Path(r'C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\cdb.exe')

def get(port, path, phase):
    phase[0] = 'connect'
    with socket.create_connection(('127.0.0.1', port), timeout=4) as c:
        phase[0] = 'send'; c.settimeout(4); c.sendall(h.request(path, headers=[('Connection', 'close')])); out = b''
        phase[0] = 'recv-first'; phase[1] = time.monotonic()
        while chunk := c.recv(4096):
            out += chunk; phase[0] = 'recv-rest'
    phase[0] = 'done'
    return h.parse_response(out)

def snapshot(exe, port, phases, server):
    print('=== STALL', {i: p[0] for i, p in enumerate(phases)}, flush=True)
    print(subprocess.run(['netstat', '-ano', '-p', 'TCP'], capture_output=True, text=True).stdout.replace('\r', ''), flush=True)
    ps = "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'httpprobe*' } | ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId)\" }"
    rows = subprocess.run(['powershell', '-NoProfile', '-Command', ps], capture_output=True, text=True).stdout
    print('processes (pid ppid):', rows.split('\n'), flush=True)
    pids = [int(r.split()[0]) for r in rows.splitlines() if r.strip()]
    print('port', port, 'parent', server.process.pid, 'processes', pids, flush=True)
    for pid in pids:
        if CDB.exists():
            r = subprocess.run([str(CDB), '-pv', '-p', str(pid), '-y', str(exe.parent), '-c', '~*k 30;qd'], capture_output=True, text=True, timeout=120)
            print(f'--- stacks pid {pid}\n' + r.stdout[-12000:], flush=True)
        else:
            print('cdb missing', flush=True)

def fan_out(exe, env):
    s = h.Server(exe, 'workers', env)
    try:
        seen = {}; lock = threading.Lock(); deadline = time.monotonic() + 30; failures = []
        phases = [['idle', 0.0] for _ in range(6)]
        def worker(i):
            try:
                while time.monotonic() < deadline:
                    with lock:
                        if len(seen) == 3: return
                    status, _, body = get(s.port, '/worker-hold', phases[i]); assert status == 200, body
                    index, pid = map(int, body.split())
                    with lock: seen.setdefault(index, pid)
            except Exception as error:
                failures.append((i, phases[i][0], repr(error)))
        snapped = [False]
        def watchdog():
            while any(t.is_alive() for t in threads):
                for p in phases:
                    if p[0] == 'recv-first' and time.monotonic() - p[1] > 2 and not snapped[0]:
                        snapped[0] = True; snapshot(exe, s.port, phases, s)
                time.sleep(0.05)
        threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(6)]
        for t in threads: t.start()
        dog = threading.Thread(target=watchdog, daemon=True); dog.start()
        for t in threads: t.join(35)
        dog.join(600)
        return failures, len(seen)
    finally:
        s.abort()

def main():
    print('cdb present:', CDB.exists(), flush=True)
    clang = shutil.which(os.environ.get('FREAK_CLANG', 'clang')); assert clang
    runtime, vendor = h.runtime_inputs(None)
    env = os.environ.copy()
    with tempfile.TemporaryDirectory(prefix='fanout-') as tmp:
        root = Path(tmp); src = root / 'http.c'; src.write_text(h.HARNESS)
        for name, value in (('stream.bin', b'x' * 64), ('small.bin', b'AAAA')):
            (root / name).write_bytes(value)
        env['FREAK_HTTP_TEST_FILE'] = str(root / 'stream.bin'); env['FREAK_HTTP_TEST_SMALL_FILE'] = str(root / 'small.bin'); env['FREAK_HTTP_TEST_BIG_FILE'] = str(root / 'small.bin')
        exe = root / 'httpprobe'
        cmd = [clang, str(src), str(runtime / 'freak_llvm_runtime.c'), f'-I{runtime}', '-O2', '-g', '-gcodeview', '-DFREAK_RUNTIME_OWNERSHIP_AUDIT=1', '-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT=1', '-lws2_32', '-lshell32', '-fuse-ld=lld', '-Wl,/debug', '-o', str(exe)]
        c = subprocess.run(cmd, capture_output=True, text=True); assert c.returncode == 0, c.stderr
        rounds = int(os.environ.get('PROBE_ROUNDS', '600')); stalls = 0
        for n in range(rounds):
            failures, seen = fan_out(exe, env)
            if failures:
                stalls += 1; print(f'round {n}: FAIL seen={seen} {failures}', flush=True)
                if stalls >= 3: break
            elif n % 25 == 0: print(f'round {n}: ok', flush=True)
        print(f'stalls {stalls} in {n + 1} rounds', flush=True)

if __name__ == '__main__': main()
