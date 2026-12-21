#!/usr/bin/env python3
"""Admit trusted-producer runtime objects to a bounded Linux x86-64 library.

The compiler coordinator supplies typed declarations from its own ABI sidecars
(or an explicitly reviewed native contract). ELF checks symbol and relocation
closure, not type, ownership, provenance, or arbitrary .text semantics.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat
import struct
import sys
import tempfile
from typing import Mapping

TARGET = "x86_64-unknown-linux-gnu"
PLAN_SCHEMA = "runtime2freak-r1.5-plan-v1"
REPORT_SCHEMA = "runtime2freak-r1.5-receipt-v1"
MAX_PLAN = 256 << 10
MAX_OBJECT = 1 << 20
MAX_ARCHIVE = 8 << 20
MAX_MODULES = 32
MAX_SYMBOLS_PER_ROLE = 32
_SYMBOL = re.compile(r"[A-Za-z_][A-Za-z_0-9]{0,79}")
_OBJECT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,12}\.o")
_ABI_TYPE = r"(?:i64|opaque-const\*)"
_ABI = re.compile(rf"{_ABI_TYPE}\((?:{_ABI_TYPE}(?:,{_ABI_TYPE}){{0,5}})?\)")
_STARTUP_NAMES = {"main", "_start", "_init", "_fini", "__libc_start_main", "__freak_user_main",
                  "freak_llvm_setup_args", "freak_enable_ansi"}
_STARTUP_PREFIXES = ("__freak_generated_", "_GLOBAL__sub_", "__cxa_")
_AR_MAGIC = b"!<arch>\n"
_AR_HEADER = struct.Struct("16s12s6s6s8s10s2s")
_ELF_HEADER = struct.Struct("<HHIQQQIHHHHHH")
_ELF_SECTION = struct.Struct("<IIQQQQIIQQ")
_ELF_SYMBOL = struct.Struct("<IBBHQQ")
_ELF_RELA = struct.Struct("<QQq")


class Reject(ValueError):
    """The inputs do not satisfy the R1.5 admission profile."""


def _require(condition, reason: str) -> None:
    if not condition:
        raise Reject(reason)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_number(_token):
    raise Reject("runtime plan JSON has no numeric fields")


def read_regular(path: Path, limit: int) -> bytes:
    """Snapshot one bounded, non-symlink regular file; do not re-open it."""
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        _require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= limit,
                 f"expected a nonempty regular file of at most {limit} bytes: {path.name}")
        raw = stream.read(before.st_size + 1)
        after = os.fstat(stream.fileno())
    _require(len(raw) == before.st_size == after.st_size and
             (before.st_mtime_ns, before.st_ctime_ns) == (after.st_mtime_ns, after.st_ctime_ns),
             f"file changed while reading: {path.name}")
    return raw


def read_json(path: Path | str) -> object:
    """Read bounded UTF-8 plan JSON without silently collapsing duplicates."""
    try:
        return json.loads(read_regular(Path(path), MAX_PLAN).decode("utf-8"),
                          object_pairs_hook=_unique_pairs, parse_constant=_reject_number,
                          parse_int=_reject_number, parse_float=_reject_number)
    except (UnicodeError, RecursionError, json.JSONDecodeError) as exc:
        raise Reject(f"invalid plan JSON: {exc}") from exc


def _external_symbol(name: object) -> bool:
    return (isinstance(name, str) and _SYMBOL.fullmatch(name) is not None
            and name not in _STARTUP_NAMES and not name.startswith(_STARTUP_PREFIXES))


def _signature(abi: object) -> bool:
    return isinstance(abi, str) and len(abi) <= 100 and _ABI.fullmatch(abi) is not None


def _acyclic(graph: Mapping[str, set[str]]) -> None:
    visited, stack = set(), []

    def walk(name):
        if name in stack:
            raise Reject("runtime dependency cycle: " + " -> ".join(stack[stack.index(name):] + [name]))
        if name not in visited:
            stack.append(name)
            for dependency in sorted(graph[name]):
                walk(dependency)
            stack.pop()
            visited.add(name)

    for name in graph:
        walk(name)


@dataclass(frozen=True)
class Module:
    object_name: str
    exports: dict[str, str]
    imports: dict[str, tuple[str, str]]  # symbol -> (provider object, ABI)


@dataclass(frozen=True)
class Plan:
    modules: tuple[Module, ...]
    providers: dict[str, tuple[str, str]]  # symbol -> (provider object, ABI)
    dependencies: dict[str, set[str]]


def validate_plan(plan: object) -> Plan:
    """Validate (and snapshot) the compiler coordinator's typed input contract."""
    _require(isinstance(plan, dict) and set(plan) == {"schema", "target", "modules"}
             and plan["schema"] == PLAN_SCHEMA and plan["target"] == TARGET,
             "unknown runtime plan schema or target")
    raw_modules = plan["modules"]
    _require(isinstance(raw_modules, list) and 0 < len(raw_modules) <= MAX_MODULES,
             f"expected 1 to {MAX_MODULES} runtime modules")
    modules, names, providers = [], set(), {}
    for raw in raw_modules:
        _require(isinstance(raw, dict) and set(raw) == {"object", "exports", "imports"},
                 "malformed module record")
        name, raw_exports, raw_imports = raw["object"], raw["exports"], raw["imports"]
        _require(isinstance(name, str) and _OBJECT.fullmatch(name) and name not in names,
                 f"invalid or duplicate object basename: {name!r}")
        _require(isinstance(raw_exports, dict) and 0 < len(raw_exports) <= MAX_SYMBOLS_PER_ROLE
                 and isinstance(raw_imports, dict) and len(raw_imports) <= MAX_SYMBOLS_PER_ROLE,
                 f"{name}: malformed exports or imports")
        exports, imports = {}, {}
        for symbol, abi in raw_exports.items():
            _require(_external_symbol(symbol) and _signature(abi),
                     f"{name}: forbidden export or unsupported ABI: {symbol!r}")
            _require(symbol not in providers, f"duplicate export: {symbol}")
            providers[symbol] = (name, abi)
            exports[symbol] = abi
        for symbol, binding in raw_imports.items():
            _require(_external_symbol(symbol) and isinstance(binding, dict)
                     and set(binding) == {"provider", "abi"} and _signature(binding["abi"])
                     and isinstance(binding["provider"], str) and _OBJECT.fullmatch(binding["provider"]),
                     f"{name}: invalid import provider or ABI: {symbol!r}")
            imports[symbol] = (binding["provider"], binding["abi"])
        names.add(name)
        modules.append(Module(name, exports, imports))

    graph = {module.object_name: set() for module in modules}
    for module in modules:
        for symbol, (provider, abi) in module.imports.items():
            edge = f"{module.object_name} -> {provider}:{symbol}"
            _require(symbol in providers, f"unresolved declared import: {edge}")
            _require(providers[symbol][0] == provider, f"wrong declared provider: {edge}")
            _require(providers[symbol][1] == abi, f"ABI mismatch: {edge}")
            graph[module.object_name].add(provider)
    _acyclic(graph)
    return Plan(tuple(modules), providers, graph)


@dataclass(frozen=True)
class Section:
    name: str
    kind: int
    flags: int
    offset: int
    size: int
    link: int
    info: int
    alignment: int
    stride: int


@dataclass(frozen=True)
class Symbol:
    name: str
    section: int
    binding: int
    kind: int


def _ascii(raw: bytes) -> str:
    try:
        return raw.decode("ascii")
    except UnicodeError as exc:
        raise Reject("non-ASCII object/archive name") from exc


def _string(table: bytes, offset: int) -> str:
    _require(offset < len(table), "ELF string offset out of range")
    end = table.find(b"\0", offset, offset + 1024)
    _require(end >= 0, "unterminated or oversized ELF name")
    return _ascii(table[offset:end])


def _table(data: bytes, offset: int, size: int) -> bytes:
    raw = data[offset:offset + size]
    _require(raw.startswith(b"\0") and raw.endswith(b"\0"), "invalid ELF string table")
    return raw


def _allowed_section(s: Section) -> bool:
    # Whitelist complete section classes: application init/fini, TLS, writable
    # state, linker directives, executable stacks, LTO and COMDAT are excluded.
    kind_flags = (s.kind, s.flags)
    plain = s.link == s.info == s.stride == 0
    if s.name == ".text":
        return kind_flags == (1, 6) and s.size > 0 and plain
    if s.name == ".eh_frame":
        return kind_flags in ((1, 2), (0x70000001, 2)) and s.size > 0 and plain
    if s.name in (".data", ".bss", ".note.GNU-stack"):
        expected = {".data": (1, 3), ".bss": (8, 3), ".note.GNU-stack": (1, 0)}
        return kind_flags == expected[s.name] and s.size == 0 and plain
    if s.name == ".symtab":
        return kind_flags == (2, 0)  # structure and links checked with symbols
    if s.name in (".strtab", ".shstrtab"):
        return kind_flags == (3, 0) and plain
    if s.name == ".comment":
        return s.kind == 1 and (s.flags, s.stride) in ((0, 0), (0x30, 1)) and s.link == s.info == 0
    if s.name == ".llvm_addrsig":
        return kind_flags == (0x6FFF4C03, 0x80000000) and s.size == s.info == s.stride == 0
    if s.name.startswith(".debug_"):
        return s.kind == 1 and (s.flags, s.stride) in ((0, 0), (0x30, 1)) and s.link == s.info == 0
    if s.name in (".rela.text", ".rela.eh_frame") or s.name.startswith(".rela.debug_"):
        return kind_flags == (4, 0x40)  # structure and links checked with relocations
    return False


def _sections(data: bytes) -> list[Section]:
    _require(isinstance(data, bytes) and 64 <= len(data) <= MAX_OBJECT
             and data[:7] == b"\x7fELF\x02\x01\x01" and data[7] in (0, 3)
             and data[8:16] == b"\0" * 8, "expected bounded Linux/SysV little-endian ELF64")
    typ, machine, version, entry, phoff, shoff, flags, hsize, phsize, phnum, shsize, shnum, strings = (
        _ELF_HEADER.unpack_from(data, 16))
    _require((typ, machine, version, entry, phoff, flags, hsize, phsize, phnum, shsize) ==
             (1, 62, 1, 0, 0, 0, 64, 0, 0, 64),
             "expected x86-64 relocatable object with no entrypoint or program headers")
    _require(0 < strings < shnum <= 128 and shoff % 8 == 0 and 64 <= shoff <= len(data) - shnum * shsize,
             "invalid ELF section table")
    rows = list(_ELF_SECTION.iter_unpack(data[shoff:shoff + shnum * shsize]))
    _require(not any(rows[0]), "invalid ELF null section")
    occupied = [(0, 64), (shoff, shoff + shnum * shsize)]
    for _, kind, _, addr, offset, size, link, _, align, _ in rows[1:]:
        _require(addr == 0 and 64 <= offset <= len(data) and link < shnum
                 and (not align or align & (align - 1) == 0)
                 and (kind == 8 or size <= len(data) - offset), "invalid ELF section range or attributes")
        if kind != 8 and size:
            occupied.append((offset, offset + size))
    occupied.sort()
    _require(all(left[1] <= right[0] for left, right in zip(occupied, occupied[1:])),
             "overlapping ELF sections/headers")

    names_row = rows[strings]
    _require(names_row[1] == 3, "invalid ELF section name table")
    names = _table(data, names_row[4], names_row[5])
    sections = [Section(_string(names, n), k, f, o, s, l, i, a, e)
                for n, k, f, _, o, s, l, i, a, e in rows]
    _require(len({s.name for s in sections}) == len(sections), "duplicate ELF section name")
    for section in sections[1:]:
        _require(_allowed_section(section), f"forbidden or unsupported ELF section: {section.name!r}")
    _require(sections[strings].name in (".strtab", ".shstrtab"), "unexpected ELF section-name table")
    _require({".text", ".symtab", ".note.GNU-stack"}.issubset({s.name for s in sections}),
             "missing code, symbol table or non-executable stack note")
    return sections


def _symbols(data: bytes, sections: list[Section]):
    index = next(i for i, s in enumerate(sections) if s.name == ".symtab")
    table = sections[index]
    count = table.size // _ELF_SYMBOL.size
    _require(table.stride == _ELF_SYMBOL.size and table.size % _ELF_SYMBOL.size == 0
             and 0 < table.info < count <= 512 and sections[table.link].name == ".strtab",
             "invalid ELF symbol table")
    strings = sections[table.link]
    names = _table(data, strings.offset, strings.size)
    symbols, exports, imports, intervals = [], set(), set(), []
    for i, record in enumerate(_ELF_SYMBOL.iter_unpack(data[table.offset:table.offset + table.size])):
        raw, info, visibility, section, value, size = record
        name = _string(names, raw)
        binding, kind = info >> 4, info & 15
        symbols.append(Symbol(name, section, binding, kind))
        _require(visibility == 0 and (binding == 0) == (i < table.info),
                 "non-default ELF visibility or invalid local symbol boundary")
        if i == 0:
            _require(not any(record), "invalid ELF null symbol")
        elif binding == 0:
            _require(size == value == 0 and (
                (kind == 3 and not name and 0 < section < len(sections)) or
                (kind == 4 and bool(name) and section == 0xFFF1)),
                f"unexpected ELF local non-metadata symbol: {name!r}")
        else:
            _require(binding == 1 and _external_symbol(name), f"forbidden ELF global symbol: {name!r}")
            _require(name not in exports and name not in imports, f"duplicate ELF symbol: {name}")
            if section == 0:
                _require(kind in (0, 2) and value == size == 0, f"non-function ELF import: {name}")
                imports.add(name)
            else:
                _require(kind == 2 and section < len(sections) and sections[section].name == ".text"
                         and 0 < size <= sections[section].size - value, f"non-function ELF export: {name}")
                intervals.append((value, value + size))
                exports.add(name)
    intervals.sort()
    _require(all(left[1] <= right[0] for left, right in zip(intervals, intervals[1:])),
             "overlapping ELF export spans")
    return index, symbols, exports, imports, intervals


def _relocated_imports(data: bytes, sections: list[Section], symidx: int, symbols: list[Symbol],
                       intervals: list[tuple[int, int]]) -> set[str]:
    referenced = set()
    for rel in sections:
        if rel.name == ".llvm_addrsig":
            _require(rel.link in (0, symidx), "invalid LLVM address-significance symbol table")
        if rel.kind != 4:
            continue
        _require(rel.stride == _ELF_RELA.size and 0 < rel.size <= _ELF_RELA.size * 2048
                 and rel.size % _ELF_RELA.size == 0 and rel.link == symidx
                 and 0 < rel.info < len(sections), "invalid ELF relocation table")
        target = sections[rel.info]
        _require(rel.name == ".rela" + target.name, "ELF relocation section has the wrong target")
        ranges = []
        for offset, info, addend in _ELF_RELA.iter_unpack(data[rel.offset:rel.offset + rel.size]):
            symbol_index, kind = info >> 32, info & 0xFFFF_FFFF
            width = {1: 8, 2: 4, 4: 4, 10: 4, 11: 4}.get(kind, 0)
            _require(0 < symbol_index < len(symbols) and width and offset + width <= target.size,
                     "unsupported or out-of-range ELF relocation")
            ranges.append((offset, offset + width))
            symbol = symbols[symbol_index]
            if target.name == ".text":
                # R_X86_64_PC32 / PLT32 for rel32 call/jump is the sole
                # imported-code or intra-module export-call shape; this is not
                # a full x86 disassembler.
                is_import = symbol.section == 0
                is_intra_export = symbol.section == rel.info and symbol.kind == 2
                _require(symbol.binding == 1 and (is_import or is_intra_export) and kind in (2, 4)
                         and addend == -4 and any(start < offset and offset + width <= end
                                                 for start, end in intervals)
                         and data[target.offset + offset - 1] in (0xE8, 0xE9),
                         "unexpected ELF code relocation: need a direct function import or intra-module export")
                if is_import:
                    referenced.add(symbol.name)
            elif target.name == ".eh_frame":
                _require(symbol.binding == 0 and symbol.kind == 3 and kind == 2
                         and sections[symbol.section].name == ".text"
                         and 0 <= addend < sections[symbol.section].size,
                         "unexpected ELF unwind reference")
            else:
                _require(target.name.startswith(".debug_") and symbol.binding == 0
                         and symbol.kind == 3 and kind in (1, 2, 10, 11),
                         "ELF debug reference must point to a local section")
        ranges.sort()
        _require(all(left[1] <= right[0] for left, right in zip(ranges, ranges[1:])),
                 "overlapping ELF relocations")
    return referenced


def elf_symbols(data: bytes) -> tuple[set[str], set[str]]:
    """Check the closed ELF profile and return its actual exports and imports."""
    sections = _sections(data)
    symidx, symbols, exports, imports, intervals = _symbols(data, sections)
    _require(_relocated_imports(data, sections, symidx, symbols, intervals) == imports,
             "ELF undefined symbols must exactly match direct code relocations")
    return exports, imports


def _check_objects(plan: Plan, objects: Mapping[str, bytes]) -> dict[str, set[str]]:
    _require(set(objects) == set(plan.dependencies), "object set differs from plan")
    _require(all(isinstance(data, bytes) for data in objects.values()), "object content must be bytes")
    _require(sum(map(len, objects.values())) <= MAX_ARCHIVE, "runtime object set is too large")
    actual_graph = {}
    actual_providers = {}
    actual_imports = {}
    for module in plan.modules:
        name = module.object_name
        try:
            exports, imports = elf_symbols(objects[name])
        except Reject as exc:
            raise Reject(f"{name}: {exc}") from exc
        for symbol in sorted(exports):
            _require(symbol not in actual_providers, f"duplicate actual ELF export: {symbol}")
            actual_providers[symbol] = name
        actual_imports[name] = imports
    for name, imports in actual_imports.items():
        missing = imports - actual_providers.keys()
        _require(not missing, f"{name}: unresolved actual ELF imports: {sorted(missing)}")
        actual_graph[name] = {actual_providers[symbol] for symbol in imports}
    _acyclic(actual_graph)

    for module in plan.modules:
        name = module.object_name
        exports = {symbol for symbol, owner in actual_providers.items() if owner == name}
        imports = actual_imports[name]
        _require(exports == module.exports.keys(),
                 f"{name}: exports differ: actual {sorted(exports)} vs declared {sorted(module.exports)}")
        _require(imports == module.imports.keys(),
                 f"{name}: imports differ: actual {sorted(imports)} vs declared {sorted(module.imports)}")
        for symbol, (provider, _) in module.imports.items():
            _require(actual_providers[symbol] == provider, f"{name}: actual provider differs for {symbol}")
    _require(actual_graph == plan.dependencies, "actual dependency graph differs from plan")
    return actual_graph


def check_objects(plan: object, objects: Mapping[str, bytes]) -> dict[str, set[str]]:
    """Admit all object bytes without writing or creating an archive."""
    return _check_objects(validate_plan(plan), objects)


def _ar_header(name: str, mode: bytes, size: int) -> bytes:
    return _AR_HEADER.pack(name.encode("ascii").ljust(16), b"0".ljust(12), b"0".ljust(6),
                           b"0".ljust(6), mode.ljust(8), str(size).encode("ascii").ljust(10), b"`\n")


def _archive_bytes(plan: Plan, objects: Mapping[str, bytes]) -> bytes:
    # GNU regular short-name archive with the 32-bit big-endian '/' index.
    # No subprocess or implicit archiver search. Index entries group by module
    # order, with symbols sorted lexically within a module.
    by_member = [(module.object_name, sorted(module.exports)) for module in plan.modules]
    strings = b"".join(symbol.encode("ascii") + b"\0" for _, symbols in by_member for symbol in symbols)
    n = len(plan.providers)
    index_size = 4 + 4 * n + len(strings)
    if index_size % 2:
        strings += b"\0"  # GNU index pads its string table inside the record
        index_size += 1
    pos = len(_AR_MAGIC) + _AR_HEADER.size + index_size
    offsets, members = [], []
    for name, symbols in by_member:
        body = objects[name]
        offsets.extend([pos] * len(symbols))
        member = _ar_header(name + "/", b"644", len(body)) + body + (b"\n" if len(body) % 2 else b"")
        members.append(member)
        pos += len(member)
    _require(pos <= MAX_ARCHIVE, "runtime archive is too large")
    index = struct.pack(f">{n + 1}I", n, *offsets) + strings
    return _AR_MAGIC + _ar_header("/", b"0", len(index)) + index + b"".join(members)


def _check_archive(data: bytes, objects: Mapping[str, bytes], plan: Plan) -> None:
    _require(data.startswith(_AR_MAGIC) and len(data) <= MAX_ARCHIVE,
             "need a bounded GNU regular static archive")
    pos, index, offsets_by_member = len(_AR_MAGIC), {}, {}
    while pos < len(data):
        _require(pos + _AR_HEADER.size <= len(data), "truncated archive member header")
        name, mtime, uid, gid, mode, size, trailer = _AR_HEADER.unpack_from(data, pos)
        name = _ascii(name.rstrip(b" "))
        _require(trailer == b"`\n" and mtime == b"0".ljust(12) and uid == gid == b"0".ljust(6)
                 and size.rstrip(b" ").isdigit(), "non-deterministic or invalid GNU archive header")
        start = pos + _AR_HEADER.size
        end = start + int(size)
        _require(start <= end <= len(data), "archive member out of range")
        body = data[start:end]
        if pos == len(_AR_MAGIC):
            n = len(plan.providers)
            _require(name == "/" and mode == b"0".ljust(8) and len(body) >= 4 + n * 4
                     and struct.unpack_from(">I", body)[0] == n, "invalid GNU archive symbol index")
            offsets = struct.unpack_from(f">{n}I", body, 4)
            names = body[4 + n * 4:].split(b"\0")
            _require(len(names) in (n + 1, n + 2) and all(x == b"" for x in names[n:]),
                     "invalid GNU archive index names")
            index = dict(zip((_ascii(x) for x in names[:n]), offsets))
            _require(index.keys() == plan.providers.keys(), "GNU archive index symbols differ from plan")
        else:
            _require(name.endswith("/") and mode == b"644".ljust(8), "invalid GNU archive member form")
            member = name[:-1]
            _require(member not in offsets_by_member and member in objects and body == objects[member],
                     "unexpected, duplicate or changed archive member")
            offsets_by_member[member] = pos
        if end % 2:
            _require(data[end:end + 1] == b"\n", "invalid GNU archive member pad")
        pos = end + end % 2
    _require(pos == len(data) and tuple(offsets_by_member) == tuple(m.object_name for m in plan.modules),
             "archive member order or set differs from plan")
    _require(all(index[symbol] == offsets_by_member[owner] for symbol, (owner, _) in plan.providers.items()),
             "GNU archive symbol index routes to the wrong member")


def check_archive(data: bytes, objects: Mapping[str, bytes], plan: object) -> None:
    """Check archive bytes against previously admitted object snapshots."""
    _check_archive(data, objects, validate_plan(plan))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _normalized_plan(plan: Plan) -> bytes:
    return json.dumps({"schema": PLAN_SCHEMA, "target": TARGET, "modules": [
        {"object": m.object_name, "exports": m.exports,
         "imports": {s: {"provider": owner, "abi": abi} for s, (owner, abi) in m.imports.items()}}
        for m in plan.modules]}, sort_keys=True, separators=(",", ":")).encode("ascii")


def _destination(path: Path | str, suffix: str) -> Path:
    _require(sys.platform == "linux" and platform.machine() == "x86_64",
             "runtime library publication is limited to Linux x86-64")
    output = Path(path)
    _require(output.suffix == suffix, f"output must have the {suffix} suffix")
    _require(not (output.exists() or output.is_symlink()), f"output already exists: {output.name}")
    return output


def _receipt(plan: Plan, objects: Mapping[str, bytes], graph: Mapping[str, set[str]]) -> dict:
    return {"schema": REPORT_SCHEMA, "target": TARGET, "plan_sha256": _sha(_normalized_plan(plan)),
            "objects": [{"object": name, "sha256": _sha(objects[name]),
                         "dependencies": sorted(graph[name])} for name in graph]}


def _publish(payload: bytes, output: Path, limit: int, verify, receipt: dict, digest_key: str) -> dict:
    # Do not expose a candidate until all checks pass. link(2) is atomic and
    # fails if any entry appeared at the destination since the preliminary check.
    with tempfile.TemporaryDirectory(prefix=".r2f-stage-", dir=output.parent) as stage:
        candidate = Path(stage) / "candidate"
        with candidate.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        staged = read_regular(candidate, limit)
        verify(staged)
        receipt[digest_key] = _sha(staged)
        try:
            os.link(candidate, output, follow_symlinks=False)
        except FileExistsError as exc:
            raise Reject(f"output already exists: {output.name}") from exc
    return receipt


def publish_archive(plan: object, objects: Mapping[str, bytes], output_path: Path | str) -> dict:
    """Admit snapshots, verify a private staging file, then publish a fresh archive.

    Publication never replaces an existing destination. The returned receipt is
    deterministic, not a signature or provenance attestation.
    """
    output = _destination(output_path, ".a")
    objects = dict(objects)
    validated = validate_plan(plan)
    graph = _check_objects(validated, objects)
    archive = _archive_bytes(validated, objects)
    return _publish(archive, output, MAX_ARCHIVE, lambda staged: _check_archive(staged, objects, validated),
                    _receipt(validated, objects, graph), "archive_sha256")


def publish_object(plan: object, objects: Mapping[str, bytes], output_path: Path | str) -> dict:
    """Publish a verified, self-contained single module at a fresh .o path."""
    output = _destination(output_path, ".o")
    objects = dict(objects)
    validated = validate_plan(plan)
    _require(len(validated.modules) == 1 and not validated.modules[0].imports,
             "standalone object publication needs one self-contained module")
    graph = _check_objects(validated, objects)
    payload = objects[validated.modules[0].object_name]

    def verify(staged: bytes) -> None:
        _require(staged == payload, "staged standalone object changed after admission")

    return _publish(payload, output, MAX_OBJECT, verify, _receipt(validated, objects, graph), "object_sha256")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True, help="compiler-owned ABI/dependency plan JSON")
    parser.add_argument("--objects", type=Path, required=True, help="private directory containing planned objects")
    parser.add_argument("--output", type=Path, required=True, help="fresh destination .a or standalone .o (parent must exist)")
    args = parser.parse_args(argv)
    try:
        plan = read_json(args.plan)
        modules = validate_plan(plan).modules  # reject bad paths/edges before opening any candidate
        objects = {module.object_name: read_regular(args.objects / module.object_name, MAX_OBJECT)
                   for module in modules}
        publish = publish_object if args.output.suffix == ".o" else publish_archive
        report = publish(plan, objects, args.output)
    except (OSError, Reject) as exc:
        print(f"runtime library admission refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
