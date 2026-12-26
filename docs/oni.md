# oni: green tasks (the std hook behind hyakki)

An **oni** is a FREAK task that runs on its own small stack. Many oni share
one OS thread. When an oni waits on a socket or a timer it *parks*, and
another one runs. This is the Go / Loom model (stackful green threads), not
Rust-style futures: your code stays ordinary straight-line FREAK, with no
`async` and no `await`.

`std` ships only the hook: making stacks, switching between them, and
waiting on sockets and deadlines. The scheduler loop, joins, channels,
select and semaphores live in the **hyakki** Hangar package
([wiki](https://hangar.freaklang.dev/units/hyakki/wiki/home)). Most programs
should `use hyakki`; drive `oni::*` yourself, as in the parade below, only
to build a scheduler of your own.

Available since 0.16.0 on the V3.5 compiler (LLVM and C backends). The V4
compiler has the same calls with the same behavior, on native targets.

## The smallest parade

```fk
task greet(n: int) -> void {
    time::sleep(10 * n)          -- parks this oni, not the thread
    say "oni {n} woke up"
}

task parade() -> void {
    repeat until oni::live() == 0 {
        pilot h = oni::next_ready()
        if h != 0 {
            oni::resume(h)
        } else if oni::waiting() > 0 {
            oni::poll(0 - 1)         -- sleep until a socket or deadline fires
        } else {
            break                    -- everyone is suspended forever
        }
    }
}

task main() -> void {
    oni::summon("greet", 3)
    oni::summon("greet", 1)
    oni::summon("greet", 2)
    parade()
}
```

This prints oni 1, 2 and 3 in order, after about 30 ms in total rather than 60.

## What yields

Inside an oni, these calls park instead of blocking the thread:

| Call | Parks until |
|---|---|
| `time::sleep(ms)` | the deadline passes (`ms <= 0` just yields) |
| `tcp::socket_connect` | the connection completes or fails (a hostname lookup still blocks the thread first; pass an IP address to avoid it) |
| `tcp::socket_accept` | a client is waiting |
| `tcp::socket_receive` | bytes, EOF or an error |
| `tcp::socket_send` / `socket_send_all` | the kernel takes more bytes |
| `http_server::next_request` | a request is ready (see below) |
| `oni::suspend()` / `oni::suspend_for(ms)` | `oni::wake(h)` (or the timeout) |

`tcp::socket_set_timeout` still applies. Inside an oni a receive or send
timeout becomes a park deadline and ends with the usual timeout status,
which the socket keeps (as a blocking call would). Cancelling an oni or
reaching its curfew ends only that oni's call: the call reports a timeout
but the socket keeps its status, so other oni sharing a listener or stream
carry on. Closing a socket wakes any oni parked on it; that wake is not a
timeout, so `oni::timed_out()` stays `false`.

Outside an oni (on the main stack) nothing changes: every call blocks as before.

### HTTP servers

Inside an oni, `http_server::next_request` parks the calling oni (the
acceptor) until a request is ready, and the one-active-request rule is
lifted: any number of requests may be out at once, each answered and
released from its own oni while the acceptor waits for the next:

```fk
task handle(request: int) -> void {
    time::sleep(100)                 -- parks only this request's oni
    http_server::response_status(request, 200)
    http_server::send_text(request, "hello")
    http_server::request_release(request)
}

task gate(server: int) -> void {
    repeat until false {
        pilot r = http_server::next_request(server)
        if http_server::request_status(r) != 0 {
            http_server::request_release(r)
            break
        }
        oni::summon("handle", r)     -- with hyakki: detach(oni::summon("handle", r))
    }
}
```

If the acceptor is cancelled while it waits, `next_request` gives back a
failed request with status 503; if its curfew passes, status 408. If the
server is closed while an acceptor waits, it gets a failed request with
status 503 too. Several oni may wait in `next_request` on one server at
once; each queued request wakes one of them. On the main stack
`next_request` blocks as before.

A worker process forked by `http_server` keeps only the oni that started
it. The other oni of the parent are retired in the child: they read as
finished (cancelled, giving back 0), so a parade there doesn't wait on them.

## API

| Builtin | Meaning |
|---|---|
| `oni::summon("task", arg) -> int` | New oni running `task(arg)`, queued ready. The name must be a string literal naming a top-level `task (int) -> void` or `(int) -> int`. Returns a handle. |
| `oni::next_ready() -> int` | Pop the ready queue, or 0 when it is empty. Every 64 picks it also takes a nonblocking `oni::poll(0)` itself, so a queue that never empties cannot starve parked sockets and deadlines. |
| `oni::resume(h) -> int` | Run `h` until it parks or finishes. Main stack only. Returns its state. |
| `oni::poll(timeout_ms) -> int` | Wait for sockets and deadlines and mark the woken oni ready. `-1` waits until something can wake, and returns at once if nothing can. Returns how many woke. Main stack only. |
| `oni::suspend()` | Park the current oni until `oni::wake`. |
| `oni::suspend_for(ms) -> bool` | The same, with a deadline. `true` = woken, `false` = timed out or cancelled. |
| `oni::wake(h)` | Make a parked oni ready. |
| `oni::cancel(h)` | Mark `h` cancelled and wake it. It decides how to stop. |
| `oni::cancelled() -> bool` | Has the current oni been cancelled? |
| `oni::timed_out() -> bool` | Did the current oni's last park end by deadline or curfew? |
| `oni::curfew(ms)` | Every park of the current oni ends by this deadline (`0` lifts it). |
| `oni::current() -> int` | The current oni's handle, or 0 on the main stack. |
| `oni::state(h) -> int` | 0 free, 1 ready, 2 running, 3 parked, 4 done. |
| `oni::returned(h) -> int` | What an `-> int` oni gave back. |
| `oni::release(h)` | Recycle a finished oni's slot. Its handle goes stale. |
| `oni::stack_kib(n)` | Stack size for oni summoned after this (default 256 KiB). |
| `oni::live() -> int` | Oni summoned and not yet done. |
| `oni::waiting() -> int` | Oni the runtime itself can wake (socket or deadline parks). |
| `oni::ready_count() -> int` | Length of the ready queue. |

Handles are generation-checked, so a released handle never aliases a new oni.

## Limits and sharp edges

- **One thread.** Every oni runs on the thread that summoned it. A busy oni
  that never parks starves the others. Call `time::sleep(0)` to bow out.
- **Stack size.** Each oni gets a fixed stack (256 KiB by default) with a
  guard page. Deep recursion inside an oni needs `oni::stack_kib(...)`
  first. An overflow still crashes the process, but on Linux and macOS it
  first prints `FREAK: oni: stack overflow in an oni (its stack is N KiB)`.
- **How many at once.** Each live oni's stack is two memory mappings (the
  stack and its guard page). Linux caps a process at `vm.max_map_count`
  mappings (65530 by default), so about 32,000 oni can be alive at once;
  past that, summon stops the program with a message saying so. Cap live
  oni (a hyakki torii in front of summon) or raise the limit.
- **Stacks are reused.** A finished oni's stack goes to a small cache (up to
  256 stacks) and the next summon of the same size takes it, so a summon
  that reuses a stack makes no system calls.
- **Resume and poll only from the main stack.** Nesting a resume inside an
  oni fails with `FREAK: oni: resume is only allowed from the main stack`.
- **Blocking calls still block.** `fs::*`, `process::*` and `http::*` (the
  client) are unchanged and block the whole parade. Of `http_server`, only
  `next_request` parks; the send calls queue output and never wait.
- **Platforms.** x86-64 and AArch64 on Linux (epoll) and macOS (poll), and
  Windows x64 (Fibers + WSAPoll).

## Under the hood

`freakc/runtime/freak_v35_oni.inc` holds the whole hook: a slot table with
generation handles, a ready ring, a deadline min-heap, per-socket
interest, hand-written stack switches (Fibers on Windows), and the
`freak_llvm_oni_*` adapters. `oni::summon` is the only compiler change:
the checker resolves the task name, and the emitters pass its address.
V4 links the same file: it turns the name into a task value and calls
the hook through the `freak_v4_oni_*` adapters in
`freak_v4_system_runtime.c`.
