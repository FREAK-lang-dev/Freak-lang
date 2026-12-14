category: fixes
---
V3.5 HTTP servers now release partial request bodies as soon as the parser rejects a request, without changing its status or response.
