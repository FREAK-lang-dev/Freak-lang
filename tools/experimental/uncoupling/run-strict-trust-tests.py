#!/usr/bin/python3
"""Required exact release-trust lab regression gate; a skip fails the gate."""
import argparse
from pathlib import Path
import sys
import unittest

import runtime_pack as pack
import strict_trust_test_support as support

here = Path(__file__).absolute().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("adapter", type=Path)
parser.add_argument("adapter_sha256")
args = parser.parse_args()
try:
    support.adapter = args.adapter.absolute()
    support.adapter_sha256 = args.adapter_sha256
    pack.initialize_strict_verifier(support.adapter, support.adapter_sha256)
except (OSError, pack.PackError) as err:
    parser.exit(2, f"strict trust regression gate: {err}\n")
suite = unittest.defaultTestLoader.discover(str(here), "test_*.py")
result = unittest.TextTestRunner(verbosity=2).run(suite)
if result.skipped:
    print("strict trust regression gate refuses skipped tests:", file=sys.stderr)
    for test, reason in result.skipped:
        print(f"  {test.id()}: {reason}", file=sys.stderr)
sys.exit(not result.wasSuccessful() or bool(result.skipped) or result.testsRun == 0)
