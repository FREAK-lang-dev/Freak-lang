# FREAK changelog

Every meaningful user-facing change, release by release, with the pull
requests and issues behind it. The short, readable announcement for each
release lives in [`docs/releases/`](docs/releases/). This file is the full
record.

Entries come from `changelog.d/` fragments (see
[`changelog.d/README.md`](changelog.d/README.md)) and are assembled by
`tools/changelog.py build` at release time. *V3.5* means the default
compiler behind `freak build` / `freak run`; *V4* means the Project 00-Unit
compiler that ships as the bundled `freak v4` preview.

## 0.16.0 "Afterburner"

Released 2026-12-01 (tag `v0.16.0`, commit `6704b885`). The announcement
gives 2026-11-25, the day of the feature freeze; the tag was cut on
2026-11-30 and the GitHub release published on 2026-12-01.
Announcement: [docs/releases/v0.16.0.md](docs/releases/v0.16.0.md).
49 pull requests merged between `v0.15.2` and `v0.16.0`; the ones users can
notice are listed below.

### Language and syntax

- V3.5: `==` on lists compares contents, so `["x"] == ["x"]` is `true`. It
  used to compare list handles. ([#286](https://github.com/FREAK-lang-dev/Freak-lang/pull/286), [#279](https://github.com/FREAK-lang-dev/Freak-lang/issues/279))
- V3.5: `extern [C, link="name"] { ... }` and `extern [C, load="name"] { ... }`
  blocks declare functions from prebuilt C shared libraries. `link=` links at
  build time, `load=` resolves each function on first call. Blocks can be
  limited to a target with `if target_os = "..."`, and `@link_name("sym")`
  binds a FREAK name to a different C symbol. Bible §16.2 and §16.7; guide
  `docs/native-ffi.md`. ([#282](https://github.com/FREAK-lang-dev/Freak-lang/pull/282))
- `oni` is now a reserved builtin namespace. ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))

### V3.5 compiler

- `freak build` and `freak run` build each LLVM module in process through
  LLVM 22.1.8's IRBuilder, optimize it there and emit an object file
  directly; clang is only the linker. The textual `.ll` is still written next
  to the source. If the IRBuilder rejects a module, the build prints one dim
  line and continues from the textual IR. `--llvm-text` or
  `FREAK_IRBUILDER=off` selects the 0.15 path, `--lto=thin|full` always links
  textual IR, and `FREAK_IRBUILDER_TRACE=1` prints which path ran. Background:
  `docs/v35-irbuilder.md`. ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292), [#283](https://github.com/FREAK-lang-dev/Freak-lang/pull/283))
- Passing a `word` to a task no longer copies it: LLVM builds share the
  string and C builds borrow it. ([#286](https://github.com/FREAK-lang-dev/Freak-lang/pull/286), [#285](https://github.com/FREAK-lang-dev/Freak-lang/issues/285))
- FFI signatures use the `std::ffi` C aliases (`c_int`, `c_long`, `usize`,
  `c_double`, `c_bool`, `*const c_char`, ...) at their real C width. Types
  that are not FFI-safe (`word`, `List`, plain `int`) are rejected by name.
  A `load=` library or symbol that is missing stops the program with a
  message naming it. Both backends. ([#282](https://github.com/FREAK-lang-dev/Freak-lang/pull/282))

### V4 / Project 00-Unit

These changes are in the V4 compiler that ships as the bundled `freak v4`
preview. Everything listed compiles to native code; forms V4 cannot lower
yet are refused by name.

- Closures: a closure value is a code pointer plus an environment, and
  `Callable`, `MutCallable` and one-shot calls run natively.
  ([#243](https://github.com/FREAK-lang-dev/Freak-lang/pull/243))
- Closures nested in closures, closures that capture closures, and closures
  that take or return `word`. TY infers a closure's result from every
  `give back` and arrow body and names the error when they disagree; editor
  hover agrees with the compiled result. Closure effect summaries are
  checked. ([#260](https://github.com/FREAK-lang-dev/Freak-lang/pull/260))
- Closures inside generic instances, and loans held in aggregate slots.
  ([#320](https://github.com/FREAK-lang-dev/Freak-lang/pull/320))
- `lend` and `lend mut` parameters are passed as pointers to the caller's
  place, and borrowed results (`-> lend 'a T`) return the lent place's
  address. ([#254](https://github.com/FREAK-lang-dev/Freak-lang/pull/254))
- Drops follow a drop plan sealed by the borrow checker (Meiya): reverse
  declaration order, runtime drop flags where needed, in-place repair after
  partial moves, and route payloads dropped by tag.
  ([#255](https://github.com/FREAK-lang-dev/Freak-lang/pull/255))
- `lend dyn Doctrine` and `lend mut dyn Doctrine` parameters: a fat pointer
  plus a sealed vtable per (type, doctrine) pair.
  ([#261](https://github.com/FREAK-lang-dev/Freak-lang/pull/261))
- Generics are monomorphized: generic tasks, shapes, routes and generic
  impls, with methods callable by receiver, operator (including
  `Index`/`IndexMut`), pipe, associated or UFCS call.
  ([#265](https://github.com/FREAK-lang-dev/Freak-lang/pull/265))
- `List<T>` with unboxed elements: literals, `push`, `length`,
  bounds-checked `get` and indexing (panics with
  `index i out of bounds (len n)`), and `for each` over a list.
  ([#269](https://github.com/FREAK-lang-dev/Freak-lang/pull/269))
- Lists inside shapes, tuples, fixed arrays, other lists, route payloads and
  recursive types such as `route Tree { Node { kids: List<Tree> } }`.
  ([#290](https://github.com/FREAK-lang-dev/Freak-lang/pull/290))
- Lists of `maybe` and `result` values.
  ([#319](https://github.com/FREAK-lang-dev/Freak-lang/pull/319))
- `Map<K, V>` (literals, access, mutation) and `Set<T>`.
  ([#293](https://github.com/FREAK-lang-dev/Freak-lang/pull/293))
- `Shared<T>`, `Weak<T>` and the `SharedMut<T>` guard, with runtime borrow
  state behind `.borrow()`, `.borrow_mut()` and `.get_mut()`.
  ([#291](https://github.com/FREAK-lang-dev/Freak-lang/pull/291))
- Raw memory: `alloc`, `free`, `null<T>()`, `zeroed<T>()`, `size_of<T>()`,
  `align_of<T>()` and `p.read_unaligned()`. Every raw-memory operation in
  bible §16.4 is checked at its honor rank.
  ([#318](https://github.com/FREAK-lang-dev/Freak-lang/pull/318))
- A `lend s: word` parameter of an `extern [C]` member is passed to C as
  `(const char*, size_t)` without copying.
  ([#321](https://github.com/FREAK-lang-dev/Freak-lang/pull/321))
- Declarations of V4 runtime helpers carry `nounwind`, and the word and
  array queries that allocate nothing carry `readonly`, so LLVM can optimize
  around them. ([#289](https://github.com/FREAK-lang-dev/Freak-lang/pull/289))

### Runtime

- `std::http_server` serves every connection from one event loop per
  process (epoll on Linux, kqueue on macOS, WSAPoll on Windows), so a slow
  client only holds its own connection. HTTP/1.1 keep-alive and pipelining
  are on by default (`http_set_keep_alive`). `http_set_workers` and
  `FREAK_HTTP_WORKERS` fork worker processes that share the listener and are
  restarted if they crash; `http_set_max_connections` caps connections per
  worker. ([#298](https://github.com/FREAK-lang-dev/Freak-lang/pull/298))
- Green tasks: `oni::summon("task", arg)` starts a stackful green task on
  the current OS thread, and inside one `tcp::socket_*` and `time::sleep`
  park the task instead of blocking. This is the hook behind the hyakki
  async runtime package. Guide: `docs/oni.md`.
  ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))
- The LLVM array pool grows on demand instead of stopping at 1024 live
  arrays. ([#307](https://github.com/FREAK-lang-dev/Freak-lang/pull/307))
- TCP sockets set `TCP_NODELAY`. ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))
- The runtime API marker is `freak-v3-runtime-api-7`, and `freak doctor`
  expects 18 std modules and 49 runtime files.
  ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303), [#315](https://github.com/FREAK-lang-dev/Freak-lang/pull/315))

### Standard library

- `std::tls`: native TLS 1.2/1.3 client and server over TCP sockets, on
  vendored, unmodified Mbed TLS 3.6.8 LTS, linked only into programs that
  use it. Verification on by default with hostname/IP checks, custom CA
  files, client certificates, SNI, ALPN, non-blocking sessions and the
  RFC 5929 `tls-server-end-point` channel binding.
  ([#315](https://github.com/FREAK-lang-dev/Freak-lang/pull/315))
- `std::crypto`: SHA-256, HMAC-SHA-256 and PBKDF2-HMAC-SHA-256.
  ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))
- `std::random`: integers, unbiased ranges, hex strings and byte fills from
  the operating system's secure generator.
  ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))
- `std::ffi`: C type aliases plus helpers for C strings and raw memory.
  ([#282](https://github.com/FREAK-lang-dev/Freak-lang/pull/282))
- `std::json` escapes strings when it stringifies, stringifies numbers
  exactly, reports parse errors as state (`json_ok`, `json_last_error`,
  `json_error_pos`), parses iteratively with no container cap, allocates its
  pool only when used, and adds builders and `json_stringify_pretty`.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::algorithm` sorts arrays with a stable O(n log n) merge sort and adds
  `list_sort_int` / `list_sort_word`.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::string` adds UTF-8 aware `reverse`, `trim_left` / `trim_right`,
  `last_index_of`, `index_of_from`, `strip_prefix` / `strip_suffix`,
  `center` and `char_count`.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::convert` adds `base_to_int`, `hex_to_int`, `bin_to_int` and
  `oct_to_int`, and handles the smallest `int` exactly.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::version` orders SemVer pre-releases by the spec
  (`alpha.2 < alpha.10 < beta`). ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `std::http` decodes chunked bodies and adds `http_resp_header`,
  `http_patch`, `http_request` and a response size cap.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))

### New and stabilized APIs

- Words and lists: `word.split(sep)` returns a `List` of words,
  `list.join(sep)` joins `int`, `num`, `bool` and `word` lists, and
  `list.contains(x)` works on the same element types, on LLVM and C.
  ([#286](https://github.com/FREAK-lang-dev/Freak-lang/pull/286))
- `std::http_server`: `http_set_keep_alive`, `http_set_workers`,
  `http_worker_index`, `http_set_max_connections`.
  ([#298](https://github.com/FREAK-lang-dev/Freak-lang/pull/298))
- `oni::summon`. ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))

### Compilation targets and platform support

- Linux and macOS binaries carry LLVM statically and still need only libc.
  On Windows, `freak.exe` loads `runtime/LLVM-C.dll` from the install and
  falls back to textual IR without it.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- Every release archive carries a prebuilt V4 preview under `freak/v4/`
  (launcher, engine, hash-pinned runtime, provenance report), built from the
  release's own sources and smoke-tested per target before the archive is
  sealed. Scoop and WinGet get it; the Homebrew formula does not yet.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))

### Hangar

- The standard library can update without a compiler release. The CLI loads
  std from a `std/std.toml` manifest and can switch to a newer signed bundle
  in `~/.hangar/std`, managed with `hangar std status | update | list |
  install | use | rollback | pin | unpin | prune`. A damaged selected bundle
  falls back to the bundled std with a notice; a damaged bundle pinned by a
  project's `std.lock` stops the build. `FREAK_STD=bundled` forces the
  bundled copy. ([#301](https://github.com/FREAK-lang-dev/Freak-lang/pull/301))
- `hangar publish` reads `CHANGELOG.md` (or `[project] changelog`) and
  refuses to publish without a heading for the version with text under it.
  The entry is shown on the package's Changelog tab on the registry.
  ([#305](https://github.com/FREAK-lang-dev/Freak-lang/pull/305))
- In-tree `packages/cockpit`: 0.2.0 gets the changelog `hangar publish`
  needs and ASCII markers instead of mojibake on Windows
  ([#322](https://github.com/FREAK-lang-dev/Freak-lang/pull/322)); 0.3.0
  "zero-shiki" adds the `Cockpit` shape, a black box that records each frame
  as draw commands, and a windowless flight sim for tests
  ([#330](https://github.com/FREAK-lang-dev/Freak-lang/pull/330)).

### CLI and developer tooling

- Builds show live phase rows with millisecond timers and a summary card in
  a terminal; pipes, CI and `FREAK_PLAIN=1` keep plain output. Every
  build-shaped command reports its time, and `--timings`,
  `--timings=json` and `--timings=off` control the report.
  ([#284](https://github.com/FREAK-lang-dev/Freak-lang/pull/284))
- `freak v4 --version | check | emit | build` runs the bundled V4 preview,
  and `freak bootstrap-v4` builds one from a source checkout.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- `freak doctor` reports the LLVM backend
  (`in-process IRBuilder, LLVM 22.1.8`), and `freak doctor --json` has
  `checks.irbuilder`. ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- `--lib-dir=DIR` and `--link=NAME` add library search paths and libraries
  for FFI builds, binaries get an rpath for their own folder on Linux and
  macOS, and `freak run` rebuilds when a linked library changes.
  ([#282](https://github.com/FREAK-lang-dev/Freak-lang/pull/282))

### Performance

- In-process IRBuilder: a large image-decoding test suite's native compile
  step went from 7.5 s to 4.4 s. ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- `std::http_server` with 4 workers on the akuma experiment app went from
  8.9k to 59k requests/s, with p99 latency from 386 ms to 4.8 ms. Measured:
  `benchmarks/v35/http_server_load.md`.
  ([#298](https://github.com/FREAK-lang-dev/Freak-lang/pull/298))
- `std::algorithm` array sorts are about 400x faster at 20k items.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- Request-heavy programs spend less time on strings and arrays: owned-word
  slots are reused and looked up once, `word_from_int` skips `snprintf`,
  UTF-8 validation has an ASCII fast path, word `==` checks the first byte
  first, and `contains` / `replace` use `memchr`.
  ([#307](https://github.com/FREAK-lang-dev/Freak-lang/pull/307))
- Faster `ByteBuffer` integer reads and writes and container checks.
  ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))

### Security

- `std::tls` verifies certificates by default, rejects oversized
  certificate chains, unknown verify modes and ALPN names with NUL bytes,
  and tells a real `close_notify` apart from a truncated stream
  (`tls_closed_cleanly`). ([#315](https://github.com/FREAK-lang-dev/Freak-lang/pull/315))
- `std::random` has no weaker fallback: if the OS source fails, it fails.
  ([#309](https://github.com/FREAK-lang-dev/Freak-lang/pull/309))
- Std bundles are checked with a built-in Ed25519 verifier, must match the
  compiler's API levels, and are re-hashed before every build.
  ([#301](https://github.com/FREAK-lang-dev/Freak-lang/pull/301))
- V4: raw-pointer operations inside closure bodies now go through the
  `trust me` gate. ([#243](https://github.com/FREAK-lang-dev/Freak-lang/pull/243), [#246](https://github.com/FREAK-lang-dev/Freak-lang/issues/246))
- The bundled V4 launcher re-hashes its engine and every runtime file on
  each run. ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))

### Bug fixes

- Hangar works in project folders that other accounts can also write, such
  as Windows projects on a second drive (`D:\Projects\app`, which inherits
  "Authenticated Users: Modify") and `umask 002` folders on Linux and macOS.
  `freak build`, `hangar add` and `hangar init` used to refuse them; Hangar
  now only requires that you own the project folder, and its private state
  under `.freak` keeps the strict rules.
  ([#278](https://github.com/FREAK-lang-dev/Freak-lang/pull/278))
- `oni`: cancelling one green task that waits on a shared listener or
  stream no longer fails every other task on that socket; only the socket's
  own timeout marks the socket.
  ([#335](https://github.com/FREAK-lang-dev/Freak-lang/pull/335))
- `std::json` no longer crashes on large documents.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- Servers no longer break under load when more than 1024 arrays are live
  (LLVM builds). ([#307](https://github.com/FREAK-lang-dev/Freak-lang/pull/307))
- V4: tuple and fixed-array literal elements short-circuit `and` / `or` and
  wire `?` correctly. ([#269](https://github.com/FREAK-lang-dev/Freak-lang/pull/269), [#271](https://github.com/FREAK-lang-dev/Freak-lang/issues/271))
- V4: modules whose only word owners are aggregates declare the word
  runtime, instead of failing in LLVM.
  ([#259](https://github.com/FREAK-lang-dev/Freak-lang/pull/259))
- `freak bootstrap-v4` (unlocked) builds the current V4 crate order,
  including `freak_mir_transform`.
  ([#337](https://github.com/FREAK-lang-dev/Freak-lang/pull/337))

### Compatibility and migration

- `std::http_server` answers asynchronously: `send_text` / `send_bytes`
  return 1 once the response is queued, releasing a request without
  answering closes its connection, and state in memory is per worker (open
  sockets and database connections after the first `next_request`).
  ([#298](https://github.com/FREAK-lang-dev/Freak-lang/pull/298))
- `hangar publish` needs a `## <version>` entry in `CHANGELOG.md`.
  ([#305](https://github.com/FREAK-lang-dev/Freak-lang/pull/305))
- `std::json` parse errors are reported through `json_ok` /
  `json_last_error` / `json_error_pos` instead of printed text.
  ([#297](https://github.com/FREAK-lang-dev/Freak-lang/pull/297))
- `oni` is reserved; a user namespace with that name must be renamed.
  ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))
- Packagers: the runtime API marker moved from `-3` to `-7`, and archives
  add `freak/v4/` and, on Windows, `freak/runtime/LLVM-C.dll`.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292), [#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))

### Known limitations

- `oni` runs on one OS thread; a stack overflow in an oni crashes like one
  in `main`; file, process, HTTP client and `http_server` calls still block.
  ([#303](https://github.com/FREAK-lang-dev/Freak-lang/pull/303))
- Hosted std bundles come after 0.16.0; for now `hangar std install <file>`
  is the way in. `runtime`, `ui` and `http_server` always come from the
  compiler. ([#301](https://github.com/FREAK-lang-dev/Freak-lang/pull/301))
- Lists of shapes have no `contains` yet.
  ([#286](https://github.com/FREAK-lang-dev/Freak-lang/pull/286))
- The V4 preview builds for the host target only, needs Clang 15+ at build
  time, takes absolute paths, and only writes into folders you own.
  ([#292](https://github.com/FREAK-lang-dev/Freak-lang/pull/292))
- V4 refuses `copy_nonoverlapping`, `lend *p` and `direct_order` by name,
  and some closure effect-summary cases are still refused.
  ([#318](https://github.com/FREAK-lang-dev/Freak-lang/pull/318), [#320](https://github.com/FREAK-lang-dev/Freak-lang/pull/320))

## 0.15.2

The full changelog was not reconstructed for this release. See the
announcement: [docs/releases/v0.15.2.md](docs/releases/v0.15.2.md).

## 0.15.1

See the announcement: [docs/releases/v0.15.1.md](docs/releases/v0.15.1.md).

## 0.15.0 "Maverick"

See the announcement: [docs/releases/v0.15.0.md](docs/releases/v0.15.0.md).
