category: v4
---
V4 builds `std::json_document` and `std::http_server`: every `json_document::` and `http_server::` builtin V3.5 types now runs on V4 with V3.5's output, so strict JSON documents and the bounded HTTP/1 server work through `use std::json_document::*` and `use std::http_server::*`. A V4 request word turns bytes that are not UTF-8 (an obs-text header value) into U+FFFD; the ByteBuffer calls keep the raw bytes. Native targets only.
