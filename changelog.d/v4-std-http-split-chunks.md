category: v4
---
`std::http` on V4 keeps a UTF-8 character that a chunked reply splits across
two chunks: the response is read and dechunked as bytes before it becomes
text, where it used to come out as U+FFFD.
