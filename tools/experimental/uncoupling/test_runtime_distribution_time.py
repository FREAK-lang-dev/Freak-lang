"""Defensive checks of the corrected session adapter, using synthetic clock/state."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import lab_pack
import runtime_distribution as release
import runtime_distribution_session as session
import runtime_distribution_state as state
import runtime_distribution_time_authority as time_authority
import runtime_pack as pack
import test_runtime_distribution as signed_fixtures

NOW = signed_fixtures.NOW
S = session.NANOSECONDS
SCOPE = "fixture install"


class Providers:
    """Trusted callback semantics, not an actual time authority or secure store."""

    def __init__(self):
        self.epoch = session.ClockEpoch("boot-a", "continuity-a")
        self.elapsed = 50 * S
        self.authority_time = NOW
        self.authority_width = 0
        self.authority_online = True
        self.store_online = True
        self.protected_high_water = NOW - 1
        self.protected_issued = 0
        self.challenges = []
        self.after_retain = lambda: None

    def read(self):
        return session.ClockReading(self.epoch, self.elapsed)

    def verify_time(self, challenge):
        self.challenges.append(challenge)
        if not self.authority_online:
            raise OSError("fixture: missing fresh time")
        return session.VerifiedTimeEvidence(challenge, self.authority_time,
                                            self.authority_time + self.authority_width)

    def retain(self, scope, decision_time, signed_issued):
        if not self.store_online or scope != SCOPE:
            raise OSError("fixture: missing protected time state")
        self.protected_high_water = max(self.protected_high_water, decision_time)
        self.protected_issued = max(self.protected_issued, signed_issued)
        self.after_retain()
        return session.ProtectedTimeMark(self.protected_high_water, self.protected_issued)

    def acquire(self, *, ttl=120, rate=0, authority=None, read_clock=None, retain=None):
        return session.TrustedTimeSession.acquire(
            SCOPE, self.read if read_clock is None else read_clock,
            self.verify_time if authority is None else authority,
            self.retain if retain is None else retain, window_seconds=ttl, rate_error_ppm=rate)


class SessionClockTests(unittest.TestCase):
    def setUp(self):
        self.source = Providers()

    def test_linux_adapter_uses_boot_clock_and_not_wall_or_legacy_monotonic(self):
        clock = session.LinuxBootClock(lambda: self.source.epoch)
        with (
            patch.object(session.time, "clock_gettime_ns", return_value=self.source.elapsed) as used,
            patch.object(session.time, "time", side_effect=AssertionError("wall clock read")),
            patch.object(session.time, "monotonic_ns", side_effect=AssertionError("legacy clock read")),
        ):
            active = self.source.acquire(read_clock=clock)
            self.assertEqual(active.current_time(), session.TimeBounds(NOW, NOW))
            self.assertGreaterEqual(used.call_count, 4)
            self.assertTrue(all(call.args == (session.time.CLOCK_BOOTTIME,)
                                for call in used.call_args_list))

    def test_wall_clock_can_move_both_directions_without_changing_trusted_result(self):
        active = self.source.acquire()
        for wall_time in (1, NOW + 100_000):
            with self.subTest(wall_time=wall_time), patch.object(session.time, "time", return_value=wall_time):
                self.assertEqual(active.current_time(), session.TimeBounds(NOW, NOW))

    def test_unavailable_boot_clock_never_falls_back_to_realtime(self):
        adapter = session.LinuxBootClock(lambda: self.source.epoch)
        with patch.object(session.time, "clock_gettime_ns", side_effect=OSError("unsupported")):
            with self.assertRaisesRegex(pack.PackError, "suspend-inclusive trusted clock unavailable"):
                self.source.acquire(read_clock=adapter)

    def test_boot_adapter_refuses_incoherent_epoch_read(self):
        changed = replace(self.source.epoch, continuity="new")
        values = iter((self.source.epoch, changed))
        adapter = session.LinuxBootClock(lambda: next(values))
        with patch.object(session.time, "clock_gettime_ns", return_value=self.source.elapsed):
            with self.assertRaisesRegex(pack.PackError, "epoch changed during observation"):
                adapter()

    def test_reboot_requires_fresh_time_and_retains_enforcement_floor(self):
        active = self.source.acquire()
        self.source.elapsed += 21 * S
        self.assertEqual(active.current_time().latest, NOW + 21)
        self.source.epoch = session.ClockEpoch("boot-b", "continuity-b")
        self.source.elapsed = 0
        with self.assertRaisesRegex(pack.PackError, "continuity changed"):
            active.current_time()
        self.source.authority_online = False
        with self.assertRaisesRegex(pack.PackError, "fresh authenticated time unavailable"):
            self.source.acquire()
        self.source.authority_online = True
        restored = self.source.acquire()
        self.assertEqual(restored.current_time(), session.TimeBounds(NOW, NOW + 21))
        self.assertEqual(self.source.challenges[-1].epoch.boot, "boot-b")

    def test_clock_replacement_requires_reacquisition_even_on_same_boot(self):
        old_epoch = self.source.epoch
        active = self.source.acquire()
        self.source.epoch = replace(old_epoch, continuity="replacement")
        with self.assertRaisesRegex(pack.PackError, "continuity changed"):
            active.current_time()
        self.source.epoch = old_epoch
        with self.assertRaisesRegex(pack.PackError, "fresh acquisition"):
            active.current_time()
        self.source.authority_time += 5
        fresh = self.source.acquire()
        self.assertEqual(fresh.current_time().latest, NOW + 5)
        self.assertNotEqual(self.source.challenges[0].nonce, self.source.challenges[1].nonce)

    def test_backward_elapsed_read_permanently_invalidates_session(self):
        active = self.source.acquire()
        self.source.elapsed += 10 * S
        active.current_time()
        self.source.elapsed -= 2 * S
        with self.assertRaisesRegex(pack.PackError, "continuity changed"):
            active.current_time()
        self.source.elapsed += 3 * S
        with self.assertRaisesRegex(pack.PackError, "fresh acquisition"):
            active.current_time()

    def test_offline_holdover_expires_and_cannot_renew_from_local_clock(self):
        active = self.source.acquire(ttl=4)
        self.source.authority_online = False
        self.source.elapsed += 3 * S
        self.assertEqual(active.current_time().latest, NOW + 3)
        self.source.elapsed += S
        with self.assertRaisesRegex(pack.PackError, "holdover expired"):
            active.current_time()
        with self.assertRaisesRegex(pack.PackError, "fresh authenticated time unavailable"):
            self.source.acquire()
        self.source.authority_online = True
        self.source.authority_time += 4
        self.assertEqual(self.source.acquire().current_time().latest, NOW + 4)

    def test_fresh_authenticated_time_does_not_replace_missing_protected_state(self):
        self.source.store_online = False
        with self.assertRaisesRegex(pack.PackError, "protected trusted-time state unavailable"):
            self.source.acquire()
        self.assertEqual(self.source.protected_high_water, NOW - 1)

    def test_previous_authority_evidence_does_not_match_new_challenge(self):
        self.source.acquire()
        prior = session.VerifiedTimeEvidence(self.source.challenges[0], NOW, NOW)
        with self.assertRaisesRegex(pack.PackError, "this boot and challenge"):
            self.source.acquire(authority=lambda _: prior)

    def test_acquisition_round_trip_and_interval_are_bounded(self):
        def slow(challenge):
            self.source.elapsed += S + 1
            return self.source.verify_time(challenge)
        with self.assertRaisesRegex(pack.PackError, "acquisition exceeded bounds"):
            self.source.acquire(authority=slow)
        self.source.authority_width = 3
        with self.assertRaisesRegex(pack.PackError, "bounds are invalid or too wide"):
            self.source.acquire()

    def test_subsecond_uncertainty_and_rate_error_round_expiry_outward(self):
        active = self.source.acquire(rate=500)
        self.source.elapsed += S
        self.assertEqual(active.current_time(), session.TimeBounds(NOW, NOW + 2))

    def test_time_is_checked_again_after_protected_state_io(self):
        active = self.source.acquire()
        def advance_once():
            self.source.elapsed += 2 * S
            self.source.after_retain = lambda: None
        self.source.after_retain = advance_once
        self.assertEqual(active.current_time(), session.TimeBounds(NOW + 2, NOW + 2))
        self.assertEqual(self.source.protected_high_water, NOW + 2)


class AuthoritySignatureTests(unittest.TestCase):
    def setUp(self):
        self.source = Providers()
        self.key = self.enterContext(lab_pack.ephemeral_lab_key())
        self.stage = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def sign(self, challenge, *, context=time_authority.SIGNATURE_CONTEXT, **changes):
        fields = {"schema": time_authority.SCHEMA, "scope": challenge.scope,
                  "boot": challenge.epoch.boot, "continuity": challenge.epoch.continuity,
                  "nonce": challenge.nonce.hex(), "earliest": NOW, "latest": NOW}
        raw = pack.canonical_json({**fields, **changes})
        return release.Envelope(raw, self.key.sign(raw, signature_context=context))

    def verifier(self, exchange, *, pin=None):
        return time_authority.VerifiedTimeAuthority(
            self.key.public_key_der, pin or pack.sha256(self.key.public_key_der), exchange, self.stage)

    def test_verified_ed25519_reply_is_bound_to_fresh_challenge(self):
        active = self.source.acquire(authority=self.verifier(self.sign))
        self.assertEqual(active.current_time(), session.TimeBounds(NOW, NOW))

    def test_canonical_signed_evidence_from_another_scope_or_challenge_is_refused(self):
        for changed in ({"scope": "another fixture"}, {"nonce": "00" * 32}, {"boot": "different"}):
            with self.subTest(changed=changed):
                adapter = self.verifier(lambda challenge: self.sign(challenge, **changed))
                with self.assertRaisesRegex(pack.PackError, "not for this exact boot"):
                    self.source.acquire(authority=adapter)

    def test_key_pin_and_signature_domain_are_mandatory(self):
        wrong_pin = self.verifier(self.sign, pin="0" * 64)
        with self.assertRaisesRegex(pack.PackError, "time authority key pin mismatch"):
            self.source.acquire(authority=wrong_pin)
        wrong_domain = self.verifier(lambda challenge: self.sign(
            challenge, context=release.context("rollback")))
        with self.assertRaisesRegex(pack.PackError, "Ed25519 signature verification failed"):
            self.source.acquire(authority=wrong_domain)


class SignedRollbackSessionTests(unittest.TestCase):
    def setUp(self):
        self.source = Providers()
        self.fx = signed_fixtures.DistributionTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        initial = self.fx.documents()
        self.floor = self.fx.verify(initial, self.fx.anchor(initial)).floor
        self.docs = self.fx.documents(index_serial=3, version=4)
        self.policy = release.verify_policy(self.docs[0], self.fx.keys["policy"].public_key_der,
                                            self.fx.ids["policy"], self.floor, NOW, self.fx.root)
        self.install = release.verify_install(self.policy, self.docs[1], self.fx.ids["install"],
                                              self.floor, NOW, "freak", self.fx.install_bytes,
                                              self.fx.root)

    def authorization(self, *, issued=NOW - 1, expires=NOW + 20):
        return self.fx.sign("rollback", {
            "policy": 1, "install": self.install.digest,
            "index": pack.sha256(self.docs[4].raw), "lane": "r15-fused",
            "profile": "O2", "version": 4,
            "manifest": pack.sha256(self.fx.native_manifest), "issued": issued,
            "expires": expires,
        }, key_role="policy")

    def verify(self, trusted_time, auth):
        return trusted_time.verify_release(
            self.policy, self.floor, self.install, (self.docs[2], self.fx.ids["recipe"]),
            (self.docs[3], self.fx.ids["attestation"]), (self.docs[4], self.fx.ids["index"]),
            ("r15-fused", "O2"), self.fx.root, rollback=auth,
            observations=self.fx.observations_for(self.docs))

    def test_resume_expiry_stays_expired_after_scope_bound_reacquisition(self):
        auth = self.authorization()
        original = self.source.acquire()
        accepted = self.verify(original, auth)
        self.assertEqual(accepted.deadline, NOW + 20)
        self.assertEqual(accepted.not_before, NOW - 1)
        self.source.elapsed += 21 * S  # Suspend-inclusive elapsed advance.
        with self.assertRaisesRegex(pack.PackError, "expired"):
            self.verify(original, auth)
        self.assertEqual(self.source.protected_high_water, NOW + 21)
        self.source.epoch = session.ClockEpoch("boot-b", "counter-b")
        self.source.elapsed = 0
        # The next qualified sample is slightly earlier in this synthetic
        # fixture. Protected enforcement time remains at least the old cutoff.
        reacquired = self.source.acquire()
        with self.assertRaisesRegex(pack.PackError, "expired"):
            self.verify(reacquired, auth)
        self.assertEqual(reacquired.current_time().latest, NOW + 21)

    def test_reacquisition_rejects_anchor_below_maximum_signed_issuance(self):
        first = self.source.acquire()
        later_issued = self.authorization(issued=NOW + 3)
        earlier_issued = self.authorization(issued=NOW + 1)
        self.source.elapsed += 4 * S
        self.verify(first, later_issued)
        self.verify(first, earlier_issued)
        self.assertEqual(self.source.protected_issued, NOW + 3)
        # A fresh authority exchange is not enough if its observation fails
        # the independently retained issuance floor.
        with self.assertRaisesRegex(pack.PackError, "below the protected signed issuance floor"):
            self.source.acquire()
        self.source.authority_time = NOW + 3
        self.assertEqual(self.source.acquire().current_time().latest, NOW + 4)

    def test_uncertainty_is_not_permission_before_the_signed_issuance_time(self):
        self.source.authority_width = 2
        auth = self.authorization(issued=NOW + 1)
        trusted_time = self.source.acquire()
        with self.assertRaisesRegex(pack.PackError, "invalid or expired exact rollback"):
            self.verify(trusted_time, auth)
        self.source.elapsed += S
        self.assertEqual(self.verify(trusted_time, auth).not_before, NOW + 1)

    def test_upper_bound_not_wall_or_lower_bound_controls_expiry(self):
        self.source.authority_width = 2
        auth = self.authorization(expires=NOW + 1)
        trusted_time = self.source.acquire()
        with self.assertRaisesRegex(pack.PackError, "expired during release verification"):
            self.verify(trusted_time, auth)


class PublicationClockTests(unittest.TestCase):
    def setUp(self):
        self.fx = signed_fixtures.DistributionTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.fixture = self.fx.session_fixture()

    def test_elapsed_time_while_flushing_staged_file_blocks_rename(self):
        original_flush = state.os.fsync
        def flush_then_resume(fd):
            original_flush(fd)
            self.fx.elapsed = 101 * S
        with patch.object(state.os, "fsync", side_effect=flush_then_resume):
            with self.assertRaisesRegex(pack.PackError, "expired before publication"):
                session.publish_native(self.fx.root, *self.fixture)
        self.assertEqual(state.load(self.fx.root, store_pin=self.fixture[-1]), self.fixture[0])

    def test_elapsed_time_after_rename_does_not_return_publication_permission(self):
        original_replace = state.os.replace
        def rename_then_resume(*args, **kwargs):
            original_replace(*args, **kwargs)
            self.fx.elapsed = 101 * S
        with patch.object(state.os, "replace", side_effect=rename_then_resume):
            with self.assertRaisesRegex(pack.PackError, "expired after publication"):
                session.publish_native(self.fx.root, *self.fixture)
        # Publication may have advanced floors; it never authorizes use after expiry.
        self.assertEqual(state.load(self.fx.root, store_pin=self.fixture[-1]), self.fixture[1].metadata.floor)


if __name__ == "__main__":
    unittest.main()
