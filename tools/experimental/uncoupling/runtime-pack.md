# Experimental runtime-pack verification

The consumer checks one exact Linux x86-64 ABI, sysroot identity, build
profile, producer identity and externally pinned Ed25519 public key. It
requires the exact configured pack version and stages verified object and
license bytes in an owned private directory. This is not a release trust
root or key distribution policy. A pack cannot select its own trusted key.

The fixture signer uses an ephemeral in-memory test key. Do not use it to
sign a release. The prototype is not shipped with the normal compiler and
does not change existing cache or toolchain policy. It assumes the caller
has authenticated its own installation, policy and verifier tooling.

```sh
/usr/bin/python3 -B tools/experimental/uncoupling/test_runtime_pack.py -v
```
