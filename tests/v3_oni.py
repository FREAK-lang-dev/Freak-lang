#!/usr/bin/env python3
"""Prove the oni std hook (green tasks for the hyakki runtime) on both backends.

Each program drives oni::* from a tiny parade loop written in FREAK, the way
the hyakki Hangar package does, and prints lines the test compares exactly.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path


PARADE = r'''
task parade() -> void {
    repeat until oni::live() == 0 {
        pilot h = oni::next_ready()
        if h != 0 {
            oni::resume(h)
        } else if oni::waiting() > 0 {
            oni::poll(0 - 1)
        } else {
            say "stalled"
            break
        }
    }
}
'''

SCHEDULER = PARADE + r'''
pilot log = ""

task sleeper(ms: int) -> void {
    time::sleep(ms)
    log = log + "s" + word_from_int(ms) + " "
}

task square(x: int) -> int {
    time::sleep(0)
    give back x * x
}

task bower(id: int) -> void {
    pilot i = 0
    repeat 3 times {
        log = log + word_from_int(id) + word_from_int(i) + " "
        time::sleep(0)
        i += 1
    }
}

task depth(n: int) -> int {
    if n == 0 { give back 0 }
    give back 1 + depth(n - 1)
}

task deep(n: int) -> int {
    give back depth(n)
}

task whoami(x: int) -> int {
    pilot me = oni::current()
    if me != 0 { give back x }
    give back 0 - 1
}

pilot counted = 0
task tally(x: int) -> void {
    counted += x
}

task main() -> void {
    -- 100 ms apart, so a late first run of one sleeper cannot swap two deadlines
    oni::summon("sleeper", 300)
    oni::summon("sleeper", 100)
    oni::summon("sleeper", 200)
    parade()
    say log
    log = ""
    oni::summon("bower", 1)
    oni::summon("bower", 2)
    parade()
    say log
    pilot s = oni::summon("square", 12)
    say oni::state(s)
    parade()
    say oni::returned(s)
    say oni::state(s)
    oni::release(s)
    say oni::state(s)
    oni::stack_kib(2048)
    pilot d = oni::summon("deep", 3000)
    parade()
    say oni::returned(d)
    pilot w = oni::summon("whoami", 7)
    parade()
    say oni::returned(w)
    say oni::current()
    oni::stack_kib(64)
    pilot i = 0
    repeat 2000 times {
        pilot h = oni::summon("tally", 1)
        oni::resume(h)
        oni::release(h)
        i += 1
    }
    say counted
    say oni::live()
}
'''

SCHEDULER_EXPECTED = """s100 s200 s300\x20
10 20 11 21 12 22\x20
1
144
4
0
3000
7
0
2000
0
"""

WAITS = PARADE + r'''
pilot sleeper_handle = 0
pilot waiter_handle = 0
pilot log = ""

task waiter(x: int) -> void {
    oni::suspend()
    log = log + "woken "
}

task waker(x: int) -> void {
    time::sleep(5)
    oni::wake(waiter_handle)
}

task patient(ms: int) -> void {
    pilot woke = oni::suspend_for(ms)
    if woke { log = log + "ok " } else { log = log + "late " }
    if oni::timed_out() { log = log + "timed_out " }
}

task long_sleeper(x: int) -> void {
    pilot started = time::monotonic_ns()
    time::sleep(5000)
    pilot ms = (time::monotonic_ns() - started) / 1000000
    if oni::cancelled() { log = log + "cancelled " }
    if ms < 1000 { log = log + "early " }
}

task canceller(x: int) -> void {
    time::sleep(5)
    oni::cancel(sleeper_handle)
}

task curfewed(x: int) -> void {
    oni::curfew(10)
    pilot started = time::monotonic_ns()
    time::sleep(5000)
    pilot ms = (time::monotonic_ns() - started) / 1000000
    if oni::timed_out() and ms < 1000 { log = log + "curfew " }
    oni::curfew(0)
    time::sleep(1)
    if not oni::timed_out() { log = log + "lifted " }
}

task main() -> void {
    waiter_handle = oni::summon("waiter", 0)
    oni::summon("waker", 0)
    parade()
    oni::summon("patient", 10)
    parade()
    sleeper_handle = oni::summon("long_sleeper", 0)
    oni::summon("canceller", 0)
    parade()
    oni::summon("curfewed", 0)
    parade()
    pilot lost = oni::summon("waiter", 0)
    parade()
    say log
    say oni::live()
    say oni::waiting()
    say oni::state(lost)
    say oni::poll(0)
}
'''

WAITS_EXPECTED = """stalled
woken late timed_out cancelled early curfew lifted\x20
1
0
3
0
"""

SOCKET_TASKS = PARADE + r'''
pilot port = 0
pilot clients = 200
pilot replies = 0
pilot ticks = 0
pilot big_ok = 0
pilot timed_out_ok = 0
pilot closed_ok = 0
pilot victim = 0

task handler(conn: int) -> void {
    pilot buf = ByteBuffer::new()
    repeat until false {
        pilot n = tcp::socket_receive(conn, buf, 65536)
        if n == 0 { break }
        tcp::socket_send_all(conn, buf, 0, n)
        buf.clear()
    }
    buf.release()
    tcp::socket_close(conn)
}

task gate(listener: int) -> void {
    pilot accepted = 0
    repeat until accepted >= clients + 1 {
        pilot conn = tcp::socket_accept(listener)
        oni::summon("handler", conn)
        accepted += 1
    }
    tcp::socket_close(listener)
}

task client(i: int) -> void {
    pilot sock = tcp::socket_connect("127.0.0.1", port)
    pilot out = ByteBuffer::new()
    out.write_word("ping-" + word_from_int(i))
    time::sleep(i % 7)
    tcp::socket_send_all(sock, out, 0, out.length())
    pilot inbox = ByteBuffer::new()
    -- one receive may return only part of the echo: read until it is all here
    repeat until inbox.length() >= out.length() {
        pilot n = tcp::socket_receive(sock, inbox, 4096)
        if n == 0 { break }
    }
    if inbox.to_word() == out.to_word() { replies += 1 }
    out.release()
    inbox.release()
    tcp::socket_close(sock)
}

-- 4 MiB through one echo connection while the ticker keeps running.
task big(x: int) -> void {
    pilot sock = tcp::socket_connect("127.0.0.1", port)
    -- 16 KiB at a time, each echo read back before the next send, so the
    -- bytes in flight never outgrow the smallest socket buffers
    pilot out = ByteBuffer::new()
    repeat 256 times {
        out.write_word("0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")
    }
    pilot out_text = out.to_word()
    pilot sent = 0
    pilot same = 1
    pilot inbox = ByteBuffer::with_capacity(4194304)
    repeat 256 times {
        sent += tcp::socket_send_all(sock, out, 0, out.length())
        repeat until inbox.length() >= sent {
            pilot n = tcp::socket_receive(sock, inbox, 65536)
            if n == 0 { break }
        }
        -- the echo of this round must be the very bytes sent, not just as many
        if inbox.length() == sent {
            pilot piece = inbox.slice(sent - out.length(), out.length())
            if piece.to_word() != out_text { same = 0 }
            piece.release()
        } else {
            same = 0
        }
    }
    if sent == 4194304 and inbox.length() == sent and same == 1 { big_ok = 1 }
    out.release()
    inbox.release()
    tcp::socket_close(sock)
}

task ticker(x: int) -> void {
    repeat until big_ok == 1 or ticks > 100000 {
        ticks += 1
        time::sleep(0)
    }
}

task silent_server(x: int) -> void {
    pilot listener = tcp::socket_listen("127.0.0.1", 0, 4)
    pilot quiet_port = tcp::socket_local_port(listener)
    victim = tcp::socket_connect("127.0.0.1", quiet_port)
    pilot peer = tcp::socket_accept(listener)
    tcp::socket_set_timeout(victim, 30, 30)
    pilot inbox = ByteBuffer::new()
    pilot n = tcp::socket_receive(victim, inbox, 16)
    if n == 0 and tcp::socket_status(victim) == 10 { timed_out_ok = 1 }
    inbox.release()
    tcp::socket_close(victim)
    tcp::socket_close(peer)
    tcp::socket_close(listener)
}

pilot doomed = 0
pilot doomed_handle = 0
pilot parked_at_close = 0
task doomed_reader(x: int) -> void {
    pilot inbox = ByteBuffer::new()
    pilot n = tcp::socket_receive(doomed, inbox, 16)
    -- a close wake is not a timeout
    if n == 0 and not oni::timed_out() { closed_ok = 1 }
    inbox.release()
}

task closer(x: int) -> void {
    time::sleep(5)
    -- the reader must still be parked here, or the close woke nothing
    if oni::state(doomed_handle) == 3 and closed_ok == 0 { parked_at_close = 1 }
    tcp::socket_close(doomed)
}

-- Two oni accept on one listener; cancelling one must not poison it.
pilot share_listener = 0
pilot share_ok = 0
task share_acceptor(x: int) -> void {
    pilot conn = tcp::socket_accept(share_listener)
    if x == 2 and tcp::socket_status(conn) == 0 { share_ok = 1 }
    tcp::socket_close(conn)
}

-- A reader whose data is always there must still let others run.
pilot hog_sock = 0
pilot hog_done = 0
pilot witnessed = 0
task hog(x: int) -> void {
    pilot inbox = ByteBuffer::new()
    repeat until false {
        pilot n = tcp::socket_receive(hog_sock, inbox, 16)
        if n == 0 { break }
        inbox.clear()
    }
    inbox.release()
    hog_done = 1
}

task witness(x: int) -> void {
    repeat until hog_done == 1 {
        witnessed += 1
        time::sleep(0)
    }
}

-- A refused connect must fail inside an oni while another oni keeps
-- running (on Windows this is the sliced SO_ERROR wait).
pilot dead_port = 0
pilot refused_ok = 0
pilot refused_done = 0
pilot bystander_ticks = 0
task refused(x: int) -> void {
    pilot sock = tcp::socket_connect("127.0.0.1", dead_port)
    if tcp::socket_status(sock) == 4 { refused_ok = 1 }
    tcp::socket_close(sock)
    refused_done = 1
}

task bystander(x: int) -> void {
    repeat until refused_done == 1 {
        bystander_ticks += 1
        time::sleep(1)
    }
}

'''

# One program per section, so a hang names its section.
SOCKETS = []
SOCKETS.append(("sockets_echo", SOCKET_TASKS + r'''task main() -> void {
    pilot listener = tcp::socket_listen("127.0.0.1", 0, 256)
    port = tcp::socket_local_port(listener)
    oni::summon("gate", listener)
    pilot i = 0
    repeat clients times {
        oni::summon("client", i)
        i += 1
    }
    oni::summon("big", 0)
    oni::summon("ticker", 0)
    oni::summon("silent_server", 0)
    parade()
    say replies
    say big_ok
    if ticks > 10 { say "ticked" } else { say "starved" }
    say timed_out_ok
}
''', '200\n1\nticked\n1\n'))
SOCKETS.append(("sockets_close", SOCKET_TASKS + r'''task main() -> void {
    pilot l2 = tcp::socket_listen("127.0.0.1", 0, 4)
    doomed = tcp::socket_connect("127.0.0.1", tcp::socket_local_port(l2))
    pilot peer = tcp::socket_accept(l2)
    doomed_handle = oni::summon("doomed_reader", 0)
    oni::summon("closer", 0)
    parade()
    say closed_ok
    say parked_at_close
    tcp::socket_close(peer)
    tcp::socket_close(l2)

    share_listener = tcp::socket_listen("127.0.0.1", 0, 4)
    pilot first = oni::summon("share_acceptor", 1)
    oni::summon("share_acceptor", 2)
    oni::resume(oni::next_ready())
    oni::resume(oni::next_ready())
    oni::cancel(first)
    oni::resume(oni::next_ready())
    pilot guest = tcp::socket_connect("127.0.0.1", tcp::socket_local_port(share_listener))
    parade()
    say share_ok
    say tcp::socket_status(share_listener)
    tcp::socket_close(guest)
    tcp::socket_close(share_listener)
}
''', '1\n1\n1\n0\n'))
SOCKETS.append(("sockets_hog", SOCKET_TASKS + r'''task main() -> void {
    pilot l3 = tcp::socket_listen("127.0.0.1", 0, 4)
    pilot writer = tcp::socket_connect("127.0.0.1", tcp::socket_local_port(l3))
    hog_sock = tcp::socket_accept(l3)
    pilot blob = ByteBuffer::new()
    repeat 1024 times { blob.write_word("0123456789abcdef0123456789abcdef") }
    tcp::socket_send_all(writer, blob, 0, blob.length())
    tcp::socket_close(writer)
    blob.release()
    oni::summon("hog", 0)
    oni::summon("witness", 0)
    parade()
    if witnessed >= 8 { say "shared" } else { say "hogged" }
    tcp::socket_close(hog_sock)
    tcp::socket_close(l3)
}
''', 'shared\n'))
SOCKETS.append(("sockets_refused", SOCKET_TASKS + r'''task main() -> void {
    pilot l4 = tcp::socket_listen("127.0.0.1", 0, 4)
    dead_port = tcp::socket_local_port(l4)
    tcp::socket_close(l4)
    oni::summon("refused", 0)
    oni::summon("bystander", 0)
    parade()
    -- a refusal may come back at once (no park) or after a wait: both are right
    if refused_ok == 1 { say "refused" } else { say "connect stuck" }
}
''', 'refused\n'))

# std::http_server inside an oni: next_request parks the acceptor, several
# requests are out at once (each answered from its own oni), and an acceptor
# that is exorcised or misses its curfew gets a failed request instead of
# spinning.
SOCKETS.append(("http_server_parks", PARADE + r'''
pilot server = 0
pilot port = 0
pilot ticks = 0
pilot answered = 0
pilot clients_ok = 0
pilot gate_status = 0 - 1

task ticker(n: int) -> void {
    repeat n times {
        time::sleep(5)
        ticks += 1
    }
}

task handle(request: int) -> void {
    time::sleep(100)
    http_server::response_status(request, 200)
    http_server::send_text(request, "hi " + http_server::request_path(request))
    http_server::request_release(request)
    answered += 1
}

task gate(n: int) -> void {
    repeat n times {
        pilot r = http_server::next_request(server)
        if http_server::request_status(r) != 0 {
            http_server::request_release(r)
            break
        }
        oni::summon("handle", r)
    }
}

task fetch(path: word) -> word {
    pilot s = tcp::socket_connect("127.0.0.1", port)
    pilot out = ByteBuffer::new()
    out.write_word("GET " + path + " HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
    tcp::socket_send_all(s, out, 0, out.length())
    pilot inb = ByteBuffer::new()
    repeat until tcp::socket_receive(s, inb, 4096) == 0 { }
    pilot text = inb.to_word()
    out.release()
    inb.release()
    tcp::socket_close(s)
    give back text
}

task client(i: int) -> void {
    pilot text = fetch("/c" + word_from_int(i))
    if text.ends_with("hi /c" + word_from_int(i)) { clients_ok += 1 }
}

pilot tcp_listener = 0
pilot tcp_port = 0
pilot tcp_accepted = 0

task tcp_acceptor(n: int) -> void {
    pilot c = tcp::socket_accept(tcp_listener)
    if tcp::socket_status(c) == 0 { tcp_accepted += 1 }
    tcp::socket_close(c)
}

task tcp_client(n: int) -> void {
    time::sleep(20)
    pilot s = tcp::socket_connect("127.0.0.1", tcp_port)
    tcp::socket_close(s)
}

task waiter(mode: int) -> void {
    if mode == 1 { oni::curfew(30) }
    pilot r = http_server::next_request(server)
    gate_status = http_server::request_status(r)
    http_server::request_release(r)
}

task main() -> void {
    server = http_server::open(0)
    port = http_server::local_port(server)
    pilot t0 = time::now_ms()
    oni::summon("ticker", 10)
    oni::summon("gate", 5)
    pilot i = 0
    repeat 5 times {
        oni::summon("client", i)
        i += 1
    }
    parade()
    pilot took = time::now_ms() - t0
    say "answered " + word_from_int(answered) + ", clients ok " + word_from_int(clients_ok)
    if ticks == 10 { say "ticker kept ticking" } else { say "ticker starved" }
    if took < 400 { say "handlers overlapped" } else { say "handlers ran one by one" }

    -- an exorcised acceptor gets a failed request at once (503)
    pilot w = oni::summon("waiter", 0)
    oni::resume(oni::next_ready())
    oni::cancel(w)
    parade()
    say "exorcised next_request status " + word_from_int(gate_status)

    -- an acceptor past its curfew gets a failed request (408)
    oni::summon("waiter", 1)
    parade()
    say "curfew next_request status " + word_from_int(gate_status)

    -- two acceptors parked on one server both get a request
    answered = 0
    clients_ok = 0
    oni::summon("gate", 1)
    oni::summon("gate", 1)
    oni::resume(oni::next_ready())
    oni::resume(oni::next_ready())
    oni::summon("client", 7)
    oni::summon("client", 8)
    parade()
    say "two acceptors: answered " + word_from_int(answered) + ", clients ok " + word_from_int(clients_ok)

    -- closing the server wakes a parked acceptor with a failed request (503)
    oni::summon("waiter", 0)
    oni::resume(oni::next_ready())
    http_server::close(server)
    parade()
    say "closed next_request status " + word_from_int(gate_status)

    -- the closed server's poller descriptor can come back as a plain TCP
    -- listener: an oni accepting on it must still be woken by a client
    pilot spare = tcp::socket_listen("127.0.0.1", 0, 4)   -- takes the old listener's descriptor
    tcp_listener = tcp::socket_listen("127.0.0.1", 0, 4)
    tcp_port = tcp::socket_local_port(tcp_listener)
    oni::summon("tcp_acceptor", 0)
    oni::summon("tcp_client", 0)
    parade()
    say "tcp accept after close: " + word_from_int(tcp_accepted)
    tcp::socket_close(spare)
    tcp::socket_close(tcp_listener)
}
''', """answered 5, clients ok 5
ticker kept ticking
handlers overlapped
exorcised next_request status 503
curfew next_request status 408
two acceptors: answered 2, clients ok 2
closed next_request status 503
tcp accept after close: 1
"""))

DIAGNOSTICS = [
    ("not_literal", 'task w(x: int) -> void { }\ntask main() -> void {\n    pilot name = "w"\n    oni::summon(name, 0)\n}\n',
     "needs the task name as a plain string literal"),
    ("unknown", 'task main() -> void {\n    oni::summon("nobody", 0)\n}\n',
     "there is no task named 'nobody'"),
    ("signature", 'task w(x: word) -> void { }\ntask main() -> void {\n    oni::summon("w", 0)\n}\n',
     "must take exactly one int and give back void or int"),
    ("returns", 'task w(x: int) -> word { give back "" }\ntask main() -> void {\n    oni::summon("w", 0)\n}\n',
     "must take exactly one int and give back void or int"),
    ("arg_type", 'task w(x: int) -> void { }\ntask main() -> void {\n    oni::summon("w", "zero")\n}\n',
     "oni::summon argument 2 expects int"),
    ("arity", 'task w(x: int) -> void { }\ntask main() -> void {\n    oni::summon("w")\n}\n',
     "oni::summon expects 2 argument(s)"),
    ("unresolved_arg", 'task w(x: int) -> void { }\ntask main() -> void {\n    oni::summon("w", List::new())\n}\n',
     "oni::summon argument 2 has an unresolved type"),
    ("global_order", 'task w(x: int) -> int { give back later }\npilot h = oni::summon("w", 0)\npilot r = oni::resume(h)\npilot later = 42\ntask main() -> void {\n    say r\n}\n',
     "depends on global 'later' before it is initialized"),
]

RUNTIME_FAILURE = PARADE + r'''
task nested(x: int) -> void {
    oni::resume(x)
}
task main() -> void {
    pilot h = oni::summon("nested", 0)
    oni::resume(h)
}
'''

# An oni that runs off its stack names the problem before the crash.
OVERFLOW = PARADE + r'''
task depth(n: int) -> int {
    if n == 0 { give back 0 }
    give back 1 + depth(n - 1)
}
task deep(n: int) -> int { give back depth(n) }
task main() -> void {
    oni::stack_kib(64)
    oni::summon("deep", 1000000)
    parade()
    say "unreachable"
}
'''

REVIEW = PARADE + r'''
-- Regressions from review: each prints one line.

-- an int task whose children grow the oni table still stores its result
task leaf(x: int) -> void {
    time::sleep(0)
}
task grower(x: int) -> int {
    pilot i = 0
    repeat 2000 times {
        oni::summon("leaf", i)
        i += 1
    }
    time::sleep(0)
    give back 12345
}

-- a stale deadline from a released oni never wakes the next tenant
task early(x: int) -> void {
    oni::suspend_for(50)
}
task patient(x: int) -> void {
    oni::suspend_for(5000)
}
task blank(x: int) -> void {
    time::sleep(0)
}
task noop(x: int) -> void {
    pilot y = x
}
task huge(x: int) -> void {
    if oni::suspend_for(9223372036854775807) { say "huge wait woken" } else { say "huge wait expired" }
}
pilot bad_send_status = 0
task bad_sender(x: int) -> void {
    pilot blob = ByteBuffer::new()
    blob.write_word("abc")
    pilot n = tcp::socket_send(x, blob, 0, 0 - 1)
    bad_send_status = tcp::socket_status(x)
    blob.release()
}

pilot gate_port = 0
pilot gate_listener = 0
pilot accepted = 0
task acceptor(x: int) -> void {
    pilot c = tcp::socket_accept(gate_listener)
    if tcp::socket_status(c) == 0 { accepted += 1 }
    tcp::socket_close(c)
}

pilot feed = 0
pilot fed = ""
task reader(x: int) -> void {
    pilot inbox = ByteBuffer::new()
    pilot n = tcp::socket_receive(feed, inbox, 16)
    if n > 0 { fed = "read " + word_from_int(n) } else { fed = "empty" }
    inbox.release()
}

pilot slow_status = 0
pilot slow_sock = 0
task slow_reader(x: int) -> void {
    pilot inbox = ByteBuffer::new()
    pilot n = tcp::socket_receive(slow_sock, inbox, 16)
    slow_status = tcp::socket_status(slow_sock)
    inbox.release()
}

pilot stuck = 0
pilot stuck_sent = 0
pilot stuck_status = 0
task stuffer(x: int) -> void {
    -- 64 KiB at a time: Windows takes one oversized send whole, so a
    -- single 8 MiB send never fills the buffer there
    pilot blob = ByteBuffer::new()
    repeat 2048 times { blob.write_word("0123456789abcdef0123456789abcdef") }
    repeat 128 times {
        if tcp::socket_status(stuck) == 0 {
            stuck_sent += tcp::socket_send_all(stuck, blob, 0, blob.length())
        }
    }
    stuck_status = tcp::socket_status(stuck)
    blob.release()
}

task main() -> void {
    pilot g = oni::summon("grower", 0)
    parade()
    say oni::returned(g)

    pilot a = oni::summon("early", 0)
    oni::resume(oni::next_ready())
    oni::wake(a)
    oni::resume(oni::next_ready())
    oni::release(a)
    pilot b = oni::summon("patient", 0)
    oni::resume(oni::next_ready())
    pilot t0 = time::now_ms()
    oni::poll(150)
    if oni::state(b) == 3 { say "stale timer ignored" } else { say "woken by a stale timer" }
    oni::cancel(b)
    parade()
    oni::release(b)

    pilot first = oni::summon("blank", 0)
    parade()
    oni::release(first)
    pilot aliased = 0
    repeat 70000 times {
        pilot h = oni::summon("blank", 0)
        if h == first { aliased += 1 }
        parade()
        oni::release(h)
    }
    say aliased

    pilot s = oni::summon("patient", 0)
    oni::resume(s)
    oni::wake(s)
    oni::resume(s)
    pilot sl = oni::summon("noop", 0)
    oni::resume(sl)
    oni::release(sl)
    pilot q = oni::summon("early", 0)
    oni::resume(q)
    pilot t1 = time::now_ms()
    oni::poll(0 - 1)
    if time::now_ms() - t1 >= 30 { say "poll waited" } else { say "poll spun" }
    parade()

    gate_listener = tcp::socket_listen("127.0.0.1", 0, 8)
    gate_port = tcp::socket_local_port(gate_listener)
    oni::summon("acceptor", 0)
    oni::summon("acceptor", 0)
    oni::resume(oni::next_ready())
    oni::resume(oni::next_ready())
    pilot c1 = tcp::socket_connect("127.0.0.1", gate_port)
    pilot c2 = tcp::socket_connect("127.0.0.1", gate_port)
    parade()
    say accepted
    tcp::socket_close(c1)
    tcp::socket_close(c2)

    pilot writer = tcp::socket_connect("127.0.0.1", gate_port)
    feed = tcp::socket_accept(gate_listener)
    pilot r = oni::summon("reader", 0)
    oni::resume(oni::next_ready())
    oni::wake(r)
    pilot t2 = time::now_ms()
    oni::resume(oni::next_ready())
    if time::now_ms() - t2 < 50 and oni::state(r) == 3 { say "woken reader parked again" } else { say "woken reader blocked" }
    pilot out = ByteBuffer::new()
    out.write_word("hey")
    tcp::socket_send_all(writer, out, 0, out.length())
    parade()
    say fed
    out.release()
    tcp::socket_close(writer)
    tcp::socket_close(feed)

    tcp::socket_set_timeout(gate_listener, 40, 40)
    pilot w2 = tcp::socket_connect("127.0.0.1", gate_port)
    slow_sock = tcp::socket_accept(gate_listener)
    oni::summon("slow_reader", 0)
    pilot t3 = time::now_ms()
    parade()
    if slow_status == 10 and time::now_ms() - t3 < 2000 { say "inherited timeout" } else { say "no inherited timeout" }
    tcp::socket_close(slow_sock)

    stuck = tcp::socket_connect("127.0.0.1", gate_port)
    pilot sink = tcp::socket_accept(gate_listener)
    tcp::socket_set_timeout(stuck, 40, 40)
    pilot st = oni::summon("stuffer", 0)
    pilot t4 = time::now_ms()
    oni::resume(oni::next_ready())
    repeat 8 times {
        oni::poll(10)
        oni::wake(st)
        if oni::state(st) != 4 { oni::resume(oni::next_ready()) }
    }
    parade()
    -- it must end by the send timeout (status 10), not by some other failure
    if time::now_ms() - t4 < 120 and stuck_sent < 8388608 and stuck_status == 10 { say "send deadline kept" } else { say "send deadline stretched" }
    tcp::socket_close(stuck)
    tcp::socket_close(sink)
    tcp::socket_close(w2)

    pilot bs = tcp::socket_connect("127.0.0.1", gate_port)
    pilot bs_peer = tcp::socket_accept(gate_listener)
    oni::summon("bad_sender", bs)
    parade()
    say bad_send_status
    tcp::socket_close(bs)
    tcp::socket_close(bs_peer)
    tcp::socket_close(gate_listener)

    pilot ra = oni::summon("blank", 0)
    pilot rb = oni::summon("blank", 0)
    oni::resume(ra)
    say oni::ready_count()
    if oni::next_ready() == rb { say "fifo kept after direct resume" } else { say "direct resume jumped the queue" }
    oni::resume(rb)
    parade()
    oni::release(ra)
    oni::release(rb)

    pilot waiting_one = oni::summon("blank", 0)
    repeat 100000 times {
        pilot d = oni::summon("noop", 0)
        oni::resume(d)
        oni::release(d)
    }
    if oni::ready_count() == 1 and oni::next_ready() == waiting_one { say "ring kept order through sweeps" } else { say "ring lost its order" }
    oni::resume(waiting_one)
    parade()
    oni::release(waiting_one)

    pilot keeper = oni::summon("early", 0)
    oni::resume(oni::next_ready())
    repeat 300 times {
        pilot w = oni::summon("patient", 0)
        oni::resume(w)
        oni::wake(w)
        oni::resume(w)
        oni::release(w)
    }
    pilot t5 = time::now_ms()
    parade()
    if oni::state(keeper) == 4 and time::now_ms() - t5 < 1000 { say "timers kept after sweep" } else { say "timers lost in sweep" }
    oni::release(keeper)

    pilot hg = oni::summon("huge", 0)
    oni::resume(oni::next_ready())
    oni::poll(10)
    oni::wake(hg)
    parade()
    oni::release(hg)
}
'''

REVIEW_EXPECTED = """12345
stale timer ignored
0
poll waited
2
woken reader parked again
read 3
inherited timeout
send deadline kept
1
2
fifo kept after direct resume
ring kept order through sweeps
timers kept after sweep
huge wait woken
"""


def plain(text: str) -> str:
    import re
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def text_of(data) -> str:
    if data is None:
        return ""
    return data.decode("utf-8", "replace") if isinstance(data, bytes) else data


def run_or_hang(command: list[str], timeout: int):
    """Run a command; on a timeout give back a result whose returncode is None."""
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as hung:
        return subprocess.CompletedProcess(
            command, None, text_of(hung.stdout),
            f"still running after {timeout} s\n{text_of(hung.stderr)}")


def build(freak: Path, source: Path, output: Path, flags: list[str]) -> subprocess.CompletedProcess:
    return run_or_hang([str(freak), "build", str(source), "-o", str(output), *flags], 600)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("freak", type=Path)
    parser.add_argument("--quick", action="store_true", help="LLVM O2 and C O2 only")
    args = parser.parse_args()
    freak = args.freak.resolve()
    exe = ".exe" if os.name == "nt" else ""
    profiles = [["--llvm"], ["--c"]] if args.quick else [
        ["--llvm"], ["--c"], ["--llvm", "--opt=0"], ["--c", "--opt=0"],
        ["--llvm", "--opt=3"], ["--c", "--strict-borrow"], ["--llvm", "--strict-borrow"]]
    failures = 0
    with tempfile.TemporaryDirectory(prefix="freak-oni-") as temp:
        root = Path(temp)
        for name, program, expected in (
                ("scheduler", SCHEDULER, SCHEDULER_EXPECTED),
                ("waits", WAITS, WAITS_EXPECTED),
                *SOCKETS,
                ("review", REVIEW, REVIEW_EXPECTED)):
            source = root / f"{name}.fk"
            source.write_text(program, encoding="utf-8")
            for flags in profiles:
                label = f"{name} {' '.join(flags)}"
                binary = root / f"{name}{exe}"
                built = build(freak, source, binary, flags)
                if built.returncode != 0:
                    print(f"FAIL {label}: build failed\n{plain(built.stdout)}{plain(built.stderr)}")
                    failures += 1
                    continue
                ran = run_or_hang([str(binary)], 120)
                if ran.returncode is None:
                    print(f"FAIL {label}: {ran.stderr}--- output so far\n{ran.stdout}")
                    failures += 1
                    continue
                got = ran.stdout.replace("\r\n", "\n")
                if ran.returncode != 0 or got != expected:
                    print(f"FAIL {label}: exit {ran.returncode}\n--- expected\n{expected}--- got\n{got}{ran.stderr}")
                    failures += 1
                else:
                    print(f"ok   {label}")
        for name, program, needle in DIAGNOSTICS:
            source = root / f"diag_{name}.fk"
            source.write_text(program, encoding="utf-8")
            checked = run_or_hang([str(freak), "check", str(source)], 120)
            text = plain(checked.stdout + checked.stderr)
            if checked.returncode == 0 or needle not in text:
                print(f"FAIL diagnostic {name}: exit {checked.returncode}, wanted {needle!r}\n{text}")
                failures += 1
            else:
                print(f"ok   diagnostic {name}")
        source = root / "nested.fk"
        source.write_text(RUNTIME_FAILURE, encoding="utf-8")
        for flags in (["--llvm"], ["--c"]):
            binary = root / f"nested{exe}"
            built = build(freak, source, binary, flags)
            ran = run_or_hang([str(binary)], 60) if built.returncode == 0 else None
            if ran is None or ran.returncode != 1 or "resume is only allowed from the main stack" not in ran.stderr:
                print(f"FAIL nested resume {' '.join(flags)}: {ran and ran.returncode} {ran and ran.stderr}")
                failures += 1
            else:
                print(f"ok   nested resume {' '.join(flags)}")
        if os.name != "nt":  # Fibers on Windows: the OS reports the overflow
            source = root / "overflow.fk"
            source.write_text(OVERFLOW, encoding="utf-8")
            for flags in (["--llvm"], ["--c"]):
                binary = root / f"overflow{exe}"
                built = build(freak, source, binary, flags)
                ran = run_or_hang([str(binary)], 60) if built.returncode == 0 else None
                if (ran is None or ran.returncode in (0, None) or "unreachable" in ran.stdout
                        or "stack overflow in an oni (its stack is 64 KiB)" not in ran.stderr):
                    print(f"FAIL oni stack overflow {' '.join(flags)}: {ran and ran.returncode} {ran and ran.stderr}")
                    failures += 1
                else:
                    print(f"ok   oni stack overflow {' '.join(flags)}")
    if failures:
        print(f"{failures} oni check(s) failed")
        return 1
    print("oni std hook: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
