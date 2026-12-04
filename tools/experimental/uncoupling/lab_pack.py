#!/usr/bin/python3
"""Issue test packs using process-local keys.

This lab helper never writes a private key to the filesystem or loads a release key.
"""

from contextlib import contextmanager
from dataclasses import dataclass, field
import fcntl
import os
from pathlib import Path
import subprocess

import runtime_pack as pack


LAB_PACK_VERSION = 1
# Producer-side fixture signing/keygen only; the strict importer has no CLI
# verification implementation or fallback.
OPENSSL = "/usr/bin/openssl"
CRYPTO_ENV = {"PATH": "", "LANG": "C", "LC_ALL": "C", "OPENSSL_CONF": "/dev/null"}


def fixture_operation(args):
    """Recognize only the exact disposable producer command families."""
    command = tuple(args)
    if command == ("genpkey", "-algorithm", "ED25519", "-provider", "default"):
        return "keygen"
    if (len(command) == 8 and
            command[:2] == ("pkey", "-in") and
            command[2].startswith("/proc/self/fd/") and
            command[3:] == ("-pubout", "-outform", "DER", "-provider", "default")):
        return "public_der"
    if (len(command) == 9 and command[:4] == ("pkeyutl", "-sign", "-rawin", "-inkey") and
            command[4].startswith("/proc/self/fd/") and command[5] == "-in" and
            command[6].startswith("/proc/self/fd/") and command[7:] == ("-provider", "default")):
        return "sign"
    return None


def _crypto(args, *, pass_fds=(), stdout=subprocess.PIPE):
    pack.require(fixture_operation(args) is not None, "only disposable fixture signing operations are allowed")
    try:
        proc = subprocess.run([OPENSSL, *args], env=CRYPTO_ENV,
                              stdin=subprocess.DEVNULL, stdout=stdout, stderr=subprocess.DEVNULL,
                              pass_fds=pass_fds, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise pack.PackError("OpenSSL unavailable for the ephemeral test pack") from err
    pack.require(proc.returncode == 0, "OpenSSL could not produce the ephemeral test signature/key")
    return proc.stdout


@contextmanager
def _memfd(label):
    fd = os.memfd_create(label, os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    try:
        yield fd
    finally:
        os.close(fd)


def _proc_fd(fd):
    return f"/proc/self/fd/{fd}"


def _seal(fd):
    fcntl.fcntl(fd, fcntl.F_ADD_SEALS,
                fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL)


@dataclass(slots=True)
class _LabKey:
    _fd: int = field(repr=False)
    public_key_der: bytes

    def trust(self, required_pack_version=LAB_PACK_VERSION):
        return pack.PackTrust(self.public_key_der, pack.admitted_key_fingerprint(self.public_key_der), required_pack_version)

    def sign(self, raw_manifest, *, signature_context=pack.SIGNATURE_CONTEXT):
        """Sign locally, only while the generated lab key is live."""
        pack.require(type(raw_manifest) is bytes and 0 < len(raw_manifest) <= pack.MANIFEST_LIMIT,
                     "lab signer only accepts bounded manifest bytes")
        pack.require(self._fd >= 0 and 0 < os.fstat(self._fd).st_size <= 256,
                     "ephemeral lab key is not active")
        message = signature_context + raw_manifest
        with _memfd("uncoupling-lab-manifest") as message_fd:
            pack.require(os.write(message_fd, message) == len(message), "short write to lab manifest")
            _seal(message_fd)
            result = _crypto(["pkeyutl", "-sign", "-rawin", "-inkey", _proc_fd(self._fd),
                              "-in", _proc_fd(message_fd), "-provider", "default"],
                             pass_fds=(self._fd, message_fd))
        pack.require(len(result) == pack.SIGNATURE_SIZE, "unexpected lab signature size")
        return result


@contextmanager
def ephemeral_lab_key():
    """Generate and hold a locally usable Ed25519 key in Linux anonymous memory."""
    with _memfd("uncoupling-lab-signing-key") as private_fd:
        _crypto(["genpkey", "-algorithm", "ED25519", "-provider", "default"], stdout=private_fd)
        _seal(private_fd)
        public_key_der = _crypto(["pkey", "-in", _proc_fd(private_fd), "-pubout", "-outform", "DER",
                                  "-provider", "default"], pass_fds=(private_fd,))
        key = _LabKey(private_fd, public_key_der)
        pack._validate_trust(key.trust())
        try:
            yield key
        finally:
            key._fd = -1


def _write_new(path, data):
    with path.open("xb") as out:
        out.write(data)
        out.flush()
        os.fchmod(out.fileno(), 0o400)
