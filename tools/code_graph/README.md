# FREAK code graph

Use `freak_graph` to locate a declaration, inspect its calls or trace affected
callers before reading source. The native FREAK server exposes one read-only
MCP tool over stdio. Each client starts its own process and loads the same
local snapshot. No model, database service, network listener or credentials
are required.

## Agent quick start

Ask with one command. It needs Git and Python 3.11+, works from any directory
and needs no registration.

```sh
python3 tools/code_graph/ask.py definition parse_program
python3 tools/code_graph/ask.py callers parse_program --limit 5
```

`ask.py MODE NAME` takes the [modes below](#queries) with `--path`,
`--compiler`, `--depth`, `--limit` and `--offset`. `outline` and `coverage` take
a path instead of a name. Before each answer it refreshes the graph for edited
files. What happens without a graph depends on the checkout:

- **Another worktree of the repository has one from the same indexer:** it is copied and refreshed.
  The first answer takes longer if the compiler sources differ.
- **No graph anywhere, on Linux x86_64 with an authenticated `gh`:** the graph
  and tools that [main publishes](#github-actions-cache) are downloaded, then
  refreshed for this checkout. The first answer takes about 10 seconds, or up
  to about 40 if the branch changes the standard library. After a minute the
  question gets a text search and setup goes on in the background.
- **Otherwise:** the build starts in the background and each question gets a
  text search until it finishes. Progress is in `build/code_graph/setup.log`.
  The build needs Clang and the pinned Python packages.

## Register the MCP tool

Clients can also keep the graph open as the `freak_graph` MCP tool. That takes
effect in the client's next session, and only when it starts in this checkout.
Cloud sessions that start on a fresh machine or in a parent directory never
load it, so they use `ask.py`. Run one of these commands from the trusted
checkout root for the current client.

```sh
python -u tools/code_graph/ensure.py codex --query '{"mode":"definition","compiler":"v35","name":"parse_program","limit":1}'
python -u tools/code_graph/ensure.py claude
python -u tools/code_graph/ensure.py antigravity
```

The helper needs Git and Python 3.11+ with `venv`. Unless it can download
main's tools, the first build also requires Clang on `PATH` and access to the pinned Python dependencies via
pip or its cache. It creates a private environment in `build/code_graph/venv`,
builds the native workers and snapshot when needed, then queries the watcher
before registering it. The first build can take several minutes. Concurrent
setup attempts in one checkout share a lock. A healthy installation skips
package installation and compilation. The helper refreshes existing snapshots
before answering so it can pick up edits made while clients were offline.
If refresh fails, it warns that the previous snapshot may be stale.

| Client | Where a missing registration is added |
|---|---|
| Codex | User configuration via `codex mcp add`, pointing to this checkout |
| Claude Code | Local project scope via `claude mcp add --scope local` |
| Antigravity | Git-ignored workspace file `.agents/mcp_config.json` |

An existing `freak_graph` entry is preserved. If it points elsewhere, use
this checkout's local query. Follow any client trust or approval prompts.
Some clients discover new tools only after a restart. The helper prints
graph stats by default, or the requested result with `--query`.

### GitHub Actions cache

On a checkout without a snapshot, `ask.py` and `ensure.py` automatically try the latest
successful [Code graph workflow](../../.github/workflows/code-graph.yml) on
`FREAK-lang-dev/Freak-lang` main. Install GitHub CLI (`gh`) and authenticate
with Actions read access to enable downloads. Missing credentials, an expired
or invalid artifact, and network failures all fall back to local indexing.
Set `FREAK_GRAPH_OFFLINE=1` to skip GitHub access. Python packages must still
be installed or available in the pip cache.

The workflow publishes two artifacts after pushes to main, weekly, or by
manual dispatch on main. They expire after 14 days. Pull requests test the
graph and never publish.

- `freak-graph-v2` has the graph data and compiler records. It works on every
  platform.
- `freak-graph-tools-v1-linux-x86_64` has the three native tools. Compiling
  them is most of a first build. They are used only if this checkout's indexer
  sources (`tools/code_graph/*.fk` and `frontends.py`) match the ones they were
  built from. Other platforms and edited indexers build the tools locally.

The downloaded tools run on your machine, so they are accepted only from a
successful main run of this workflow in this repository. The helper checks the
publisher and ZIP digest of both artifacts against GitHub metadata, and stages
the allowed files in a private directory before refreshing and validating the
snapshot. The tools keep the compiler front ends of the main commit they came
from, as an existing installation does. If they reject this checkout's own
compiler, CLI or V4 crates, the tools are built locally. Any other file they
reject, such as one that uses syntax this branch adds, is indexed by name only.
Run `python -u tools/code_graph/build.py` to index with this checkout's compiler.

Local Git-tracked files always take precedence, including uncommitted edits,
additions staged with Git and deletions. The helper reuses lexical records
by path and content and compiler facts by worker inputs and complete unit
requests. Changing a compiler, module, manifest or standard library can
invalidate many units. Existing snapshots refresh locally without downloading.
For manual setup after installing dependencies, run
`python -u tools/code_graph/build.py --download-cache`. If a GitHub connector
handles downloads, set `FREAK_GRAPH_ARCHIVE` to the original ZIP path before
running setup. This still requires `gh` to verify the latest main artifact.

### Local fallback

If registration is unavailable, query the built snapshot from the checkout
root. This POSIX shell example works without Python or a running watcher.
Change only `arguments` for another query.

```sh
build/code_graph/freak-graph serve build/code_graph/graph.txt <<'EOF'
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"freak_graph","arguments":{"mode":"definition","compiler":"v35","name":"parse_program","limit":1}}}
EOF
```

For a stale standalone snapshot, rerun the [build command](#build-and-refresh).
Use focused source search if setup is unavailable. The following sections
also cover manual registration for each client.

## Build and refresh

Use Git, Clang and Python 3.11+ from the checkout root. Reuse an existing
virtual environment or create one in the ignored build directory. In a
POSIX shell, a fresh setup starts with these commands.

```sh
python -m venv build/code_graph/venv
. build/code_graph/venv/bin/activate
```

In the activated environment, install the dependencies and build the graph.

```sh
python -m pip install -r tools/code_graph/requirements.txt
python -u tools/code_graph/build.py
```

The build bootstraps the workers from this checkout. It reads working-tree
contents of Git-tracked files, including examples, generated sources, fixtures
and vendored code. Deleted files, symlinks and untracked files are excluded.
Use UTF-8 paths without tabs, newlines or `|`.

## Register with Codex

From the checkout root, use the same Python environment as the build. In a
POSIX shell, run the following commands.

```sh
codex mcp add freak_graph -- "$(command -v python)" -u "$PWD/build/code_graph/watch.py"
codex mcp get freak_graph
```

Codex registers the server in the current user's configuration. Its absolute
paths point to this checkout even if Codex starts in another directory.
Open a new Codex session after registration. Try asking Codex to use
`freak_graph` to find the V3.5 callers of `parse_program`. Use
`codex mcp remove freak_graph` to unregister it.

## Register with Claude Code

From the checkout root in the same activated virtual environment, use
[Claude Code's local scope](https://code.claude.com/docs/en/mcp) to register
the server for this project and user.

```sh
claude mcp add --transport stdio --scope local freak_graph -- "$(command -v python)" -u "$PWD/build/code_graph/watch.py"
claude mcp get freak_graph
```

Check `/mcp` in Claude Code and run the [quick check](#agent-quick-start).

## Register with Antigravity

[Antigravity reads the root `AGENTS.md`](https://antigravity.google/docs/rules-workflows).
To connect the tool, open the [MCP configuration](https://antigravity.google/docs/mcp)
from MCP Servers. Merge the `freak_graph` entry into `mcpServers`, keeping
other servers intact. Replace both example paths with absolute paths for
this checkout. Run `python -c "import sys; print(sys.executable)"` in the
build environment to find its interpreter.

```json
{
  "mcpServers": {
    "freak_graph": {
      "command": "/absolute/path/to/venv/bin/python",
      "args": ["-u", "/absolute/path/Freak-lang/build/code_graph/watch.py"]
    }
  }
}
```

Restart the server in MCP Servers and run the [quick check](#agent-quick-start).
Keep machine-specific paths in local configuration. Other stdio clients
can use the same command and arguments. On Windows use the virtual
environment's `Scripts/python.exe` for the watcher and
`build/code_graph/freak-graph.exe` for standalone queries.

## Automatic refresh

While clients are connected, one watcher polls tracked inputs every second.
It checks for edits made offline on startup, groups rapid saves and refreshes
after two matching polls. This includes file deletions, newly tracked files,
local Hangar manifests, the standard library plan and compiler source
manifests. Run `git add` for new files that should be indexed.

The watcher reuses unchanged file records and compiler results keyed by worker
and input, including local dependencies. Queries can still return the previous
snapshot during a refresh. The watcher validates each new snapshot and
atomically replaces `build/code_graph/graph.txt`. Connected clients pick it
up on their next request. On failure, the previous snapshot stays available
and the watcher reports the error on stderr. A further edit triggers a retry.
Another connected client takes over if the watcher exits. No background
service is needed when all clients disconnect.

The watcher uses the installed workers and Python modules under
`build/code_graph/`. Compiler and tool edits become searchable as source.
To **change the indexer itself**, rebuild with `python -u tools/code_graph/build.py`
and restart the clients. To force a fresh index, stop the clients, remove
`graph.txt` and the `units/` cache under `build/code_graph/`, then rebuild.

## Queries

Pass one of these argument objects to `freak_graph`.

| Question | Arguments |
|---|---|
| How big is this snapshot? | `{"mode":"stats"}` |
| Which front ends checked a directory? | `{"mode":"coverage","path":"src/compiler/v3/"}` |
| Where is the lexer defined? | `{"mode":"definition","name":"v4_lex_text"}` |
| Which declarations contain this text? | `{"mode":"find","name":"lex_text"}` |
| What does this file declare? | `{"mode":"outline","path":"src/compiler/v3/lexer.fk"}` |
| Where might the compiler crates call the lexer? | `{"mode":"callers","name":"v4_lex_text","path":"src/compiler/v4/crates/"}` |
| What does the compiler's cache wrapper call? | `{"mode":"callees","compiler":"v35","name":"v4_lex_text_cached","limit":5}` |
| Where is this V4 method called? | `{"mode":"callers","compiler":"v4","name":"Box::take","path":"tests/v4_safety/cases/types/list_literal_generic_method_caller_collision.fk"}` |
| Which tasks depend on the parser? | `{"mode":"impact","compiler":"v35","name":"parse_program","depth":2}` |

Names are case-sensitive. Lines are one-based. Pages default to 10 rows and
allow 1–30. Results start with the total match count. Pass the suggested
zero-based `offset` to continue.

### Compiler queries

Choose the front end that checks the source. **Use `v35` for the V4 compiler's
own implementation** and `v4` for programs written in the V4 language.
`coverage` reports `v35`, `v4`, both or `lexical` per FREAK file. It accepts a
repo-relative `path` prefix and an optional `compiler` filter.

Set `compiler` on definition, find, outline, callers or callees for compiler
records. Use `Type::method` for methods. Calls outside a task belong to
`<root>`. The `path` prefix selects the declaration being queried. If multiple
declarations match, narrow the path or compiler. Caller rows show the call
site and enclosing task. Callee rows give the local line, target name and
target declaration location. Repeated calls have separate rows.

`impact` always traverses compiler edges. It reports each reachable caller
once at its shortest distance, skipping the initial declaration even in
cycles. The default `depth` is 3 and the allowed range is 1–12. For example,
`{"mode":"impact","compiler":"v35","name":"seed","path":"examples/v35/package-consumer/core/"}`
follows both imports through to the application and test. Each row gives the
distance, declaration location and task name.

```text
4 impact v35 examples/v35/package-consumer/core/src/core.fk:1 depth 3
1 examples/v35/package-consumer/left/src/value.fk:4 value
1 examples/v35/package-consumer/right/src/value.fk:4 value
2 examples/v35/package-consumer/src/main.fk:4 main
2 examples/v35/package-consumer/tests/diamond_test.fk:5 main
```

### Scope and limits

- V3.5 uses the CLI binder and type checker for compiler and CLI aggregates,
  the V4 host crates and fixtures, libraries, scripts and local Hangar
  packages. It follows aliases, receiver and associated methods, shape
  construction, externs, builtins, pipes, interpolation and literal
  `oni::summon` targets. The worker reads tracked modules, path dependencies
  and the LLVM standard library plan. It never downloads packages. It gives
  declaration-only libraries a call-free script statement for checking.
- The V4 worker checks standalone inputs through resolution, typing and
  Built MIR. It records direct tasks, generic task calls, externs and
  statically identified impl methods. Use the declared owner name, such as
  `Box<T>::read`, to find callers on concrete instances like `Box<int>`.
  The analysis MIR omits closure bodies. Calls inside those bodies and
  calls through callbacks, closures or dynamic dispatch are excluded.
- A compiler tag means the front end accepted a unit containing that file.
  It does not certify borrow checking, code generation or a successful build.
  Impact covers static call paths within each front end. Global reads, type
  uses and other non-call dependencies are outside its scope.
- Without a compiler filter, ordinary lookups use the V4 lexer for `.fk`
  and Tree-sitter for `.py`, `.c`, `.h` and `.inc`. Calls are **bare-name
  candidates**. Here `path` filters reported locations and indented lines
  share the previous path. This includes files rejected by the front ends,
  such as negative fixtures or examples missing external dependencies.
  Candidate edges are never used for impact.

Compiler `callers` and `impact` answers end with a `Not included` line when a
file no front end accepted calls one of the traversed names. It gives the number
of by-name matches and the first location. They can be unrelated declarations
with the same name. List them with `callers`, the bare name (`repair`, not
`Ship::repair`) and no `compiler`, once per name.
No such line means the lexical index found no matching call in those files.

## Verification

```sh
python -u tools/code_graph/test_ensure.py
python -u tools/code_graph/test_ask.py
python -u tools/code_graph/test_baseline.py
python -u tools/code_graph/test_graph.py
python -u tools/code_graph/test_repo.py
```

The first four suites use temporary directories. The last refreshes the checkout
snapshot, tests a full restore, checks coverage against manifests and exercises
cross-file queries through the native server. The private V3.5 worker installs
observer hooks only in its build input. If a compiler change moves a hook,
`frontends.py` stops the build so the observation point can be reviewed.
