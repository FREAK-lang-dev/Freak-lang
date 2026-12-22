category: tooling
---
`python3 tools/code_graph/ask.py callers parse_program` answers [code graph questions](tools/code_graph/README.md#agent-quick-start) from any directory without registering an MCP server or restarting the client. The first call in a checkout starts the build in the background and searches text until it finishes. New worktrees copy an existing graph.
