"""Test-only Ed25519 verification for a challenge-bound time-authority reply.

The strict native verifier and key pin must already be authenticated. There
is no network client, authority provisioning, time source or signer here.
"""
from dataclasses import dataclass
from pathlib import Path

import runtime_distribution as release
import runtime_distribution_session as session
import runtime_pack as pack

SIGNATURE_CONTEXT = b"freak-runtime-distribution-lab-time-evidence/1\x00"
SCHEMA = "freak-runtime-distribution-lab-time-evidence/1"
LIMIT = 4096


@dataclass(frozen=True, slots=True)
class VerifiedTimeAuthority:
    public_key_der: bytes
    public_key_pin: str
    exchange: object
    stage: Path

    def __call__(self, challenge):
        pack.require(type(challenge) is session.TimeChallenge and callable(self.exchange),
                     "time authority requires a fresh challenge and qualified exchange")
        pack.require(release._key(self.public_key_der) == release._sha(self.public_key_pin),
                     "time authority key pin mismatch")
        envelope = self.exchange(challenge)
        pack.require(type(envelope) is release.Envelope
                     and type(envelope.raw) is bytes and 0 < len(envelope.raw) <= LIMIT
                     and type(envelope.signature) is bytes,
                     "missing or oversized signed authority time")
        pack._authenticate(envelope.raw, envelope.signature, self.public_key_der, self.stage,
                           SIGNATURE_CONTEXT)
        doc = pack._parse_manifest(envelope.raw)
        release._fields(doc, "schema scope boot continuity nonce earliest latest", "signed time")
        pack.require((doc["schema"], doc["scope"], doc["boot"], doc["continuity"], doc["nonce"])
                     == (SCHEMA, challenge.scope, challenge.epoch.boot, challenge.epoch.continuity,
                         challenge.nonce.hex()),
                     "signed time is not for this exact boot, authority scope and challenge")
        return session.VerifiedTimeEvidence(challenge, doc["earliest"], doc["latest"])
