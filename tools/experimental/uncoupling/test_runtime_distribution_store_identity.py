"""Defensive public state API checks; no attack workflow or production storage."""
from pathlib import Path
import tempfile
import unittest

import runtime_distribution as release
import runtime_distribution_state as state
from runtime_distribution_store_identity import InstallStorePin
import runtime_pack as pack


class StoreIdentityTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = self.home / "state"
        self.other = self.home / "separate-install-state"
        self.floor = release.Floor(1, "1" * 64, 1, "2" * 64, 1, "3" * 64)
        for directory in (self.store, self.other):
            directory.mkdir(mode=0o700)
            target = directory / state.FLOOR
            target.write_bytes(state.encode(self.floor))
            target.chmod(0o600)
        observation = self.store.stat()
        self.pin = InstallStorePin(observation.st_dev, observation.st_ino, observation.st_uid)
        self.advance = release.PolicyAdvance(self.floor)

    def test_matched_provisioning_enables_load_and_noop_publication(self):
        self.assertEqual(self.floor, state.load(self.store, store_pin=self.pin))
        state.commit(self.store, self.floor, self.advance, store_pin=self.pin)
        self.assertEqual(self.floor, state.load(self.store, store_pin=self.pin))

    def test_pin_mandatory_at_both_public_entry_points(self):
        with self.assertRaises(TypeError):
            state.load(self.store)
        with self.assertRaises(TypeError):
            state.commit(self.store, self.floor, self.advance)
        with self.assertRaisesRegex(pack.PackError, "authenticated release store identity is required"):
            state.load(self.store, store_pin=None)
        with self.assertRaisesRegex(pack.PackError, "authenticated release store identity is required"):
            state.commit(self.store, self.floor, self.advance, store_pin=None)
        self.assertFalse((self.store / state.LOCK).exists())

    def test_separately_provisioned_store_is_not_an_authorized_location(self):
        with self.assertRaisesRegex(pack.PackError, "no longer matches authenticated identity"):
            state.load(self.other, store_pin=self.pin)
        with self.assertRaisesRegex(pack.PackError, "no longer matches authenticated identity"):
            state.commit(self.other, self.floor, self.advance, store_pin=self.pin)
        self.assertFalse((self.other / state.LOCK).exists())
        self.assertEqual(state.encode(self.floor), (self.other / state.FLOOR).read_bytes())


if __name__ == "__main__":
    unittest.main()
