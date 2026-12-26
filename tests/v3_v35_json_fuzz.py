#!/usr/bin/env python3
"""V3.5 JSON documents against Python's decoder, on generated input.

The parser reads plain strings, short numbers and whitespace in bulk and stores
small and large containers differently, so its mistakes would sit at size and
block boundaries that a hand-written corpus misses. Every document here is
valid, or a valid one with a few bytes damaged. FREAK has to accept exactly what
Python accepts (minus FREAK's documented limits and duplicate keys), and what it
serializes has to decode to the same value with every number spelled the same.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

# FREAK_JSON_*_LIMIT and the depth limit in freak_v35_json.inc. Written out on purpose: the test must
# notice when a limit moves.
MAX_DEPTH = 128
MAX_NUMBER = 1024
MAX_STRING = 262144

HARNESS = r'''
#include "freak_runtime.c"
#ifndef FREAK_V35_JSON_INCLUDED
#include "freak_v35_json.inc"
#endif
#define J(name) freak_json_document_##name
/* Input: u32 length + bytes, repeated. Output per document: u32 length + the
   serialized text, or 0xffffffff when the document was refused. */
int main(int argc, char **argv) {
    FILE *in = fopen(argv[argc-1], "rb"); uint32_t length;
    if (!in) return 3;
#ifdef _WIN32
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    int64_t kept = 0; /* the previous document stays alive, so nodes get reused around it */
    while (fread(&length, 4, 1, in) == 1) {
        int64_t bytes = freak_byte_buffer_with_capacity(length);
        freak_byte_buffer_record *record = freak_byte_buffer_require(bytes, "fuzz");
        if (length && fread(record->data, 1, length, in) != length) return 4;
        record->length = length;
        int64_t document = J(parse_bytes)(bytes); freak_byte_buffer_release(bytes);
        uint32_t size = 0xffffffffu;
        if (J(ok)(document)) {
            int64_t text = J(serialize_bytes)(document);
            record = freak_byte_buffer_require(text, "fuzz"); size = (uint32_t)record->length;
            fwrite(&size, 4, 1, stdout); fwrite(record->data, 1, size, stdout);
            freak_byte_buffer_release(text);
        } else fwrite(&size, 4, 1, stdout);
        if (kept) J(release)(kept);
        kept = document;
    }
    if (kept) J(release)(kept);
    return freak_byte_buffer_live_count ? 5 : 0;
}
'''

# Lengths around 16 and 80 bytes sit on both sides of the block scan.
PIECES = ["foo", "a\0b", 'x"y', "\\", "é", "猫", "🚀", "\r\n\t", "", "a" * 15, "b" * 16, "c" * 17,
          "a" * 80 + '"' + "b" * 80]
DAMAGE = [b"\\u12", b"\\ud83d\\ude80", b"\\ud800", b'"', b"[", b"]", b"{", b",", b"\\", b"-", b"e5",
          b".", b"0", b"\xc3", b"\xed\xa0\x80"]


def value(rng: random.Random, depth: int = 0):
    kind = rng.randrange(5 if depth > 6 else 8)
    if kind < 5:
        return [None, rng.random() < .5, rng.randint(-10**16, 10**16), rng.choice(PIECES), rng.random() * 1e9][kind]
    if kind < 7:
        return [value(rng, depth + 1) for _ in range(rng.randrange(9))]
    # Objects switch from a scan to a key table as they grow.
    count = rng.choice([0, 1, 3, 7, 8, 9, 20, 40]) if depth < 3 else 2
    return {f"{rng.choice(PIECES)}{i}": value(rng, depth + 1) for i in range(count)}


def damaged(rng: random.Random, source: bytes) -> bytes:
    data = bytearray(source)
    for _ in range(rng.randrange(1, 3)):
        at, how = rng.randrange(len(data) + 1), rng.randrange(5)
        if how == 0:
            del data[at:]
        elif how == 1:
            del data[at:at + 1]
        elif how == 2:
            data[at:at] = bytes([rng.randrange(256)])
        elif how == 3:
            data[at:at] = rng.choice(DAMAGE)
        else:
            other = rng.randrange(len(data) + 1)
            data[at:at] = data[min(at, other):max(at, other)][:200]
    return bytes(data)


def documents(seed: int, count: int) -> list[bytes]:
    rng, result = random.Random(seed), []
    for _ in range(count):
        source = json.dumps(value(rng), ensure_ascii=rng.random() < .5,
                            separators=rng.choice([(",", ":"), (", ", " : ")])).encode()
        result += [source] + [damaged(rng, source) for _ in range(4)]
    for size in (MAX_STRING, MAX_STRING + 1):
        result.append(b'"' + b"a" * size + b'"')
        result.append(b'"\\n' + b"a" * (size - 1) + b'"')
    for depth in (MAX_DEPTH - 1, MAX_DEPTH, MAX_DEPTH + 1):
        result.append(b"[" * depth + b"]" * depth)
    result += [b"1" * MAX_NUMBER, b"1" * (MAX_NUMBER + 1), b"", b" ", b"-", b"[01]", b"[1e+]", b"tru",
               b'{"a":1,"a":2}', b'{"\\u0061":1,"a":2}', b"\xef\xbb\xbf[]", b"[NaN]", b"Infinity",
               json.dumps({str(i): i for i in range(5000)}).encode()]
    return result


class Refused(Exception):
    pass


def expected(source: bytes):
    """Python's view of a document, or Refused where FREAK must not accept it."""
    def number(text):
        if len(text) > MAX_NUMBER:
            raise Refused
        return ("number", text)

    def members(pairs):
        if len({key for key, _ in pairs}) != len(pairs):
            raise Refused
        return dict(pairs)

    def constant(_):
        raise Refused

    def check(node, depth):
        if isinstance(node, str):
            if len(node.encode("utf-8")) > MAX_STRING:  # also refuses a lone surrogate
                raise Refused
        elif isinstance(node, (list, dict)):
            if depth > MAX_DEPTH:
                raise Refused
            for child in node:
                check(child, depth + 1)
            if isinstance(node, dict):
                for child in node.values():
                    check(child, depth + 1)

    try:
        tree = json.loads(source.decode("utf-8"), parse_int=number, parse_float=number,
                          parse_constant=constant, object_pairs_hook=members)
        check(tree, 1)
    except (ValueError, RecursionError):  # JSONDecodeError and both Unicode errors are ValueErrors
        raise Refused from None
    return tree


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clang", default=os.environ.get("FREAK_CLANG", "clang"))
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=600, help="valid documents; each also gets 4 damaged copies")
    args = parser.parse_args()
    clang = shutil.which(args.clang)
    assert clang, args.clang
    runtime = Path(__file__).resolve().parents[1] / "freakc/runtime"
    corpus = documents(args.seed, args.count)
    windows = sys.platform == "win32"
    builds = {"default": []}
    if not windows:
        builds["sanitized"] = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
    with tempfile.TemporaryDirectory(prefix="freak-json-fuzz-") as temporary:
        root = Path(temporary)
        harness, data = root / "fuzz.c", root / "corpus.bin"
        harness.write_text(("#include <io.h>\n#include <fcntl.h>\n" if windows else "") + HARNESS, encoding="utf-8")
        data.write_bytes(b"".join(struct.pack("<I", len(item)) + item for item in corpus))
        for name, flags in builds.items():
            binary = root / (name + (".exe" if windows else ""))
            command = [clang, "-w", "-O2", "-g", f"-I{runtime}", str(harness), *flags, "-o", str(binary)]
            command += ["-lws2_32"] if windows else ["-lm", "-lpthread"]
            built = subprocess.run(command, capture_output=True, text=True, timeout=300)
            assert built.returncode == 0, built.stderr[-4000:]
            ran = subprocess.run([str(binary), str(data)], capture_output=True, timeout=300)
            assert ran.returncode == 0, (name, ran.returncode, ran.stderr[-4000:])
            output, at, accepted = ran.stdout, 0, 0
            for index, source in enumerate(corpus):
                size = struct.unpack_from("<I", output, at)[0]
                at += 4
                text = None
                if size != 0xFFFFFFFF:
                    text, at, accepted = output[at:at + size], at + size, accepted + 1
                where = f"{name}: document {index} (--seed {args.seed}): {source[:300]!r}"
                try:
                    want = expected(source)
                except Refused:
                    assert text is None, f"{where}\naccepted, but it is not valid"
                    continue
                assert text is not None, f"{where}\nrefused, but it is valid"
                assert expected(text) == want, f"{where}\nserialized as {text[:300]!r}"
            assert at == len(output), "trailing output"
            print(f"PASS {name}: {len(corpus)} documents, {accepted} valid", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
