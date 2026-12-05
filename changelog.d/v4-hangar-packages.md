category: v4
---
V4 builds load Hangar packages: the project's `hangar.toml` names its
`[modules]` and `[dependencies]`, path dependencies and packages installed
under `hangar_modules/` are read, and `use geo_kit::{area, perimeter as edge}`
selects what a package's `[exports]` publishes. Git and registry packages
from Hangar's store and namespace imports (`use dep`) are not loaded by V4
yet and are refused by name.
