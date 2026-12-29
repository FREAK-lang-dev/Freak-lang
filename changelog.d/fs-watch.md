category: apis
---
`fs::watch_ticket(folder, recursive)` watches a folder for changes (inotify on
Linux, ReadDirectoryChangesW on Windows). `fs::watch_poll(watch)` returns how
many changes happened since the last poll without blocking (or -1 when too many
piled up: rescan), and `fs::result_entry` / `fs::watch_kind` say which path
changed and how (1 created, 2 changed, 3 removed, 4 renamed away, 5 renamed
here). V3.5 only; other systems get a failed result that says why.
