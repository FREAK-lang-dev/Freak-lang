category: hangar
issues: 204
---
`hangar publish` checks `project.version` against strict SemVer 2.0.0 (three
numeric parts, no leading zeros, valid pre-release and build identifiers)
before packing anything. `std::version` gains `ver_valid_strict`.
