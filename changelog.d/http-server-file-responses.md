category: std
pr: 329
---
`std::http_server` exposes the peer address and supports byte ranges and
conditional file responses. File streaming uses `sendfile` on macOS and Linux.
