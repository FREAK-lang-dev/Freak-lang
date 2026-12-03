#!/usr/bin/env python3
"""Exercise the shared C/LLVM artifact writer and its failure boundaries."""

import argparse
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import tempfile


NATIVE = r'''
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <stdio.h>
#include <string.h>
static FILE *output;
static const char *fault;
static int streams;
static int observe_buffer(FILE *, char *, int, size_t);
static size_t observe_write(const void *, size_t, size_t, FILE *);
static int observe_flush(FILE *);
static int observe_close(FILE *);
static int observe_sync(int);
#define setvbuf observe_buffer
#define fwrite observe_write
#define fflush observe_flush
#define fclose observe_close
#define fsync observe_sync
#include "freak_runtime.c"
#undef setvbuf
#undef fwrite
#undef fflush
#undef fclose
#undef fsync
extern int fsync(int);

static int observe_buffer(FILE *file, char *buffer, int mode, size_t size) {
    output = file;
    streams++;
    if (size != 65536 || mode != _IOFBF) abort();
    if (!strcmp(fault, "buffer")) return -1;
    return setvbuf(file, buffer, mode, size);
}
static size_t observe_write(const void *data, size_t size, size_t n, FILE *file) {
    if (file == output && !strcmp(fault, "short")) return fwrite(data, size, n - 1, file);
    return fwrite(data, size, n, file);
}
static int observe_flush(FILE *file) {
    int result = fflush(file);
    if (file == output && !strcmp(fault, "flush")) { errno = ENOSPC; return EOF; }
    return result;
}
static int observe_close(FILE *file) {
    bool ours = file == output;
    if (ours) output = NULL;
    int result = fclose(file);
    if (ours && !strcmp(fault, "close")) { errno = EIO; return EOF; }
    return result;
}
static int observe_sync(int descriptor) {
    if (output && descriptor == fileno(output) && !strcmp(fault, "sync")) { errno = EIO; return -1; }
    return fsync(descriptor);
}

int main(int argc, char **argv) {
    if (argc != 3) return 9;
    fault = argv[1];
    freak_word path = freak_word_lit(argv[2]);
    bool began = freak_compiler_output_begin(path);
    if (!strcmp(fault, "buffer") || !strcmp(fault, "open")) return began ? 9 : 0;
    if (!began) return 9;
    char large[65537];
    memset(large, !strcmp(fault, "alternate") ? 'A' : 'Z', sizeof(large));
    freak_word part = { .data = large, .length = sizeof(large) };
    static const char tail[] = "é日本🙂\0";
    freak_word suffix = { .data = tail, .length = sizeof(tail) - 1 };
    if (strcmp(fault, "empty")) {
        freak_compiler_output_append(freak_word_lit("start:"));
        for (int i = 0; i < 16; ++i) freak_compiler_output_append(part);
        freak_compiler_output_append(suffix);
        freak_compiler_output_append(freak_word_lit(""));
    }
    if (!strcmp(fault, "exit")) return 0;
    bool complete = freak_compiler_output_finish();
    if (!strcmp(fault, "directory") || !strcmp(fault, "short") ||
        !strcmp(fault, "flush") || !strcmp(fault, "sync") || !strcmp(fault, "close")) return complete ? 9 : 0;
    if (!complete || streams != 1 || output) return 9;
    if (!strcmp(fault, "sequence")) {
        if (!freak_compiler_output_begin(path)) return 9;
        freak_compiler_output_append(freak_word_lit("second"));
        if (!freak_compiler_output_finish() || streams != 2 || output) return 9;
    }
    return 0;
}
'''


def run(command, *, cwd):
    result = subprocess.run(command, cwd=cwd, capture_output=True, timeout=120)
    assert result.returncode == 0, (command, result.returncode, result.stdout, result.stderr)
    return result


def verify(args, work):
    repo = Path(__file__).resolve().parents[1]
    runtime = repo / 'freakc/runtime'
    flags = ['-' + args.optimization, '-g', '-I' + str(runtime)]
    if args.sanitize:
        flags += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all']
    adapter = work / 'writer.c'
    adapter.write_text(NATIVE, encoding='utf-8')
    probe = work / 'writer'
    run([args.clang, *flags, str(adapter), '-lm', '-o', str(probe)], cwd=work)

    path = work / 'output é 日本'
    full = b'start:' + b'Z' * (16 * 65537) + 'é日本🙂\0'.encode()
    run([probe, 'normal', path], cwd=work)
    assert path.read_bytes() == full
    for mode in ('short', 'flush', 'sync', 'close', 'buffer', 'exit'):
        run([probe, mode, path], cwd=work)
        assert path.read_bytes() == full, mode
        assert not list(work.glob('.freak-emit.freak-tmp-*')), mode
    for mode in ('short', 'flush', 'sync', 'close'):
        absent = work / 'absent'
        run([probe, mode, absent], cwd=work)
        assert not absent.exists(), mode
    run([probe, 'open', work / 'missing' / 'output'], cwd=work)
    directory = work / 'directory'
    directory.mkdir()
    run([probe, 'directory', directory], cwd=work)
    assert directory.is_dir()
    # Force the kernel to accept a partial write and then reject the rest.
    # Ignore SIGXFSZ in the child so the writer can report and clean up.
    def limit_file_size():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (8192, 8192))

    limited = subprocess.run([probe, 'normal', path], cwd=work, preexec_fn=limit_file_size,
                             capture_output=True, timeout=30)
    assert limited.returncode == 9, limited
    assert path.read_bytes() == full
    assert not list(work.glob('.freak-emit.freak-tmp-*'))
    run([probe, 'empty', path], cwd=work)
    assert path.read_bytes() == b''
    run([probe, 'sequence', path], cwd=work)
    assert path.read_bytes() == b'second'

    victim = work / 'neighbor'
    victim.write_bytes(b'neighbor')
    alias = work / 'alias'
    alias.symlink_to(victim)
    run([probe, 'normal', alias], cwd=work)
    assert not alias.is_symlink() and alias.read_bytes() == full and victim.read_bytes() == b'neighbor'

    first = subprocess.Popen([probe, 'normal', path], cwd=work)
    second = subprocess.Popen([probe, 'alternate', path], cwd=work)
    assert first.wait(timeout=30) == second.wait(timeout=30) == 0
    assert path.read_bytes() in (full, full.replace(b'Z', b'A'))
    assert not list(work.glob('.freak-emit.freak-tmp-*'))

    source = work / 'example.fk'
    source.write_text('task main() {\n    say "é日本🙂"\n}\n', encoding='utf-8')
    for backend, suffix in (('c', '.c'), ('llvm', '.ll')):
        emitted = Path(str(source) + suffix)
        emitted.symlink_to(victim)  # Exercise stale output invalidation in the standalone driver.
        run([args.compiler, source, '--' + backend], cwd=work)
        assert not emitted.is_symlink() and victim.read_bytes() == b'neighbor'
        artifact = emitted.read_bytes()
        assert artifact, backend
        options = ['--bootstrap-compat=v4-host-bootstrap-v1'] if backend == 'c' else []
        run([args.compiler, source, '--' + backend, *options], cwd=work)
        assert artifact == emitted.read_bytes(), backend
        binary = work / backend
        sources = [str(emitted), str(runtime / 'freak_runtime.c')]
        if backend == 'llvm':
            sources.append(str(runtime / 'freak_llvm_runtime.c'))
        run([args.clang, *flags, *sources, '-lm', '-o', str(binary)], cwd=work)
        result = run([binary], cwd=work)
        assert result.stdout == 'é日本🙂\n'.encode() and not result.stderr, result
    original = os.umask(0o400)
    try:
        run([args.compiler, source, '--c'], cwd=work)
    finally:
        os.umask(original)
    if os.getuid() != 0:
        directory.chmod(0o300)
        try:
            run([probe, 'normal', directory / 'output'], cwd=work)
        finally:
            directory.chmod(0o700)
        assert (directory / 'output').read_bytes() == full
    source.write_text(''.join(f'task t{i}() {{ say "task {i}" }}\n' for i in range(256)) +
                      'task main() { t255() }\n', encoding='utf-8')
    for backend, suffix in (('c', '.c'), ('llvm', '.ll')):
        emitted = Path(str(source) + suffix)
        assert emitted.is_file()  # A previous invocation populated the stale path.
        limited = subprocess.run([args.compiler, source, '--' + backend], cwd=work,
                                 preexec_fn=limit_file_size, capture_output=True, timeout=30)
        assert limited.returncode == 1, limited
        assert b'complete compiler output' in limited.stderr and b'Done.' not in limited.stdout, limited
        assert not emitted.exists() and not list(work.glob('.freak-emit.freak-tmp-*')), backend
    print('Buffered emission passed for C, V4 host C, and textual LLVM')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', type=lambda path: Path(path).resolve(), required=True)
    parser.add_argument('--clang', required=True)
    parser.add_argument('--optimization', default='O2')
    parser.add_argument('--sanitize', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    report = {'compiler': str(args.compiler), 'clang': args.clang,
              'sanitize': args.sanitize, 'optimization': args.optimization, 'status': 'failed'}
    try:
        with tempfile.TemporaryDirectory(prefix='writer-', dir=args.output.resolve()) as directory:
            verify(args, Path(directory))
        report['status'] = 'passed'
    except Exception as error:
        report['error'] = str(error)
        raise
    finally:
        (args.output / 'gate.json').write_text(json.dumps(report, indent=2) + '\n')
