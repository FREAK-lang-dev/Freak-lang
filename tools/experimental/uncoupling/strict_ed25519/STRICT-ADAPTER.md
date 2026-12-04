# Round 5 strict static verifier adapter (review candidate)

This change integrates the formally approved Ed25519 policy into the real native FREAK verification C entry point rather than the supplemental policy probe. All mathematical and hashing operations are libsodium code. No signing entry, unrelated metadata/dependency change, install, production launch, or protected platform implementation is included.

## Native contract

- `freak_ed25519_public_key_admit(der, length)` accepts exact RFC 8410 Ed25519 SPKI wrapper and canonical nonidentity prime-order public key A. Use this same admission before deriving each enrollment or delegation key identity.
- Existing ABI `freak_lab_verify_ed25519(der, der_len, sig, sig_len, context, context_len, envelope, envelope_len)` verifies pure Ed25519 over exact `context || envelope`, with the existing strictly nonempty bounded fields. Both A and R must pass libsodium’s canonical/main-subgroup/non-small-order point validation. Detached verification requires canonical S in the signed, source-pinned libsodium 1.0.22 ref10 backend; compile with the compatibility path explicitly disabled. No fallback.
- Both functions return 0 success, 1 signature/point policy refusal, 2 malformed/bounds error, 3 backend initialization failure. Any nonzero value must refuse. The shared admission called from the verifier is local, so dynamic linking cannot silently bind that internal decision to a different exported routine.
- The separate test DSO exports only `freak_ed25519_verify_raw_test(der, der_len, sig, sig_len, message, message_len)`, compiled from the same internal verification operation. It enables published raw vectors where a two-nonempty-field split is impossible. The ordinary adapter does not contain this export/bridge. Do not ship test DSO.
- Keep the pre-existing authenticated metadata schemas, role/domain distinctions, exact signed byte interpretation and dependency qualification in trust callers. Passing this adapter's checks alone is not trust admission.

## Build and evidence

Authenticate the original vendor release and detached signature against the independently pinned primary and signing subkey with the prior packet instructions before calling the build. The archive digest/epoch/version are deliberate source pins, not local mutable policy. Verified new build directories only; no installation. GNU/Linux x86-64 glibc is the previously exercised adapter profile; do not infer Windows, macOS or arm64 qualification.

    bash source/build-static-adapter.sh /verified/libsodium-1.0.22.tar.gz ./new-build --with-test-bridge
    /usr/bin/python3 -B source/check-adapter.py ./new-build /pinned/wycheproof-ed25519.json

An ordinary build omits the optional third argument: it creates no raw-test artifact. Confirm the adapter exports exactly the two intended public symbols and lists only libc as a dynamic dependency; libsodium is static, and no OpenSSL component is linked. The focused smoke checks pinned published fixtures, bound fields and export separation. The independently owned deterministic gate additionally exercises all 215 published vectors and exact-role integration.

Upstream references: [RFC 8410](https://www.rfc-editor.org/rfc/rfc8410.html) (SPKI), [RFC 8032](https://www.rfc-editor.org/rfc/rfc8032.html) (pure Ed25519 and canonical S), and [libsodium point validation](https://doc.libsodium.org/advanced/point-arithmetic). The archive's exact ref10 `open.c` source is the authority for canonical-S behavior when `ED25519_COMPAT` is disabled.
