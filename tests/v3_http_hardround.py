#!/usr/bin/env python3
"""Regression gate for the HTTP server fixes the full-stack showdown found.

The FREAK program below runs std::http_server inside oni green tasks, the way
akuma's hyakki mode does: one acceptor oni, one oni per request. The driver
then attacks the three fixed paths on both backends:

* uploads: body sizes around the allocator and buffer thresholds, arbitrary
  TCP segmentation of headers and bodies, over-limit bodies, clients that hang
  up mid-body, and 32 concurrent 1 MiB uploads, all checked by length and
  checksum, not just status;
* pipelining: requests already buffered behind another must be answered
  without waiting for another socket event, in order, including a partial
  trailing request;
* pipelined resets: clients that reset mid-stream, with responses still held
  for them and later requests queued, must not stop the server (a dead
  connection's queued request used to come back as a 503, the server-stopped
  status, so the acceptor quit);
* disconnects: http_request_gone must report a client that hung up, and must
  not report one that is still there.
"""
from __future__ import annotations

import argparse
import os
import random
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

PROGRAM = r'''
use std::http_server
use std::http_server::{http_request_gone}

pilot mut server = 0
pilot mut served = 0
pilot mut gone_seen = 0
pilot mut present_seen = 0
pilot mut quit = false

task parade() -> void {
    repeat until oni::live() == 0 {
        pilot h = oni::next_ready()
        if h != 0 {
            oni::resume(h)
            if oni::state(h) == 4 { oni::release(h) }
        } else if oni::waiting() > 0 {
            oni::poll(0 - 1)
        } else {
            say "stalled"
            break
        }
    }
}

task checksum(body: ByteBuffer) -> int {
    pilot mut sum = 0
    pilot mut i = 0
    pilot n = body.length()
    repeat n times {
        sum = (sum + body.read_byte() * (i % 251 + 1)) % 1000000007
        i += 1
    }
    give back sum
}

task handle(req: int) -> void {
    pilot path = http_server::request_path(req)
    if path == "/len" {
        pilot body = http_server::request_body(req)
        pilot n = body.length()
        pilot sum = checksum(body)
        http_server::send_text(req, word_from_int(n) + " " + word_from_int(sum))
    } else if path == "/gone" {
        pilot mut waited = 0
        pilot mut left = false
        repeat while waited < 60 and not left {
            if http_request_gone(req) { left = true } else {
                time::sleep(10)
                waited += 1
            }
        }
        if left {
            gone_seen += 1
        } else {
            present_seen += 1
            http_server::send_text(req, "present")
        }
    } else if path == "/stats" {
        http_server::send_text(req, "gone " + word_from_int(gone_seen) + " present " + word_from_int(present_seen))
    } else if path == "/stop" {
        http_server::send_text(req, "bye")
        quit = true
        http_server::stop(server)
    } else {
        http_server::send_text(req, "p " + path)
    }
    served += 1
    http_server::request_release(req)
}

task gate(n: int) -> void {
    repeat while not quit {
        pilot req = http_server::next_request(server)
        pilot st = http_server::request_status(req)
        if st == 503 {
            http_server::request_release(req)
            quit = true
        } else if st != 0 {
            http_server::request_release(req)
        } else {
            oni::summon("handle", req)
        }
    }
}

task main() -> void {
    server = http_server::open(0)
    http_server::set_limits(server, 8192, 65536, 100, 2097152)
    http_server::set_keep_alive(server, 5000, 1000)
    say "PORT " + word_from_int(http_server::local_port(server))
    oni::summon("gate", 0)
    parade()
    http_server::close(server)
    say "served " + word_from_int(served) + " gone " + word_from_int(gone_seen) + " present " + word_from_int(present_seen)
}
'''

LIMIT = 2 * 1024 * 1024
SIZES = [0, 1, 4095, 4096, 65535, 65536, 131071, 131072, 131073, 262144, 1048576, LIMIT]


def checksum(data: bytes) -> int:
    return sum(b * (i % 251 + 1) for i, b in enumerate(data)) % 1000000007


def post(path: str, body: bytes, *, close: bool = True) -> bytes:
    head = f"POST {path} HTTP/1.1\r\nHost: t\r\nContent-Length: {len(body)}\r\n"
    if close:
        head += "Connection: close\r\n"
    return head.encode() + b"\r\n" + body


def get(path: str, *, close: bool = False) -> bytes:
    return f"GET {path} HTTP/1.1\r\nHost: t\r\n{'Connection: close' + chr(13) + chr(10) if close else ''}\r\n".encode()


class Reader:
    """Read keep-alive responses one at a time (Content-Length framed)."""

    def __init__(self, sock: socket.socket):
        self.sock, self.buf = sock, b""

    def response(self, timeout: float = 5.0) -> tuple[int, bytes]:
        self.sock.settimeout(timeout)
        while b"\r\n\r\n" not in self.buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise AssertionError(f"connection closed mid-response: {self.buf[:200]!r}")
            self.buf += chunk
        head, rest = self.buf.split(b"\r\n\r\n", 1)
        status = int(head.split(b" ", 2)[1])
        m = re.search(rb"(?im)^content-length:\s*(\d+)", head)
        n = int(m.group(1)) if m else 0
        while len(rest) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise AssertionError("connection closed mid-body")
            rest += chunk
        self.buf = rest[n:]
        return status, rest[:n]


class Server:
    def __init__(self, exe: Path):
        self.proc = subprocess.Popen([str(exe)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        line = self.proc.stdout.readline().decode()
        assert line.startswith("PORT "), (line, self.proc.poll())
        self.port = int(line.split()[1])

    def conn(self) -> socket.socket:
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return s

    def one(self, raw: bytes, *, split_at: list[int] | None = None) -> tuple[int, bytes]:
        with self.conn() as s:
            try:
                if not split_at:
                    s.sendall(raw)
                else:
                    last = 0
                    for cut in split_at + [len(raw)]:
                        s.sendall(raw[last:cut]); last = cut
                        time.sleep(0.0005)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the server may answer (413) and close before reading it all
            return Reader(s).response()

    def finish(self) -> str:
        status, body = self.one(get("/stop", close=True))
        assert (status, body) == (200, b"bye"), (status, body)
        out, err = self.proc.communicate(timeout=10)
        assert self.proc.returncode == 0, (self.proc.returncode, out, err)
        text = out.decode()
        assert "stalled" not in text, text
        return text.strip().splitlines()[-1]


def check_len(status: int, body: bytes, data: bytes, label: str):
    want = f"{len(data)} {checksum(data)}".encode()
    assert (status, body) == (200, want), (label, status, body[:80], want)


def uploads(s: Server, rng: random.Random):
    for n in SIZES:
        data = rng.randbytes(n)
        check_len(*s.one(post("/len", data)), data, f"size {n}")
    status, _ = s.one(post("/len", b"x" * (LIMIT + 1)))
    assert status == 413, status
    # Arbitrary segmentation: headers split at every byte, bodies at random cuts.
    small = rng.randbytes(300)
    raw = post("/len", small)
    for cut in range(1, len(raw)):
        check_len(*s.one(raw, split_at=[cut]), small, f"split at {cut}")
    for trial in range(12):
        data = rng.randbytes(131072 + trial * 977)
        raw = post("/len", data)
        cuts = sorted(rng.sample(range(1, len(raw)), rng.randint(2, 40)))
        check_len(*s.one(raw, split_at=cuts), data, f"random segmentation {trial}")
    # Clients that hang up mid-body must not wedge or leak the server.
    for _ in range(20):
        c = s.conn()
        c.sendall(f"POST /len HTTP/1.1\r\nHost: t\r\nContent-Length: {1 << 20}\r\n\r\n".encode() + b"y" * 100000)
        c.close()
    data = rng.randbytes(50000)
    check_len(*s.one(post("/len", data)), data, "after aborted uploads")
    # 32 concurrent 1 MiB uploads.
    errors: list[str] = []
    def worker(seed: int):
        try:
            d = random.Random(seed).randbytes(1 << 20)
            check_len(*s.one(post("/len", d)), d, f"concurrent {seed}")
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(32)]
    for t in threads: t.start()
    for t in threads: t.join()
    assert not errors, errors[:3]


def pipelining(s: Server, rng: random.Random):
    with s.conn() as c:
        r = Reader(c)
        c.sendall(b"".join(get(f"/p{i}") for i in range(16)))
        for i in range(16):
            assert r.response() == (200, f"p /p{i}".encode()), i
        bodies = [rng.randbytes(rng.randint(0, 9000)) for _ in range(64)]
        c.sendall(b"".join(post("/len", b, close=False) for b in bodies))
        for i, b in enumerate(bodies):
            check_len(*r.response(), b, f"pipelined post {i}")
        # Buffered requests used to wait for the next poll tick (about 10 ms
        # each, 104 req/s on one connection). 256 in one write must take well
        # under that: the stall would need 2.5 s.
        c.sendall(b"".join(get(f"/q{i}") for i in range(256)))
        t0 = time.monotonic()
        for i in range(256):
            assert r.response() == (200, f"p /q{i}".encode()), i
        took = time.monotonic() - t0
        assert took < 1.0, f"256 pipelined requests took {took:.3f}s (buffered requests are stalling)"
        # Three complete requests plus the start of a fourth, in one write.
        # The three must be answered promptly, without another socket event.
        fourth = get("/p3")
        c.sendall(get("/p0") + get("/p1") + get("/p2") + fourth[:9])
        t0 = time.monotonic()
        for i in range(3):
            assert r.response(timeout=2.0) == (200, f"p /p{i}".encode()), i
        took = time.monotonic() - t0
        assert took < 0.5, f"buffered pipelined requests waited {took:.3f}s"
        c.sendall(fourth[9:])
        assert r.response() == (200, b"p /p3")


def pipelined_resets(s: Server):
    # Each client pipelines 256 requests, reads the start of the first answer
    # (so the server is mid-stream: responses held for the rest of the batch,
    # the next request queued) and resets. The server must keep serving.
    batch = b"".join(get(f"/r{i}") for i in range(256))
    for trial in range(40):
        clients = []
        for _ in range(8):
            c = s.conn(); c.sendall(batch); clients.append(c)
        for c in clients:
            try:
                c.recv(1)
            except OSError:
                # Expected: the stress batch can make the read fail; this
                # step only waits for the server to start answering.
                pass
            c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            c.close()
        try:
            got = s.one(get("/alive", close=True))
        except OSError as e:
            raise AssertionError(f"server stopped serving after pipelined resets (trial {trial}): {e!r}, exit {s.proc.poll()}")
        assert got == (200, b"p /alive"), (trial, got)


def disconnects(s: Server):
    for _ in range(5):
        c = s.conn(); c.sendall(get("/gone")); time.sleep(0.02); c.close()
    for _ in range(3):
        assert s.one(get("/gone", close=True)) == (200, b"present")
    time.sleep(0.8)  # let the abandoned handlers notice
    status, body = s.one(get("/stats", close=True))
    assert (status, body) == (200, b"gone 5 present 3"), body


def plain(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("freak", type=Path)
    ap.add_argument("--quick", action="store_true", help="LLVM and C at the default optimization only")
    a = ap.parse_args()
    profiles = [["--llvm"], ["--c"]] if a.quick else [["--llvm"], ["--c"], ["--llvm", "--opt=0"], ["--c", "--opt=0"]]
    failures = 0
    with tempfile.TemporaryDirectory(prefix="freak-http-hard-") as tmp:
        root = Path(tmp); src = root / "hardround.fk"; src.write_text(PROGRAM, encoding="utf-8")
        for flags in profiles:
            label = " ".join(flags)
            exe = root / ("hard" + (".exe" if os.name == "nt" else ""))
            b = subprocess.run([str(a.freak.resolve()), "build", str(src), "-o", str(exe), *flags],
                               capture_output=True, text=True, timeout=900)
            if b.returncode != 0:
                print(f"FAIL {label}: build\n{plain(b.stdout)}{plain(b.stderr)}"); failures += 1; continue
            s = Server(exe)
            try:
                rng = random.Random(20261125)
                uploads(s, rng); pipelining(s, rng); pipelined_resets(s); disconnects(s)
                last = s.finish()
                assert re.fullmatch(r"served \d+ gone 5 present 3", last), last
                print(f"ok   {label}: {last}")
            except Exception as e:  # noqa: BLE001
                failures += 1
                print(f"FAIL {label}: {e!r}")
                if s.proc.poll() is None: s.proc.kill()
                out, err = s.proc.communicate(timeout=10)
                print(out.decode()[-2000:], err.decode()[-2000:])
    if failures:
        print(f"{failures} hard-round HTTP profile(s) failed"); return 1
    print("hard-round HTTP regressions: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
