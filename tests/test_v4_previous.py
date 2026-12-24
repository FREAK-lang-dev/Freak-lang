"""previous_v4.py: only the archive previous-v4.lock names may run."""
import hashlib
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "compiler" / "v4" / "tools"))
import build_v4  # noqa: E402
import previous_v4  # noqa: E402

TARGET = "x86_64-unknown-linux-gnu"
FILES = {
    f"freak/v4/freak-v4-engine{previous_v4.EXE}": b"engine",
    "freak/v4/runtime/objects/a.o": b"object",
    "freak/bin/freak": b"not part of the V4 bundle",
}


def tar_of(files: dict[str, bytes], link: str | None = None) -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        if link is not None:
            info = tarfile.TarInfo(link)
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            tar.addfile(info)
    return data.getvalue()


class PreviousV4Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.work = self.root / "work"

    def fetch(self, served: bytes, pinned: bytes | None = None, asset: str = "freak.tar.gz"):
        (self.root / asset).write_bytes(served)
        digest = hashlib.sha256(served if pinned is None else pinned).hexdigest()
        lock = self.root / "previous-v4.lock"
        lock.write_text(f"{previous_v4.LOCK_HEADER}\nrelease v9.9.9\n"
                        f"url {self.root.as_uri()}/{{asset}}\nasset {TARGET} {asset} {digest}\n",
                        encoding="utf-8")
        with mock.patch.object(previous_v4, "LOCK", lock):
            return previous_v4.fetch(TARGET, self.work)

    def test_checked_in_lock_pins_every_release_host(self):
        lock = previous_v4.parse_lock(previous_v4.LOCK.read_text(encoding="utf-8"))
        self.assertEqual(set(lock.assets), {
            "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
            "aarch64-apple-darwin", "x86_64-w64-windows-gnu"})

    def test_matching_archive_unpacks_only_the_v4_bundle(self):
        previous = self.fetch(tar_of(FILES))
        self.assertEqual(previous.engine.read_bytes(), b"engine")
        self.assertEqual([path.name for path in previous.objects], ["a.o"])
        self.assertFalse(list(self.work.rglob("freak")))

    def test_zip_archive(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as bundle:
            for name, content in FILES.items():
                bundle.writestr(name, content)
        self.assertEqual(self.fetch(data.getvalue(), asset="freak.zip").engine.read_bytes(), b"engine")

    def test_wrong_checksum_is_refused_before_unpacking(self):
        with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
            self.fetch(tar_of(FILES), pinned=b"what the lock was made for")
        self.assertEqual(list(self.work.iterdir()), [])

    def test_changed_cache_is_restored(self):
        previous = self.fetch(tar_of(FILES))
        previous.engine.write_bytes(b"tampered")
        (self.work / "v9.9.9-freak.tar.gz").write_bytes(b"tampered")
        self.assertEqual(self.fetch(tar_of(FILES)).engine.read_bytes(), b"engine")

    def test_unsafe_paths_and_links(self):
        with self.assertRaisesRegex(RuntimeError, "unsafe path"):
            self.fetch(tar_of({"freak/v4/../../escape": b"x"}))
        self.fetch(tar_of(FILES, link="freak/v4/runtime/objects/evil.o"))
        self.assertFalse((self.work / "bundle/runtime/objects/evil.o").exists())

    def test_bad_locks(self):
        good = f"{previous_v4.LOCK_HEADER}\nrelease v1\nurl u\nasset {TARGET} a {'0' * 64}\n"
        previous_v4.parse_lock(good)
        for bad in ("", good.replace("LOCK-1", "LOCK-2"), good.replace("release v1\n", ""),
                    good.replace("0" * 64, "0" * 63), good + "release v2\n",
                    good + f"asset {TARGET} b {'1' * 64}\n"):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                previous_v4.parse_lock(bad)

    def test_link_uses_the_release_runtime_only(self):
        previous = self.fetch(tar_of(FILES))
        command = previous_v4.link_command("clang", previous, Path("m.ll"), Path("out"), 2)
        self.assertIn(str(previous.objects[0]), command)
        self.assertFalse([part for part in command if str(build_v4.checks.RUNTIME_ROOT) in part])


if __name__ == "__main__":
    unittest.main()
