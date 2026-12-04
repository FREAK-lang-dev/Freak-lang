/* Built only as its own test-only DSO. Never linked into the product adapter.
 * Exercise the same strict primitive for published vectors whose messages
 * cannot be split into the two required nonempty FREAK wire fields. */
#include "verify.c"

__attribute__((visibility("default")))
int freak_ed25519_verify_raw_test(const unsigned char *der, size_t der_len,
                                 const unsigned char *signature, size_t signature_len,
                                 const unsigned char *message, size_t message_len)
{
    return verify_strict_message(der, der_len, signature, signature_len,
                                 message, message_len);
}
