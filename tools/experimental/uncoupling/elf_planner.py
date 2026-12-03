"""Linux x86-64 GNU/PIE planner; caller authenticates and privately stages inputs."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
from typing import Literal, Mapping, Sequence

MAX_BYTES = 256 << 20
MAX_INPUTS = 256
LOADER = "/lib64/ld-linux-x86-64.so.2"
START = ("Scrt1.o", "crti.o", "crtbeginS.o")
ENGINE = ("freak_llvm_runtime.o", "freak_runtime.o")
END = ("crtendS.o", "crtn.o")
GROUP = ("libm.so.6", "--as-needed", "libmvec.so.1", "--no-as-needed",
         "libdl.a", "libgcc.a", "--as-needed", "libgcc_s.so.1", "--no-as-needed",
         "libc.so.6", "libc_nonshared.a", "--as-needed", "ld-linux-x86-64.so.2",
         "--no-as-needed")
RUNTIME_ROLES = ("ld.lld", *START, *ENGINE, *(x for x in GROUP if not x.startswith("-")), *END)
SYSTEM_NEEDED = frozenset({"libm.so.6", "libmvec.so.1", "libgcc_s.so.1", "libc.so.6",
                            "ld-linux-x86-64.so.2"})
LIBNAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*\.so(?:\.[0-9]+)*\Z")
DIGEST = re.compile(r"[a-f0-9]{64}\Z")


class AdmissionError(ValueError):
    """Not in the supported link policy."""


def require(ok, reason):
    if not ok:
        raise AdmissionError(reason)


def _path(path):
    raw = os.fspath(path)
    require(isinstance(raw, str) and raw.startswith("/") and not raw.startswith("//")
            and os.path.normpath(raw) == raw and not any(ord(c) < 32 or ord(c) == 127 for c in raw),
            "expected a normalized, absolute staged path")
    return raw


@dataclass(frozen=True)
class Binding:
    path: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Input:
    kind: Literal["object", "static", "shared"]
    binding: Binding
    soname: str | None = None
    needed: tuple[str, ...] = ()


def _read(path):
    path = _path(path)
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        before = os.fstat(f.fileno())
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                and 0 < before.st_size <= MAX_BYTES, f"invalid staged regular file: {path}")
        data = f.read(before.st_size + 1)
        after = os.fstat(f.fileno())
    require(len(data) == before.st_size and
            (before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
            (after.st_size, after.st_mtime_ns, after.st_ctime_ns), f"staged file changed: {path}")
    return data, Binding(path, len(data), hashlib.sha256(data).hexdigest())


def bind(path):
    return _read(path)[1]


def _bounds(data, offset, size):
    require(0 <= offset <= len(data) and 0 <= size <= len(data) - offset,
            "ELF/archive range outside file")


def _region(data, offset, size):
    _bounds(data, offset, size)
    return data[offset:offset + size]


def _elf(data, expected):
    require(len(data) >= 64 and data[:7] == b"\x7fELF\x02\x01\x01" and
            data[7] in (0, 3) and data[8:16] == b"\0" * 8,
            "expected Linux/SysV ELF64 little-endian")
    h = struct.unpack_from("<HHIQQQIHHHHHH", data, 16)
    require(h[:3] == (expected, 62, 1) and h[6:8] == (0, 64),
            "unexpected ELF type, AMD64 machine, flags or header size")
    return h


def _cstring(table, offset):
    require(offset < len(table), "string offset outside ELF table")
    end = table.find(b"\0", offset, offset + 1024)
    require(end >= 0, "unterminated or oversized ELF string")
    return table[offset:end]


def _relocatable(data):
    _, _, _, entry, phoff, shoff, _, _, phentsz, phnum, shentsz, shnum, shnames = _elf(data, 1)
    require(not (entry or phoff or phentsz or phnum) and shoff >= 64
            and shentsz == 64 and 0 < shnames < shnum <= 8192,
            "unsupported relocatable headers")
    sections = list(struct.iter_unpack("<IIQQQQIIQQ", _region(data, shoff, shnum * 64)))
    require(not any(sections[0]) and sections[shnames][1] == 3, "missing ELF section names")
    strings = _region(data, sections[shnames][4], sections[shnames][5])
    for name, kind, flags, _, offset, size, link, info, align, ent in sections[1:]:
        sec = _cstring(strings, name)
        require(not sec.startswith((b".gnu.lto_", b".llvm.lto", b".llvm.linker.options",
                                     b".deplibs", b".llvm.dependent-libraries")) and
                kind not in (0x6fff4c01, 0x6fff4c04, 0x6fff4c05, 0x6fff4c06, 0x6fff4c07),
                "LTO, ELF partitions and implicit linker directives unsupported")
        require(sec != b".note.GNU-stack" or not flags & 4, "executable stack unsupported")
        require(link < shnum and (align == 0 or align & (align - 1) == 0),
                "invalid ELF section link or alignment")
        if kind != 8:  # NOBITS occupies no file bytes
            _bounds(data, offset, size)
        if kind in (4, 9):
            require(kind == 4 and ent == 24 and size % ent == 0 and 0 < info < shnum
                    and sections[link][1] == 2, "unsupported relocations or invalid relocation table")


def _archive(data):
    require(data.startswith(b"!<arch>\n"), "need a regular static archive (not thin)")
    pos, count, indexed = 8, 0, False
    longnames = None
    member_offsets = set()
    symbol_offsets = []
    while pos < len(data):
        at = pos
        head = _region(data, pos, 60)
        require(head[58:60] == b"`\n", "invalid static archive member header")
        size = head[48:58].rstrip(b" ")
        require(size.isdigit(),
                "invalid static archive member size")
        size = int(size)
        pos += 60
        body = _region(data, pos, size)
        pos += size
        if size % 2:
            require(_region(data, pos, 1) == b"\n", "invalid archive padding")
            pos += 1
        name = head[:16].rstrip(b" ")
        if name == b"/":
            require(not indexed and at == 8 and size >= 4, "invalid GNU symbol index")
            indexed = True
            n = int.from_bytes(body[:4], "big")
            require(n <= 1_000_000, "too many archive symbols")
            table = _region(body, 4, n * 4)
            names = body[4 + n * 4:]
            require(names.count(b"\0") in (n, n + 1) and (not names or names.endswith(b"\0")),
                    "invalid GNU archive symbol names")
            symbol_offsets = [x[0] for x in struct.iter_unpack(">I", table)]
            continue
        if name == b"//":
            require(indexed and longnames is None and not count and size > 0, "invalid GNU name table")
            longnames = body
            continue
        require(indexed, "static archive must have a GNU symbol index")
        if name.startswith(b"/") and name[1:].isdigit():
            require(longnames is not None, "missing GNU name table")
            i = int(name[1:])
            require(i < len(longnames) and (i == 0 or longnames[i-1:i] == b"\n"),
                    "invalid archive long-name index")
            end = longnames.find(b"/\n", i)
            require(end > i, "unterminated archive long name")
            name = longnames[i:end] + b"/"
        require(re.fullmatch(rb"[A-Za-z0-9_.+-]+/", name) and not name.startswith(b"#1/"),
                "unsupported archive member name")
        _relocatable(body)
        member_offsets.add(at)
        count += 1
        require(count <= 8192, "too many archive members")
    require(indexed and count > 0 and set(symbol_offsets) <= member_offsets,
            "empty archive or invalid symbol offset")


def _dynamic(data, *, pie=False):
    _, _, _, entry, phoff, shoff, _, _, phentsz, phnum, shentsz, shnum, _ = _elf(data, 3)
    require(phoff >= 64 and phentsz == 56 and 0 < phnum <= 256, "unsupported ELF program headers")
    programs = list(struct.iter_unpack("<IIQQQQQQ", _region(data, phoff, phnum * 56)))
    dynamic = []
    interp = []
    loads = []
    stacks = []
    relro = False
    for kind, flags, off, addr, _, filesz, memsz, _ in programs:
        _bounds(data, off, filesz)
        if kind == 1:
            require(filesz <= memsz and flags & 3 != 3, "invalid or writable/executable load segment")
            loads.append((off, addr, filesz, memsz, flags))
        elif kind == 2:
            dynamic.append((off, addr, filesz))
        elif kind == 3:
            interp.append(_region(data, off, filesz))
        elif kind == 0x6474e551:
            stacks.append(flags)
        elif kind == 0x6474e552:
            relro = True
    require(len(dynamic) == 1 and len(stacks) == 1 and not stacks[0] & 1,
            "need dynamic ELF with a non-executable GNU stack")
    require(interp == ([LOADER.encode() + b"\0"] if pie else []), "unexpected ELF interpreter")
    require((entry == 0 and not pie) or (pie and relro and any(
        flags & 1 and addr <= entry < addr + filesz for _, addr, filesz, _, flags in loads)),
        "unexpected entry point or missing PIE RELRO")

    def mapped(address, size):
        matches = [offset + address - base for offset, base, n, _, _ in loads
                   if base <= address and address + size <= base + n]
        require(len(matches) == 1, "dynamic data does not map to a unique ELF load segment")
        return matches[0]

    off, addr, size = dynamic[0]
    require(size > 0 and size % 16 == 0 and mapped(addr, size) == off,
            "invalid dynamic table range")
    tags = {}
    terminated = False
    for tag, value in struct.iter_unpack("<qQ", _region(data, off, size)):
        if tag == 0:
            terminated = True
            break
        tags.setdefault(tag, []).append(value)
    require(terminated and not set(tags).intersection({15, 22, 0x6ffffefa, 0x6ffffefb,
            0x6ffffefc, 0x7ffffffd, 0x7fffffff}),
            "legacy rpath, text relocations, or dynamic filter/audit controls unsupported")

    def one(tag, missing=None):
        values = tags.get(tag, [])
        require(len(values) <= 1, "duplicate ELF dynamic singleton")
        return values[0] if values else missing

    flags = one(30, 0)
    flags1 = one(0x6ffffffb, 0)
    require(not flags & 4 and (flags1 & ~0x08000001) == 0
            and bool(flags1 & 0x08000000) == pie
            and (not pie or flags1 & 1 or flags & 8 or 24 in tags),
            "unsupported ELF dynamic flags or missing PIE immediate binding")
    address, length = one(5), one(10)
    require(address is not None and length is not None and length > 0, "no dynamic string table")
    stroff = mapped(address, length)
    strings = _region(data, stroff, length)
    if not pie:
        require(shoff >= 64 and shentsz == 64 and 0 < shnum <= 8192,
                "shared input needs ordinary section headers")
        sections = list(struct.iter_unpack("<IIQQQQIIQQ", _region(data, shoff, shnum * 64)))
        dynsections = [s for s in sections if s[1] == 6]
        dynsyms = [s for s in sections if s[1] == 11]
        require(len(dynsections) == len(dynsyms) == 1, "shared input needs one dynamic and symbol section")
        section = dynsections[0]
        link = section[6]
        require(section[4:6] == (off, size) and section[9] == 16 and
                0 < link < shnum and sections[link][1] == 3 and
                sections[link][4:6] == (stroff, length) and dynsyms[0][6] == link,
                "inconsistent shared dynamic section and segment")

    def decode(i):
        try:
            return _cstring(strings, i).decode("ascii")
        except UnicodeDecodeError as err:
            raise AdmissionError("non-ASCII dynamic name") from err

    needed = tuple(decode(i) for i in tags.get(1, []))
    require(len(needed) == len(set(needed)) and all(LIBNAME.fullmatch(n) for n in needed),
            "invalid or duplicate shared dependency")
    soname_i, runpath_i = one(14), one(29)
    soname = None if soname_i is None else decode(soname_i)
    runpath = None if runpath_i is None else decode(runpath_i)
    if pie:
        require(soname is None, "executable has a SONAME")
    else:
        require(soname is not None and LIBNAME.fullmatch(soname) and runpath is None and
                set(needed) <= SYSTEM_NEEDED, "unsupported shared dependency, runpath, or SONAME")
    return soname, needed, runpath


def inspect_relocatable(path):
    data, binding = _read(path)
    _relocatable(data)
    return Input("object", binding)


def inspect_native(path, kind):
    require(kind in ("static", "shared"), "native input must be explicitly static or shared")
    data, binding = _read(path)
    if kind == "static":
        _archive(data)
        return Input(kind, binding)
    soname, needed, _ = _dynamic(data)
    require(Path(binding.path).name == soname and soname not in RUNTIME_ROLES,
            "shared input basename must match its SONAME and not shadow a runtime role")
    return Input(kind, binding, soname, needed)


@dataclass(frozen=True)
class LinkPlan:
    argv: tuple[str, ...]
    bindings: tuple[Binding, ...]
    needed_shared: tuple[str, ...]
    output: str
    runtime_pack_id: str

    def verify(self):
        for expected in self.bindings:
            require(bind(expected.path) == expected, f"link input changed: {expected.path}")

    def verify_output(self):
        data, artifact = _read(self.output)
        _, needed, runpath = _dynamic(data, pie=True)
        require({"libc.so.6", *self.needed_shared} <= set(needed) <= SYSTEM_NEEDED.union(self.needed_shared),
                "unexpected or missing executable dependencies")
        require(runpath == ("$ORIGIN" if self.needed_shared else None),
                "unexpected executable runpath")
        return artifact


def build_plan(inputs: Sequence[Input], runtime: Mapping[str, Binding], *, runtime_pack_id: str, output):
    output = _path(output)
    require(isinstance(runtime_pack_id, str) and 0 < len(runtime_pack_id) <= 512,
            "missing authenticated pack identifier")
    require(set(runtime) == set(RUNTIME_ROLES), "runtime roles do not match Linux x86-64 GNU profile")
    require(0 < len(inputs) <= MAX_INPUTS and inputs[0].kind == "object" and
            all(x.kind in ("object", "static", "shared") for x in inputs),
            "need a leading compiler relocatable and only supported link inputs")
    require(sum(x.binding.size for x in inputs) <= MAX_BYTES, "combined link input size exceeds policy")
    shared = [x for x in inputs if x.kind == "shared"]
    require(len({x.soname for x in shared}) == len(shared), "duplicate shared SONAME")
    runtime_bindings = tuple(runtime[x] for x in RUNTIME_ROLES)
    runtime_paths = {b.path for b in runtime_bindings}
    require(len(runtime_paths) == len(runtime_bindings) and output not in runtime_paths,
            "runtime link path collision")
    admitted = {}
    for x in inputs:
        path = x.binding.path
        require(path not in runtime_paths and path != output, "link path collision")
        require(path not in admitted or (x.kind == "static" and admitted[path] == x),
                "only an identical explicit static archive may repeat")
        admitted[path] = x
    all_bindings = runtime_bindings + tuple(x.binding for x in admitted.values())
    require(all(_path(b.path) and DIGEST.fullmatch(b.sha256) and 0 < b.size <= MAX_BYTES
                for b in all_bindings), "invalid content binding")
    # Re-admit staged bytes; caller-created Input values cannot bypass inspection.
    for x in admitted.values():
        actual = inspect_relocatable(x.binding.path) if x.kind == "object" else inspect_native(x.binding.path, x.kind)
        require(actual == x, f"link input inspection changed: {x.binding.path}")
    require(all(Path(x.binding.path).parent == Path(output).parent for x in shared),
            "shared inputs must be staged beside the executable for $ORIGIN")
    paths_for = lambda names: [runtime[x].path if x in runtime else x for x in names]
    # Preserve caller order, injecting only the fixed engine after the leading object as in Phase 1.
    argv = [runtime["ld.lld"].path, "-m", "elf_x86_64", "-pie", "-e", "_start",
            "--eh-frame-hdr", "--hash-style=gnu", "--build-id=sha1", "-z", "relro",
            "-z", "now", "-z", "noexecstack", "-z", "text", "--no-dependent-libraries",
            "--no-allow-shlib-undefined",
            "--dynamic-linker", LOADER,
            "-o", output, *paths_for(START), inputs[0].binding.path, *paths_for(ENGINE),
            *(x.binding.path for x in inputs[1:])]
    if shared:
        argv.extend(("--enable-new-dtags", "-rpath", "$ORIGIN"))
    argv.extend(("--start-group", *paths_for(GROUP), "--end-group", *paths_for(END)))
    return LinkPlan(tuple(argv), all_bindings, tuple(x.soname for x in shared), output, runtime_pack_id)


def main():
    parser = argparse.ArgumentParser(description="Emit a verified Phase 2 link plan without executing it")
    parser.add_argument("request", type=Path, help="trusted local integration request (JSON)")
    args = parser.parse_args()
    try:
        request = json.loads(args.request.read_text())
        inputs = [inspect_relocatable(x["path"]) if x["kind"] == "object"
                  else inspect_native(x["path"], x["kind"]) for x in request["inputs"]]
        runtime = {role: Binding(**value) for role, value in request["runtime"].items()}
        plan = build_plan(inputs, runtime, runtime_pack_id=request["runtime_pack_id"], output=request["output"])
        plan.verify()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(2, f"planner: {exc}\n")
    print(json.dumps(asdict(plan), indent=2))


if __name__ == "__main__":
    main()
