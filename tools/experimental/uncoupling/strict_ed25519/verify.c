/* FREAK's strict Ed25519 verification adapter. No signing or backend fallback.
 * All Ed25519 arithmetic, scalar checks, and hashing remain in libsodium. */
#include <sodium.h>
#include <stddef.h>
#include <string.h>

enum { BAD_SIGNATURE = 1, BAD_ARGUMENT = 2, BACKEND_FAILURE = 3 };
enum { ENVELOPE_LIMIT = 16384, CONTEXT_LIMIT = 256 };
/* FREAK's existing wire policy admits only RFC 8410's exact Ed25519 SPKI form.
 * Change this only with a reviewed wire-format revision. */
static const unsigned char ed25519_spki[] = {
    0x30, 0x2a, 0x30, 0x05, 0x06, 0x03, 0x2b, 0x65, 0x70, 0x03, 0x21, 0x00
};

/* Ed25519 encodes A and the leading R of R || S as equally sized points. */
_Static_assert(crypto_core_ed25519_BYTES == crypto_sign_ed25519_PUBLICKEYBYTES
               && crypto_sign_ed25519_BYTES == 2 * crypto_core_ed25519_BYTES,
               "unexpected libsodium Ed25519 ABI");

static int admit_public_key(const unsigned char *der, size_t der_len)
{
    if (!der || der_len != sizeof(ed25519_spki) + crypto_sign_ed25519_PUBLICKEYBYTES ||
        memcmp(der, ed25519_spki, sizeof(ed25519_spki)) != 0)
        return BAD_ARGUMENT;
    if (sodium_init() < 0)
        return BACKEND_FAILURE;

    /* libsodium 1.0.22 checks canonical encoding, on-curve, main subgroup,
       and absence of small order (including identity). Use before key identity. */
    return crypto_core_ed25519_is_valid_point(der + sizeof(ed25519_spki)) == 1
        ? 0 : BAD_SIGNATURE;
}

/* Export a wrapper for trust roles, but call the local implementation
 * internally so ELF symbol interposition cannot select another policy. */
__attribute__((visibility("default")))
int freak_ed25519_public_key_admit(const unsigned char *der, size_t der_len)
{
    return admit_public_key(der, der_len);
}

static int verify_strict_message(const unsigned char *der, size_t der_len,
                                 const unsigned char *signature, size_t signature_len,
                                 const unsigned char *message, size_t message_len)
{
    if (!signature || !message || signature_len != crypto_sign_ed25519_BYTES ||
        message_len > CONTEXT_LIMIT + ENVELOPE_LIMIT)
        return BAD_ARGUMENT;
    int admission = admit_public_key(der, der_len);
    if (admission != 0)
        return admission;
    if (crypto_core_ed25519_is_valid_point(signature) != 1)
        return BAD_SIGNATURE;

    /* This exact pinned ref10 build uses its canonical-S check in open.c.
       The build explicitly disables ED25519_COMPAT, which weakens that check. */
    int result = crypto_sign_ed25519_verify_detached(signature, message,
                         (unsigned long long)message_len, der + sizeof(ed25519_spki));
    return result == 0 ? 0 : BAD_SIGNATURE;
}

__attribute__((visibility("default")))
int freak_lab_verify_ed25519(const unsigned char *der, size_t der_len,
                            const unsigned char *signature, size_t signature_len,
                            const unsigned char *context, size_t context_len,
                            const unsigned char *envelope, size_t envelope_len)
{
    if (!context || !envelope || context_len == 0 || context_len > CONTEXT_LIMIT ||
        envelope_len == 0 || envelope_len > ENVELOPE_LIMIT)
        return BAD_ARGUMENT;

    /* Serialize the existing domain-prefixed envelope byte-for-byte, not a
       different Ed25519 variant. Bounds apply before copying either field. */
    unsigned char message[CONTEXT_LIMIT + ENVELOPE_LIMIT];
    memcpy(message, context, context_len);
    memcpy(message + context_len, envelope, envelope_len);
    return verify_strict_message(der, der_len, signature, signature_len,
                                 message, context_len + envelope_len);
}
