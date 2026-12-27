# Bootstrap

How a V4 compiler comes into existence from nothing but C, how V4 rebuilds
itself, and how the preview that ships in release archives is built and
locked. The compiler crates are FREAK; something has to compile them the
first time.

## Bootstrap mode

The crates are written in **bootstrap mode**: the FREAK subset that both the
native V3.5 compiler and V4 itself accept. Strict root scope (bible 17.4) is
V4's default; bootstrap mode is the explicit per-file compatibility mode that
also admits V3-style root `pilot` globals and executable root statements.
When V3.5 compiles the crates it uses the V4 host profile,
`--bootstrap-compat=v4-host-bootstrap-v1`, and V4 builds them with its
`bootstrap` root mode.

In practice that means crate code keeps to what V3.5 can lower too: module
globals holding array handles, integer ids, words and simple tasks. Before
using a newer V4-only form in a crate, check that the seed chain below still
builds it; `self_host.py` is the test.

## From C to V4: the seed chain

`v35_seed.py` builds every V4 tool with no Python compiler in the chain:

```text
build/freakc_v3.fk.c     committed C for an older V3 compiler (the seed)
      | clang
seed V3                  compiles the current V3 sources (src/compiler/v3) twice:
      |                  generation 1 by the seed, generation 2 by generation 1
V3.5                     = current V3.5
      |                  compiles the crates + one tools/ entry to C,
      |                  in the V4 host profile
      | clang
V4 tool                  freak_v4_compiler, freak-lsp, bridge probes, ...
```

Python only drives the steps. Every output is cached under
`build/v4_smoke/v35_seed/`, keyed by the hash of everything that went into it,
so an unchanged tree reuses it. `build_v4.py` and the `check_v4.py` build
checks use the resulting compiler; setting `FREAK_V4_COMPILER` to an existing
binary (for example a stage 1 compiler) replaces it everywhere.

## V4 builds V4: the fixed point

`self_host.py` proves V4 is self-hosting:

```text
stage 0   the V3.5-built V4 compiles the crates + tools/build_llvm.fk
          (bootstrap root mode) to an LLVM module
stage 1   that module is linked into a native V4 compiler
stage 2   the stage 1 compiler compiles the same sources again
```

The run passes when every stage reports zero diagnostics and the stage 2
module is byte-identical to stage 0, so a stage 2 binary would be the stage 1
binary. It prints wall time and peak memory per stage; expect about 8
minutes and 2 GB on a hosted runner. `--check-build` then reruns `check_v4.py`'s V4 build checks with the
stage 1 compiler; CI's "V4 self-host" lane runs exactly that.

## The previous V4 builds the new V4

`previous-v4.lock` pins one published release, with the SHA-256 of its archive
for each host. `self_host.py --previous` builds today's V4 from the V4 inside
that archive (`tools/previous_v4.py`), as Rust builds each Rust with the one
before it:

```text
previous V4       the release's engine compiles the crates + tools/build_llvm.fk;
                  the module links with the runtime objects of the same release
previous stage 1  that compiler compiles the same sources again
```

Its module must be byte-identical to the one the seed chain produces. The
"V4 from the previous V4" workflow checks that every night on main, and on
every pull request that moves the pin. It answers two questions:

- **Can V4 live without V3.5?** Nothing in this chain runs V3.5 or Python
  freakc. (The pinned engine itself was built through V3.5 when its release
  was made; that stops once the release workflow builds the engine this way.)
- **Can we trust the previous V4?** The checksum says it is the archive we
  published. The comparison says that it builds the same compiler as the
  committed C seed does, so it cannot quietly hand a bug on to its successors.

Rules for the pin:

- Move it once a new release is published: copy the archive hashes from that
  release's `SHA256SUMS` and run `self_host.py --previous`.
- Crates may use only what the pinned release's V4 accepts. A new V4 feature
  can be used in the crates after the first release that has it is pinned.

The other lanes still start from the seed chain, because it is not slower:
building V3.5 takes about 40 seconds, while the previous V4 has to
compile the whole compiler before a lane can start.

## The preview that ships

Release archives (0.16.0 and later) contain a V4 preview in `<install>/v4/`:

- `freak-v4` is the **launcher** (`tools/preview_launcher.fk`). It verifies
  the engine and runtime bytes against `runtime-sha256.manifest` before every
  command, then runs `check`, `emit` or `build`. It hands the engine a std
  root: `FREAK_HOME/std` when that has a `std.toml`, else the `std/` of the
  install the bundle sits in (`preview_std_root`).
- `freak-v4-engine` is the compiler (`tools/build_llvm.fk` plus the crates).
- `runtime/` holds the private runtime sources and prebuilt `-O2` objects for
  the host ([RUNTIME.md](RUNTIME.md)).

The V3.5 CLI forwards to it: `freak v4 <args>` passes everything through, and
`freak build|run|check|test file.fk --v4` routes one source through V4
(`src/cli/v4_forward.fk`). The release workflow builds this bundle with the staged
CLI from the release commit's own `src/compiler/v4` (unlocked mode) and smoke
tests it on every target. `tests/v3_v4_bootstrap_ci.py --development-only`
does the same locally and in CI.

`freak v4 --version` and `bootstrap-report.json` name the commit an unlocked
bundle was built from: the checkout's `HEAD`, `HEAD` plus `-modified` when
tracked V4 files differ from it, or `unrecorded` when the sources are not in a
FREAK Git checkout. Only a `--locked` bundle names the pin below.

## The locked bootstrap

`freak bootstrap-v4 --source=<v4 source> --output=<new dir> --locked`
rebuilds the preview from one immutable V4 source revision:

| File | Role |
| --- | --- |
| `bootstrap.toml` | profile: pinned `source_commit`, entry, launcher, protocol, compatibility profile, target `host`, panic `abort` |
| `bootstrap-sources.manifest` | the frozen crate order for that commit, whose crates are still in `crates/` |
| `bootstrap.lock` | SHA-256 of the source order, every source, the entry, and the metadata files (`bootstrap.toml`, `native-runtime.manifest`, `tools/preview_launcher.fk`, `tools/preview_protocol.fk`) |

The command validates the locked inputs, compiles the engine and launcher,
tests query invalidation and generated programs, and publishes the output
directory only after those checks pass. Development crates move on freely;
they do not repin the bootstrap. Two rules follow:

- **A new crate goes into `crate-sources.manifest` only.** The frozen list in
  `bootstrap-sources.manifest` must stay an ordered subsequence of it.
- **Changing a locked metadata file means updating its hash** in
  `bootstrap.lock` in the same change (`sha256sum <file>`), or the locked
  bootstrap rejects it.

`tests/v4_locked_source.py` materializes the frozen sources from Git and
checks them against the lock. The "Locked V4 bootstrap" workflow
(`.github/workflows/v4-locked-bootstrap.yml`) reconstructs the CLI and runs
the real command on Linux, macOS and Windows. Platform requirements,
publication rules and measurements are in
[`docs/v4-locked-bootstrap.md`](../../../../docs/v4-locked-bootstrap.md).

## Where the bootstrap story is told

- `docs/bootstrap-map.md` (repository docs): how V1, V3, V3.5 and V4 relate.
- [`RELEASE_CHECKLIST.md`](release/RELEASE_CHECKLIST.md) tier 2: the self-hosting
  rows and their evidence.
