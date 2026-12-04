# Strict verification qualification gate

**Review/test lane only.** This gate exercises the common strict signing policy, not production
security certification, key provisioning, protected installation, deployment, or release approval.

## What must pass

1. Authenticate the exact libsodium point-release source tarball with its pinned SHA-256, detached
   publisher signature, signing subkey and primary key. Build locally. No system-installed crypto,
   fallback verification backend, load-time dynamic crypto dependency, silent skip, or library
   binary cross-platform digest assumption is used. Hosted download failure fails closed; an
   explicitly supplied offline copy still goes through the *same* authentication.
2. Run the same private strict verification function used by the ordinary adapter over all
   210 Wycheproof and five RFC 8032 Section 7.1 published pure Ed25519 verification vectors,
   including the valid empty known answer. The separate test DSO includes the exact adapter source;
   the ordinary adapter must not export the raw test ABI. The known published vectors' categories
   are the independent oracle: **accept valid only**, reject both invalid and upstream
   “acceptable.” In aggregate, 122 accept and 93 refuse. This fixed corpus count is not generated
   from the implementation being tested.
3. Exercise the actual bounded domain+envelope signature ABI on every published vector whose
   original transcript can be split byte-for-byte into two nonempty buffers (158 for this pinned
   corpus). Separately assert that empty input is refused by the ordinary ABI, including when
   concatenation would have been a valid primitive transcript. Check the public-key admission ABI
   on all 215 rows; valid rows must admit and published low/mixed-order-key rows must refuse.
4. Only then run the real FREAK role integration/regression tests with the exact built strict
   verifier: runtime-core, R1.5, state, revocation, release, link/dependency and real role envelope
   checks supplied by the release-trust overlay. Require the exact reviewed R1.5 checker before
   starting; its absence or mismatch is a failure, not a successful skip. The role runner must
   also fail if any integration test skips. These tests are separate from synthetic domain
   splitting and preserve existing correctness gates. OpenSSL is allowed only as the test fixture's
   signing/key-generation tool, never as a trust verification fallback.

The runner requires Linux x86-64, GNU build tools/binutils, GnuPG, Python 3 and installed
ordinary CI fixture tooling. Current proposed hosted profile: GitHub's Ubuntu 24.04 x86-64 runner.
No other target is certified by this check. Extend platform coverage explicitly when the strict
adapter is qualified there, and run every applicable case. The result is a stable per-row JSON
without timestamps, installation paths, or linked binary hashes. Local build digests are computed
only to load the exact just-built lab DSO; they do not supply test expectations or establish
production trust.

## Reproduce

From the exact composed release-trust review tree, with the adapter under
`tools/experimental/uncoupling/strict_ed25519/`, this overlay, the strict-role runner and reviewed
`freakc/runtime/runtime2freak/admit.py`:

```sh
tools="$PWD/tools/experimental/uncoupling"
work=$(mktemp -d)
bash "$tools/signature_ci/run_gate.sh" "$work/review" \
  "$tools/strict_ed25519/build-static-adapter.sh" \
  "$PWD/freakc/runtime/runtime2freak/admit.py"
```

Append a fourth argument for the original libsodium archive and detached signature from the Round 4
verified build-input packet. No keyring, privileged install, system policy or trust anchor changes.
The local session leaves evidence under its new work directory. Do not copy an old pass or substitute
an unreviewed archive, corpus, probe library or fixture.

The source and decision pins are deliberate, reviewable invariants. Upgrade requires inspecting the
source signature and library policy, the new dataset and expected classifications, affected ABI,
consumer tests and any supported-platform results. A different toolchain can produce a different
ELF DSO digest while still giving identical decisions.

## Registering the check without skips

The proposed workflow is triggered on all candidate PRs, merge groups and pushes to `main`; no
path or PR-branch exclusion, permissive condition, continued step after errors, or substitute job.
Its stable job check is **Strict signature policy (Linux x86-64)** from GitHub Actions. The maintainer
must observe a successful hosted registration for the composed qualification head and then require
this exact check (expected app GitHub Actions) through the standard branch or organization ruleset
for the qualified lane. Review changes to the workflow, oracle, and adapter as trust-contract
changes. A check definition is not proof of enforcement; track branch rules separately. Neither
GitHub settings nor production rollout can be changed by executing this local harness.

## Public fixture provenance

- `wycheproof-ed25519.json`: [C2SP Wycheproof pinned source](https://github.com/C2SP/wycheproof/blob/c0cfeee0654850a5f407628a00381e6e685227cd/testvectors_v1/ed25519_test.json),
  Git blob `3f991dd56496129e3a99b6b486408ef8f3df6945`, accompanying Apache license.
- `rfc8032-7.1-public.json`: [RFC 8032 §7.1](https://www.rfc-editor.org/rfc/rfc8032#section-7.1)
  pure Ed25519 public keys, signatures and message bytes only; no signing seeds. Text source and
  derived JSON are separately pinned. Section 7.2 onward is not the selected pure mode.
- `libsodium-publisher.asc`: upstream public key published in the
  [libsodium installation documentation](https://doc.libsodium.org/installation), with source and
  detached signature obtained from the [release index](https://download.libsodium.org/libsodium/releases/).
- Reference on PR and merge-queue gating:
  [GitHub required status checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks).
