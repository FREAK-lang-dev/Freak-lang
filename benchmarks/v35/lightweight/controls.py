"""Destructive failure controls confined to an independent lab copy."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main(root):
    with tempfile.TemporaryDirectory() as name:
        work = Path(name) / 'trial-controls'
        work.mkdir(mode=0o700)
        install = Path(name) / 'fast'
        shutil.copytree(root / 'fast', install)
        source = work / 'bench.fk'
        source.write_text('task main() { say 42 }\n')
        output = work / 'bench'
        env = dict(os.environ, FREAK_STD='bundled')
        for key in ('FREAK_HOME', 'FREAK_IRBUILDER_SHADOW'):
            env.pop(key, None)

        def run(success, reason):
            output.write_bytes(b'stale')
            result = subprocess.run(['/usr/bin/python3', '-I', '-B', install / 'link.py',
                                     'overlap', 'O0', 'selective'], cwd=work, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=160)
            if success:
                if result.returncode or subprocess.check_output([output], cwd=work) != b'42\n':
                    raise RuntimeError(result.stdout)
            elif result.returncode == 0 or output.exists() or reason not in result.stdout:
                raise RuntimeError(result.stdout)

        run(True, None)
        for file in ('manifest.sig', 'runtime/O0/freak_runtime.o'):
            path = install / 'phase2/pack-O0' / file
            original = path.read_bytes()
            path.chmod(0o600)
            path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
            path.chmod(0o400)
            run(False, b'PackError')
            path.chmod(0o600)
            path.write_bytes(original)
            path.chmod(0o400)
        source.write_text('task main() { say missing_value }\n')
        run(False, b'fixture compilation failed')
        source.write_text('task main() { say 42 }\n')
        run(True, None)
        print('PASS signed pack, damaged signature, damaged object, invalid source, recovery')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve())
