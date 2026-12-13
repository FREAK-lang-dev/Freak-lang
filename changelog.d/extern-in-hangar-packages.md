category: hangar
---
Hangar packages can call C: a dependency's `extern [C, link=...]` and
`extern [C, load=...]` blocks build once its hangar.toml lists each library
in a new `[native]` table (`sqlite3 = "link"`), so every package shows the
native libraries it uses. Two packages and the app can bind the same C symbol.
