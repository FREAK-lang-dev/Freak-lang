#!/usr/bin/env python3
"""Required strict profile oracle: public verification vectors, not signed FREAK metadata."""
import argparse
from collections import Counter
import ctypes
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys


FIXTURES = Path(__file__).resolve().with_name("fixtures")
# RFC 8410's exact Ed25519 SPKI wrapping; change only for an approved wire policy.
ED25519_SPKI_PREFIX = bytes.fromhex("302a300506032b6570032100")
# Intentionally pinned public oracle, not observed implementation output.
PINNED_WYCHEPROOF_SHA256 = "ea80ffebac085e21cb9d3e903e7fa2b448d96702da5b31f061d0b83b430b74b3"
PINNED_RFC_PUBLIC_VECTOR_SHA256 = "6637318a4e71d98edfffa341cd841e6828f6114f06f5f2850a99f0efe014c285"
EXPECTED_CORPORA = {
    "Wycheproof": {"acceptable": 29, "invalid": 64, "valid": 117},
    "RFC 8032 §7.1": {"valid": 5},
}
# The enum comes from the maintained adapter ABI contract (not timestamp/build IDs).
ADMIT, REJECT, MALFORMED = 0, 1, 2
POINT_REFUSAL_TAGS = frozenset({"SmallOrderPublicKey", "MixedOrderPublicKey"})


@dataclass(frozen=True)
class Vector:
    suite: str
    name: str
    der: bytes
    signature: bytes
    message: bytes
    label: str
    flags: tuple[str, ...] = ()


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def unique_pairs(items):
    result = {}
    for key, value in items:
        require(key not in result, f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def read_pin(path, digest):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, f"unreviewed fixture: {path.name}")
    return json.loads(data, object_pairs_hook=unique_pairs)


def load_vectors():
    wy = read_pin(FIXTURES / "wycheproof-ed25519.json", PINNED_WYCHEPROOF_SHA256)
    require((wy["algorithm"], wy["schema"]) == ("EDDSA", "eddsa_verify_schema_v1.json"),
            "unexpected Wycheproof schema")
    rows = []
    for group in wy["testGroups"]:
        pub = group["publicKey"]
        require(pub["curve"] == "edwards25519", "unexpected Wycheproof key type")
        der = bytes.fromhex(group["publicKeyDer"])
        require(der == ED25519_SPKI_PREFIX + bytes.fromhex(pub["pk"]), "invalid fixture SPKI wrapper")
        for test in group["tests"]:
            rows.append(Vector("Wycheproof", str(test["tcId"]), der, bytes.fromhex(test["sig"]),
                               bytes.fromhex(test["msg"]), test["result"], tuple(test["flags"])))
    require(len(rows) == wy["numberOfTests"], "Wycheproof row count mismatch")

    rfc = read_pin(FIXTURES / "rfc8032-7.1-public.json", PINNED_RFC_PUBLIC_VECTOR_SHA256)
    for row in rfc["vectors"]:
        rows.append(Vector("RFC 8032 §7.1", row["id"],
                           ED25519_SPKI_PREFIX + bytes.fromhex(row["public_key"]),
                           bytes.fromhex(row["signature"]), bytes.fromhex(row["message"]), "valid"))
    counts = {suite: dict(Counter(v.label for v in rows if v.suite == suite))
              for suite in {v.suite for v in rows}}
    require(counts == EXPECTED_CORPORA, "mandatory suite inventory or interpretation changed")
    require(len({(v.suite, v.name) for v in rows}) == len(rows), "repeat vector ID")
    return rows


def bind(library, name, buffers):
    entry = getattr(library, name)
    entry.argtypes = [ctypes.c_char_p, ctypes.c_size_t] * buffers
    entry.restype = ctypes.c_int
    return entry


def invoke(entry, *values):
    # ctypes passes b"" as a valid pointer to a zero-length byte string.
    return entry(*(item for data in values for item in (data, len(data))))


def checked_status(status, subject):
    require(status in (ADMIT, REJECT, MALFORMED),
            f"{subject}: unexpected verification status {status} (infrastructure failure)")
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", type=Path, required=True, help="ordinary production-policy ABI")
    parser.add_argument("--raw-test-bridge", type=Path, required=True, help="test-only same-source ABI")
    parser.add_argument("--result", type=Path, required=True, help="stable per-row results, not ELF digests")
    args = parser.parse_args()
    require(sys.platform.startswith("linux") and os.uname().machine == "x86_64",
            "strict verifier gate currently supports Linux x86-64 only")
    corpus = load_vectors()
    adapter = ctypes.CDLL(str(args.adapter.resolve(strict=True)), mode=os.RTLD_NOW | os.RTLD_LOCAL)
    test = ctypes.CDLL(str(args.raw_test_bridge.resolve(strict=True)), mode=os.RTLD_NOW | os.RTLD_LOCAL)
    require(not hasattr(adapter, "freak_ed25519_verify_raw_test"), "raw test API leaked into product adapter")
    require(not hasattr(test, "freak_lab_verify_ed25519"), "product API unexpectedly exported via test DSO")
    raw_verify = bind(test, "freak_ed25519_verify_raw_test", 3)
    verify = bind(adapter, "freak_lab_verify_ed25519", 4)
    admit = bind(adapter, "freak_ed25519_public_key_admit", 1)
    results, errors = [], []
    observed_keys = {}
    for row in corpus:
        label = f"{row.suite}:{row.name}"
        expected = row.label == "valid"   # approved policy is stricter than 'acceptable' upstream
        raw = checked_status(invoke(raw_verify, row.der, row.signature, row.message), label)
        if (raw == ADMIT) != expected:
            errors.append(f"{label}: raw decision disagreed with approved {row.label} oracle")
        key = checked_status(invoke(admit, row.der), label)
        previous = observed_keys.setdefault(row.der, key)
        if previous != key:
            errors.append(f"{label}: same key yielded inconsistent admission")
        expected_key = (True if expected else
                        False if POINT_REFUSAL_TAGS.intersection(row.flags) else None)
        if expected_key is not None and (key == ADMIT) != expected_key:
            errors.append(f"{label}: public-key policy disagreed with the known corpus classification")

        # Preserves exact bytes while testing the actual production wrapper.
        # This is transcript splitting, not a claim that the input is a valid trust-role envelope.
        # Separate real metadata/role suite in run_gate.sh covers domains and canonical parsing.
        if len(row.message) >= 2:
            wire = checked_status(invoke(verify, row.der, row.signature, row.message[:1], row.message[1:]), label)
            wrapper = {"covered": True, "accepts": wire == ADMIT, "status": wire}
            if (wire == ADMIT) != expected:
                errors.append(f"{label}: exact bounded wrapper disagreed with oracle")
        else:
            wrapper = {"covered": False, "reason": "published transcript has fewer than two bytes"}
        results.append({"suite": row.suite, "id": row.name, "upstream_label": row.label,
                        "expected_accept": expected, "raw_accept": raw == ADMIT, "raw_status": raw,
                        "key_status": key, "expected_key_admission": expected_key, "wrapper": wrapper})

    # The RFC's unmodified valid zero-byte transcript never grants a production empty-domain or
    # empty-envelope exception. These controls are applicability tests, not trust-role simulations.
    empty = next(row for row in corpus if row.suite == "RFC 8032 §7.1" and row.message == b"")
    # Use a valid published two-byte signature to test empty domain/wire. The concatenation
    # remains a valid primitive transcript even though either product input is empty.
    two = next(row for row in corpus if row.suite == "RFC 8032 §7.1" and len(row.message) == 2)
    require(invoke(raw_verify, empty.der, empty.signature, b"") == ADMIT,
            "mandatory raw empty-message known answer was not verified")
    for context, envelope in ((b"", two.message), (two.message, b"")):
        require(invoke(verify, two.der, two.signature, context, envelope) == MALFORMED,
                "production ABI must refuse empty context and empty envelope")

    summary = {"schema": "freak.strict-ed25519.vector-decisions/v1", "raw_executed": len(results),
               "raw_accepted": sum(r["raw_accept"] for r in results),
               "wrapper_exercised": sum(r["wrapper"]["covered"] for r in results),
               "key_admission_called": len(results), "empty_message_is_raw_only": True, "rows": results,
               "failures": errors, "passed": not errors}
    args.result.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"PASS: {summary['raw_executed']} raw, {summary['wrapper_exercised']} wrapper and "
          f"{summary['key_admission_called']} key-admission calls; {summary['raw_accepted']} accepted.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (AttributeError, OSError, ValueError) as error:
        sys.exit(f"strict-policy gate failed: {error}")
