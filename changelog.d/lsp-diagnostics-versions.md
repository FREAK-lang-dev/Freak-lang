category: editors
---
`freak-lsp` clears out-of-date V3.5 checks after edits and tags diagnostics with
the editor’s document version. Live V4 diagnostics clear when their buffer
changes and rerun when typing in that buffer settles.
V3.5 parser reports include the suggested correction and a narrower source range.
