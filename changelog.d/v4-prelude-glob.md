category: v4
---
V4: `use helper::*` in a script now counts the names `helper` launches as the
script's own. A helper task that shares its name with a standard one, such as
`int_to_hex`, is called instead of being refused as defined twice.
