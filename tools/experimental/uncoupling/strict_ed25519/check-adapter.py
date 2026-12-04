"""Defensive local smoke tests; the independent required gate covers all 215."""
import collections
import ctypes
import hashlib
import json
from pathlib import Path
import sys

OK = 0
POLICY_REJECTION = 1
BAD_INPUT = 2
ABI_POINTER_LENGTH = [ctypes.c_char_p, ctypes.c_size_t]
# Normative RFC 8410 DER prefix: its algorithm OID and absent parameters form
# part of the wire contract independently of the adapter being tested.
ED25519_SPKI = bytes.fromhex("302a300506032b6570032100")
WYCHEPROOF_SHA = "ea80ffebac085e21cb9d3e903e7fa2b448d96702da5b31f061d0b83b430b74b3"


def api(library, name, buffers):
    fn = getattr(library, name)
    fn.argtypes = ABI_POINTER_LENGTH * buffers
    fn.restype = ctypes.c_int
    return fn


def pair(values):
    return [component for value in values for component in (value, len(value))]


out = Path(sys.argv[1]).resolve(strict=True)
corpus = Path(sys.argv[2]).read_bytes()
assert hashlib.sha256(corpus).hexdigest() == WYCHEPROOF_SHA
vectors = json.loads(corpus)
adapter = ctypes.CDLL(str(out / "verifier.so"))
bridge = ctypes.CDLL(str(out / "verifier-test.so"))
for library, symbol in ((adapter, "freak_ed25519_verify_raw_test"),
                        (bridge, "freak_lab_verify_ed25519"),
                        (bridge, "freak_ed25519_public_key_admit")):
    assert not hasattr(library, symbol), (symbol, "unexpected DSO export")
admit = api(adapter, "freak_ed25519_public_key_admit", 1)
verify = api(adapter, "freak_lab_verify_ed25519", 4)
raw = api(bridge, "freak_ed25519_verify_raw_test", 3)
outcome = collections.Counter()
sample = None
for group in vectors["testGroups"]:
    der = ED25519_SPKI + bytes.fromhex(group["publicKey"]["pk"])
    for row in group["tests"]:
        signature, message = [bytes.fromhex(row[x]) for x in ("sig", "msg")]
        expected = row["result"] == "valid"
        # Oracle is upstream's definite valid bucket and the approved strict
        # rejection of the ambiguous cases, never another output of this DSO.
        result = raw(*pair((der, signature, message)))
        assert (result == OK) == expected and result in (OK, POLICY_REJECTION, BAD_INPUT), row["tcId"]
        outcome["raw-" + row["result"]] += 1
        if expected:
            assert admit(*pair((der,))) == OK
        if set(row["flags"]) & {"MixedOrderPublicKey", "SmallOrderPublicKey"}:
            assert admit(*pair((der,))) == POLICY_REJECTION, row["tcId"]
            outcome["point-key-refusal"] += 1
        if len(message) >= 2:
            context, envelope = message[:1], message[1:]
            assert verify(*pair((der, signature, context, envelope))) == result, row["tcId"]
            outcome["same-bytes-two-buffer"] += 1
            if expected and sample is None:
                sample = der, signature, context, envelope
assert outcome["raw-valid"] + outcome["raw-invalid"] + outcome["raw-acceptable"] == vectors["numberOfTests"]
assert sample is not None
der, sig, context, envelope = sample
assert verify(*pair((der, sig, b"", envelope))) == BAD_INPUT
assert verify(*pair((der, sig, context, b""))) == BAD_INPUT
assert verify(*pair((der, sig[:-1], context, envelope))) == BAD_INPUT
assert admit(None, 0) == BAD_INPUT
assert admit(*pair((der[:-1],))) == BAD_INPUT
assert admit(*pair((b"\x31" + der[1:],))) == BAD_INPUT
print(json.dumps(dict(sorted(outcome.items())), sort_keys=True))
