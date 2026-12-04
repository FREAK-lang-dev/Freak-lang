"""Short-lived lab coordination of trusted time and installation identity.

Authenticated time, clock continuity and protected state come from the
verified installer boundary, not the downloaded pack or the local journal.
"""
from dataclasses import dataclass
from pathlib import Path
import secrets
from threading import Lock
import time

import runtime_distribution as release
import runtime_distribution_state as state
from runtime_distribution_store_identity import InstallStorePin
import runtime_pack as pack

NANOSECONDS = 1_000_000_000
MAX_WINDOW_SECONDS = 3600
MAX_ROUND_TRIP_NS = NANOSECONDS
MAX_AUTHORITY_WIDTH_SECONDS = 2


@dataclass(frozen=True, slots=True)
class ClockEpoch:
    # Must identify the current verified boot and the qualified clock
    # source/continuity generation, including detected resets or replacement.
    boot: str
    continuity: str


@dataclass(frozen=True, slots=True)
class ClockReading:
    epoch: ClockEpoch
    boottime_ns: int


@dataclass(frozen=True, slots=True)
class LinuxBootClock:
    # Supplied by the authenticated bootstrap, not the downloaded release.
    read_verified_epoch: object

    def __call__(self):
        try:
            before = self.read_verified_epoch()
            value = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
            after = self.read_verified_epoch()
        except (AttributeError, OSError) as exc:
            raise pack.PackError("suspend-inclusive trusted clock unavailable") from exc
        pack.require(before == after, "trusted clock epoch changed during observation")
        return ClockReading(before, value)


@dataclass(frozen=True, slots=True)
class TimeChallenge:
    # A stable, verified protection domain across restarts and upgrades.
    scope: str
    epoch: ClockEpoch
    nonce: bytes


@dataclass(frozen=True, slots=True)
class VerifiedTimeEvidence:
    # Produced only by the authenticated time service adapter after verifying
    # the exact challenge and authority. The interval bounds UTC at signing,
    # expressed as outward-rounded inclusive Unix-second bounds.
    challenge: TimeChallenge
    earliest: int
    latest: int


@dataclass(frozen=True, slots=True)
class TimeBounds:
    earliest: int
    latest: int


@dataclass(frozen=True, slots=True)
class ProtectedTimeMark:
    # Latest conservative expiry-enforcement decision actually observed.
    latest: int
    # Maximum signed rollback issuance admitted for this protection scope.
    signed_issued: int  # 0 means no authenticated rollback has been admitted.


def _reading(read_clock):
    try:
        value = read_clock()
    except OSError as exc:
        raise pack.PackError("trusted clock unavailable") from exc
    pack.require(type(value) is ClockReading and type(value.epoch) is ClockEpoch
                 and type(value.epoch.boot) is str and bool(value.epoch.boot)
                 and type(value.epoch.continuity) is str and bool(value.epoch.continuity)
                 and type(value.boottime_ns) is int and value.boottime_ns >= 0,
                 "trusted clock observation invalid")
    return value


def _ceil(value, divisor):
    return (value + divisor - 1) // divisor


class TrustedTimeSession:
    """Bounded holdover, with conservative expiry and protected high-water.

    All three provider operations are trust contracts. This lab does not
    implement authenticated UTC provisioning, boot attestation, or protected
    persistent state. There is deliberately no filesystem or wall fallback.
    """

    @classmethod
    def acquire(cls, scope, read_clock, verified_authority, retain_latest, *,
                window_seconds, rate_error_ppm):
        """Obtain fresh verified evidence or reject; never renew from an old lease.

        retain_latest(scope, latest, issued) must atomically retain and
        return independent component-wise maxima with the durable protected
        record for this scope. Absence, uncertainty or unavailability must
        raise, never initialize from caller input. Bootstrap chooses the
        qualified rate bound and window; neither is controlled by a release.
        """
        pack.require(type(scope) is str and bool(scope)
                     and callable(read_clock) and callable(verified_authority) and callable(retain_latest)
                     and type(window_seconds) is int and 1 <= window_seconds <= MAX_WINDOW_SECONDS
                     and type(rate_error_ppm) is int and 0 <= rate_error_ppm < 1_000_000,
                     "trusted-time providers and bounded clock policy are required")
        challenge_nonce = secrets.token_bytes(32)
        started = _reading(read_clock)
        challenge = TimeChallenge(scope, started.epoch, challenge_nonce)
        try:
            sample = verified_authority(challenge)
        except OSError as exc:
            raise pack.PackError("fresh authenticated time unavailable") from exc
        pack.require(type(sample) is VerifiedTimeEvidence and sample.challenge == challenge,
                     "fresh authenticated time required for this boot and challenge")
        pack.require(release._time(sample.earliest) and release._time(sample.latest)
                     and 0 <= sample.latest - sample.earliest <= MAX_AUTHORITY_WIDTH_SECONDS,
                     "verified authority time bounds are invalid or too wide")
        received = _reading(read_clock)
        pack.require(started.epoch == received.epoch
                     and 0 <= received.boottime_ns - started.boottime_ns <= MAX_ROUND_TRIP_NS,
                     "time acquisition exceeded bounds or trusted clock epoch changed")
        session = cls()
        session._scope = scope
        session._clock = read_clock
        session._retain_latest = retain_latest
        session._started = started
        session._received = received
        session._sample = sample
        session._age_limit_ns = window_seconds * NANOSECONDS
        session._rate = rate_error_ppm
        session._last_boottime = received.boottime_ns
        session._last_mark = ProtectedTimeMark(0, 0)
        session._usable = True
        session._lock = Lock()
        session._current_time(acquiring=True)  # No session succeeds without protected state.
        return session

    def _checked_bounds(self):
        current = _reading(self._clock)
        pack.require(current.epoch == self._started.epoch
                     and current.boottime_ns >= self._last_boottime,
                     "trusted clock continuity changed; reacquire authenticated time")
        self._last_boottime = current.boottime_ns
        elapsed_from_start = current.boottime_ns - self._started.boottime_ns
        pack.require(elapsed_from_start < self._age_limit_ns,
                     "trusted-time holdover expired; reacquire authenticated time")
        elapsed_from_receipt = current.boottime_ns - self._received.boottime_ns
        # The authority signed between start and receipt. For the upper bound
        # use all elapsed time since start; for the lower bound use elapsed
        # time only since receipt. The bootstrap policy bounds rate error as
        # a fraction of *observed* elapsed time, not an oscillator spec.
        lower, upper = elapsed_from_receipt, elapsed_from_start
        lower = max(0, lower - _ceil(lower * self._rate, 1_000_000))
        upper += _ceil(upper * self._rate, 1_000_000)
        earliest = self._sample.earliest + lower // NANOSECONDS
        latest = self._sample.latest + _ceil(upper, NANOSECONDS)
        pack.require(release._time(earliest) and release._time(latest),
                     "trusted time is out of range")
        return TimeBounds(earliest, latest)

    def current_time(self):
        return self._current_time()

    def _current_time(self, *, acquiring=False, signed_issued=0):
        """Retain decision time and signed issuance without trusting either as current UTC."""
        pack.require(hasattr(self, "_lock"), "trusted time must be acquired")
        with self._lock:
            pack.require(self._usable, "trusted-time session requires fresh acquisition")
            try:
                observed = self._checked_bounds()
                for _ in range(3):
                    pack.require(signed_issued <= observed.earliest,
                                 "rollback authorization is not yet provably issued")
                    mark = self._retain_latest(self._scope, observed.latest, signed_issued)
                    pack.require(type(mark) is ProtectedTimeMark and release._time(mark.latest)
                                 and type(mark.signed_issued) is int
                                 and 0 <= mark.signed_issued <= mark.latest
                                 and mark.latest >= max(observed.latest, self._last_mark.latest)
                                 and mark.signed_issued >= max(signed_issued, self._last_mark.signed_issued),
                                 "protected decision-time floor is invalid or unavailable")
                    self._last_mark = mark
                    observed = self._checked_bounds()  # State I/O consumes time too.
                    issued_at = self._sample.earliest if acquiring else observed.earliest
                    pack.require(issued_at >= mark.signed_issued,
                                 "trusted time is below the protected signed issuance floor")
                    if observed.latest <= mark.latest:
                        return TimeBounds(observed.earliest, mark.latest)
                raise pack.PackError("cannot bound fresh time after protected state update")
            except (OSError, pack.PackError) as exc:
                self._usable = False
                if isinstance(exc, OSError):
                    raise pack.PackError("protected trusted-time state unavailable") from exc
                raise

    def require_current(self, metadata, where):
        pack.require(type(metadata) is release.ReleaseBinding, "verified release metadata required")
        bounded = self.current_time()
        pack.require(metadata.not_before is None or
                     (release._time(metadata.not_before) and metadata.not_before <= bounded.earliest),
                     "rollback authorization is not yet provably issued")
        if metadata.not_before is not None:
            bounded = self._current_time(signed_issued=metadata.not_before)
        pack.require(bounded.latest <= metadata.deadline, "verified release expired " + where)

    def verify_release(self, policy, floor, install, recipe, attest, index, select, stage, *, rollback=None, observations=None):
        """Verify issuance against UTC lower bound and expiry against latest/retained time."""
        before = self.current_time()
        metadata = release.verify_release(policy, floor, before.earliest, install, recipe, attest,
                                          index, select, stage, rollback=rollback, observations=observations)
        self.require_current(metadata, "during release verification")
        return metadata


def publish_native(directory: Path, expected, admitted, policy, install, clock, store):
    """Lab-only state publish after a fresh time and authenticated store check.

    It intentionally does not launch a binary. The existing native admission,
    actual loader closure, cache receipt verification and final launch all
    remain separate acceptance checks.
    """
    pack.require(type(clock) is TrustedTimeSession and type(store) is InstallStorePin
                 and type(policy) is release.Policy and type(install) is release.Installation,
                 "trusted installation state and clock are required")
    pack.require(type(admitted) is release.NativeAdvance, "verified native admission required")
    meta = admitted.metadata
    pack.require(policy.digest == meta.policy_sha and install.digest == meta.install_sha
                 and install.policy_sha == policy.digest, "verified metadata is from another installation")
    clock.require_current(meta, "before use")
    state.commit(directory, expected, admitted, store_pin=store,
                 validate_fresh=lambda: clock.require_current(meta, "before publication"))
    clock.require_current(meta, "after publication")
