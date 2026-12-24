category: fixes
---
On Windows, an `std::http_server` running several workers no longer leaves a client without an answer when two workers race for the same new connection: workers now accept one connection at a time.
