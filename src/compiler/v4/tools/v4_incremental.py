"""Per-module incremental native objects for V4 multi-module builds.

The V4 compiler reads the joined program in one pass (the module graph
joins every module into one input, COMPILER-PIPELINE.md). What is per
module is the work after type checking and the native object:
`build_v4.py --incremental` asks the compiler for `units=on`, which adds
one `v4-unit-edge` line per module dependency, one `v4-unit-scope` line per
name that got a module scope, one `v4-unit-body` line per emitted body, one
`v4-unit-skipped` line per module it was told to skip and
one `v4-unit-facts` line. This file then

1. keys each module on its own text (with the text of its package's
   hangar.toml, which picks the symbols an import binds), those of every
   module it reaches
   through its imports (transitively), the names the compiler gave a module
   scope in any of them (a module they never import can cause that, by
   declaring the same name) and the build identity (compiler binary, root
   mode, target, panic policy, optimization level, Clang),
2. splits the program's LLVM module into one LLVM module per source module
   (its own bodies, copies of the private helpers and constants they use,
   generic instances as linkonce_odr copies, declarations for the rest),
3. reuses the cached object of every module whose key is unchanged and
   compiles only the others, then links all objects with the runtime.

A cached object is reused only when its key matches and the fresh split
of that module declares and defines the same symbols (its link
interface): a whole-program fact that changes a module's symbols, such as
a new task name another module also declares, recompiles that module even
when no file it reaches changed.

Before the compile, `plan_reuse` predicts from the previous build's manifest
which modules will be reused, and the compiler is told not to lower, borrow
check or emit their bodies (`reuse=<path>`, with that build's `facts=`).
The prediction is only a prediction: after the compile the keys are computed
again from the graph the compiler reported, and every symbol a skipped
module defines or needs is compared with the program just compiled. Any
difference is `Skipped`, and the caller compiles the whole program again.

Unsupported inputs fall back to the whole-program link with a named reason
(`v4-incremental=off reason=...`); they never produce a partial build.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time

# Bump when the split, linkage or key rules change: every cached object of
# an older schema is then a miss (the schema is part of the build identity).
SCHEMA = "freak-v4-incremental-5"
MANIFEST_NAME = "hangar.toml"

# Display length of a module key in the report (the full SHA-256 names the
# cached object; twelve hex digits are enough for a reader to compare runs).
KEY_DISPLAY = 12

UNIT_EDGE = re.compile(r"^v4-unit-edge (\d+) (\d+)\r?$", re.MULTILINE)
# A name the compiler gave a module scope: another module declares it too.
UNIT_SKIPPED = re.compile(r"^v4-unit-skipped (\d+)\r?$", re.MULTILINE)
UNIT_SCOPE = re.compile(r"^v4-unit-scope (\d+) (.+?)\r?$", re.MULTILINE)
UNIT_FACTS = re.compile(r"^v4-unit-facts ([a-z,]*)\r?$", re.MULTILINE)
# The compiler's per-stage diagnostic counts for a build that succeeded.
DIAGNOSTIC_COUNTS = re.compile(r"^v4-diagnostics (.*?)\r?$", re.MULTILINE)
UNIT_BODY = re.compile(r"^v4-unit-body module=(-?\d+) kind=(task|instance|init) symbol=(@.*?)\r?$", re.MULTILINE)
MODULE_ROW = re.compile(r"^v4-module id=(\d+) origin=(\S+) start=(\d+) end=(\d+) path=(.*?)\r?$", re.MULTILINE)
# An LLVM global name: quoted (any bytes, \XX escapes) or a plain identifier.
SYMBOL = re.compile(r'@("(?:[^"\\]|\\.)*"|[-a-zA-Z$._][-a-zA-Z$._0-9]*|\d+)')
# String constants may hold '@'; they are blanked before references are read.
C_STRING = re.compile(r'c"[^"]*"')
LINKAGE_WORDS = {"private", "internal", "linkonce", "linkonce_odr", "weak", "weak_odr", "common",
                 "available_externally", "extern_weak", "external", "appending",
                 "hidden", "protected", "default", "dso_local", "dso_preemptable"}


class Fallback(Exception):
    """The build cannot be split; the caller links the whole program."""


class Skipped(Exception):
    """A module the compiler skipped cannot be reused after all; the caller
    compiles again without skipping any."""


@dataclass
class Module:
    index: int
    origin: str
    start: int
    end: int
    path: Path
    spelling: str            # `path` as the compiler wrote it (forward slashes on Windows)
    text_hash: str = ""
    key: str = ""
    reach: set[int] = field(default_factory=set)
    texts: list[list[str]] = field(default_factory=list)    # (path, text hash) of `reach`
    scopes: list[str] = field(default_factory=list)         # its own and those of `reach`


@dataclass
class Entity:
    kind: str            # header, type, comment, global, declare, define, meta
    text: str
    name: str = ""
    refs: tuple[str, ...] = ()


def parse_units(output: str) -> tuple[list[Module], set[tuple[int, int]], dict[str, tuple[int, str]]]:
    modules = [Module(int(i), origin, int(start), int(end), Path(path), path)
               for i, origin, start, end, path in MODULE_ROW.findall(output)]
    edges = {(int(a), int(b)) for a, b in UNIT_EDGE.findall(output)}
    bodies = {symbol: (int(module), kind) for module, kind, symbol in UNIT_BODY.findall(output)}
    return modules, edges, bodies


def entity_refs(text: str, own: str) -> tuple[str, ...]:
    # The work list consumes references in first-use order. A dict keeps
    # that order without scanning all preceding names on every match.
    found: dict[str, None] = {}
    for match in SYMBOL.finditer(C_STRING.sub("", text)):
        name = match.group(0)
        if name != own:
            found[name] = None
    return tuple(found)


def parse_module(text: str) -> list[Entity]:
    """Top-level entities of the emitted LLVM text, in order.

    The compiler's stdout is text: on Windows every line ends in CRLF, so a
    body's closing brace reads "}\r". Lines are split on either ending."""
    entities: list[Entity] = []
    lines = text.replace("\r\n", "\n").split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("define "):
            start = index
            while index < len(lines) and lines[index] != "}":
                index += 1
            if index >= len(lines):
                raise Fallback("unterminated LLVM definition")
            body = "\n".join(lines[start:index + 1])
            match = SYMBOL.search(line)
            if match is None:
                raise Fallback("LLVM definition without a name")
            entities.append(Entity("define", body, match.group(0), entity_refs(body, match.group(0))))
        elif line.startswith("declare "):
            match = SYMBOL.search(line)
            entities.append(Entity("declare", line, match.group(0) if match else ""))
        elif line.startswith("@"):
            name = SYMBOL.match(line)
            if name is None or " = " not in line:
                raise Fallback("unrecognized LLVM global line")
            entities.append(Entity("global", line, name.group(0), entity_refs(line, name.group(0))))
        elif line.startswith("%") and " = type " in line:
            entities.append(Entity("type", line))
        elif line.startswith(";"):
            entities.append(Entity("comment", line))
        elif line.startswith(("target ", "source_filename")):
            entities.append(Entity("header", line))
        elif line.startswith(("attributes ", "!")):
            if line.startswith("!llvm.dbg.cu"):
                raise Fallback("debug info is not split per module")
            entities.append(Entity("meta", line))
        elif line.strip():
            raise Fallback("unrecognized LLVM line: " + line[:40])
        index += 1
    return entities


def split_params(header: str, name: str) -> tuple[str, str, str]:
    """(words before the name, the parenthesized parameter list, the rest)."""
    at = header.index(name)
    pre = header[len("define "):at].split()
    index = at + len(name)
    if index >= len(header) or header[index] != "(":
        raise Fallback("LLVM definition header without parameters")
    depth = 0
    quoted = False
    end = index
    while end < len(header):
        char = header[end]
        if quoted:
            if char == "\\":
                end += 1
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                break
        end += 1
    if depth != 0:
        raise Fallback("unbalanced LLVM parameter list")
    return " ".join(pre), header[index:end + 1], header[end + 1:]


def define_header(define: Entity) -> str:
    return define.text.split("\n", 1)[0]


def strip_linkage(words: str) -> list[str]:
    return [word for word in words.split() if word not in LINKAGE_WORDS]


def as_declaration(define: Entity) -> str:
    pre, params, _ = split_params(define_header(define), define.name)
    return " ".join(["declare", *strip_linkage(pre), define.name + params])


def with_linkage(define: Entity, linkage: str) -> str:
    header = define_header(define)
    pre, params, rest = split_params(header, define.name)
    new_header = " ".join(["define", linkage, *strip_linkage(pre), define.name + params]) + rest
    return new_header + define.text[len(header):]


def global_parts(line: str, name: str) -> tuple[list[str], str, str]:
    """(linkage and attribute words, global|constant, the rest) of a global."""
    words = line[line.index(" = ", len(name)) + 3:].split(" ")
    for index, word in enumerate(words):
        if word in ("global", "constant"):
            return words[:index], word, " ".join(words[index + 1:])
    raise Fallback("LLVM global without global or constant")


def first_type(text: str) -> str:
    """The LLVM type at the start of a global's value."""
    if not text:
        raise Fallback("LLVM global without a type")
    if text[0] in "[{<":
        closing = {"[": "]", "{": "}", "<": ">"}
        depth = 0
        for index, char in enumerate(text):
            if char in closing:
                depth += 1
            elif char in closing.values():
                depth -= 1
                if depth == 0:
                    return text[:index + 1]
        raise Fallback("unbalanced LLVM global type")
    if text.startswith('%"'):
        return text[:text.index('"', 2) + 1]
    return text.split(" ", 1)[0]


class Splitter:
    def __init__(self, module_text: str, bodies: dict[str, tuple[int, str]], entry: int):
        self.entities = parse_module(module_text)
        self.entry = entry
        self.bodies = bodies
        self.defines = {e.name: e for e in self.entities if e.kind == "define"}
        self.globals = {e.name: e for e in self.entities if e.kind == "global"}
        # The compiler report is fixed for this split. Keep report order
        # for both the work list and the first missing interface symbol.
        self._owned: dict[int, list[str]] = {}
        for symbol, (module, kind) in bodies.items():
            if module < 0:
                raise Fallback(f"no source module for body {symbol}")
            if symbol not in self.defines:
                raise Fallback(f"body {symbol} has no definition")
            if kind != "instance":
                self._owned.setdefault(module, []).append(symbol)

    def mutable(self, name: str) -> bool:
        words, keyword, _ = global_parts(self.globals[name].text, name)
        return keyword == "global" or "appending" in words

    def roots(self, module: int) -> list[str]:
        names = list(self._owned.get(module, ()))
        if module == self.entry:
            # Program-wide definitions live once, in the entry's object.
            names += [name for name, define in self.defines.items()
                      if name not in self.bodies and not self.is_local(define)]
            names += [name for name in self.globals if self.mutable(name)]
        return names

    @staticmethod
    def is_local(define: Entity) -> bool:
        pre, _, _ = split_params(define_header(define), define.name)
        return "internal" in pre.split() or "private" in pre.split()

    def part(self, module: int) -> tuple[str, list[str]]:
        """The LLVM module of one source module, and its link interface: the
        headers of the symbols it defines and the declarations it needs."""
        included: set[str] = set()
        declared: dict[str, str] = {}
        work = self.roots(module)
        while work:
            name = work.pop()
            if name in included or name in declared:
                continue
            if name in self.defines:
                define = self.defines[name]
                owner = self.bodies.get(name)
                if owner is not None and owner[1] != "instance" and owner[0] != module:
                    declared[name] = as_declaration(define)
                    continue
                if owner is None and not self.is_local(define) and module != self.entry:
                    declared[name] = as_declaration(define)
                    continue
                included.add(name)
                work.extend(define.refs)
            elif name in self.globals:
                if self.mutable(name) and module != self.entry:
                    declared[name] = self.external_line(name)
                    continue
                included.add(name)
                work.extend(self.globals[name].refs)
        lines: list[str] = []
        interface: list[str] = []
        for entity in self.entities:
            if entity.kind in ("header", "type", "comment", "declare", "meta"):
                lines.append(entity.text)
            elif entity.kind == "global" and entity.name in included:
                lines.append(self.global_line(entity, module))
            elif entity.kind == "define" and entity.name in included:
                text = self.define_text(entity)
                lines.append(text)
                if not self.is_local(entity) or entity.name in self.bodies:
                    interface.append(define_header(Entity("define", text)))
        for name in sorted(declared):
            lines.append(declared[name])
            interface.append(declared[name])
        return "\n".join(lines) + "\n", sorted(interface)

    def skipped_error(self, module: int, interface: list[str], strong: dict[str, int]) -> str:
        """Why the object behind `interface`, made by an earlier build, does
        not fit this program, or "". The compiler skipped the module's
        bodies, so its text here holds only their headers. `strong` collects
        the symbols each reused or compiled object defines."""
        for line in interface:
            name = SYMBOL.search(line).group(0)
            if line.startswith("define "):
                if " linkonce_odr " in line:
                    continue
                if strong.setdefault(name, module) != module:
                    return f"{name} is defined twice"
            elif line.startswith("declare "):
                if name not in self.defines or as_declaration(self.defines[name]) != line:
                    return f"{name} changed"
            elif name not in self.globals or self.external_line(name) != line:
                return f"{name} changed"
        known = set(interface)
        for name in self._owned.get(module, ()):
            header = self.define_text(self.defines[name]).split("\n", 1)[0]
            if header not in known:
                return f"{name} changed"
        return ""

    def external_line(self, name: str) -> str:
        words, _, rest = global_parts(self.globals[name].text, name)
        tls = [word for word in words if word.startswith("thread_local")]
        return " ".join([name, "=", "external", *tls, "global", first_type(rest)])

    def define_text(self, define: Entity) -> str:
        owner = self.bodies.get(define.name)
        if owner is None:
            return define.text
        # Names are unique across the program (module scopes), so a task
        # another object calls only has to become visible to the link.
        if owner[1] == "instance":
            return with_linkage(define, "linkonce_odr hidden")
        return with_linkage(define, "hidden")

    def global_line(self, entity: Entity, module: int) -> str:
        words, keyword, rest = global_parts(entity.text, entity.name)
        if keyword == "global" and "appending" not in words:
            kept = [word for word in words if word not in ("internal", "private")]
            return " ".join([entity.name, "=", "hidden", *kept, keyword, rest])
        if "private" in words or "internal" in words or "appending" in words:
            return entity.text
        return " ".join([entity.name, "=", "internal", *words, keyword, rest])


def nearest_manifest(path: Path) -> Path | None:
    """The hangar.toml of the package a module file belongs to."""
    for directory in path.absolute().parents:
        manifest = directory / MANIFEST_NAME
        if manifest.is_file():
            return manifest
    return None


def content_hash(path: Path, data: bytes) -> str:
    """The hash of a module's text and of its package's manifest: an edited
    `[exports]` row can bind another symbol while every .fk file stays."""
    text = hashlib.sha256(data).hexdigest()
    manifest = nearest_manifest(path)
    if manifest is None:
        return text
    return hashlib.sha256((text + hashlib.sha256(manifest.read_bytes()).hexdigest()).encode("ascii")).hexdigest()


# File times come from a kernel clock that ticks a few milliseconds behind
# time.time_ns (up to 16 ms on Windows). A save this shortly before the
# compiler starts counts as an edit; build_v4.py itself takes longer to start.
FILE_CLOCK_SLACK_NS = 20_000_000


def require_unedited(modules: list[Module], compiled_ns: int) -> None:
    """Refuse to cache a build whose files were written after the compiler
    started (`compiled_ns`, time.time_ns): it may have read the text before
    the edit, and the keys are made from the text after it."""
    for module in modules:
        for path in (module.path, nearest_manifest(module.path)):
            if path is None:
                continue
            status = path.stat()
            # The change time also moves when a tool restores an old mtime.
            if max(status.st_mtime_ns, status.st_ctime_ns) >= compiled_ns - FILE_CLOCK_SLACK_NS:
                raise Fallback(f"{path.name} changed during the build")


def file_hash(module: Module) -> str:
    data = module.path.read_bytes()
    # The compiler measures a module row's span with word length: bytes in
    # a V3.5-built compiler, Unicode scalars in a V4-built one (stage 1).
    # Either one matching means the file is the one the compiler read.
    span = module.end - module.start
    if span != len(data) and span != len(data.decode("utf-8", errors="replace")):
        raise Fallback(f"{module.path.name} changed during the build")
    return content_hash(module.path, data)


def module_key(identity: dict[str, str], path: str, text: str, reaches: list[list[str]], scopes: list[str]) -> str:
    record = {"schema": SCHEMA, "identity": identity, "path": path, "text": text, "reaches": sorted(reaches),
              "scopes": scopes}
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode("utf-8")).hexdigest()


def assign_keys(modules: list[Module], edges: set[tuple[int, int]], scopes: list[tuple[int, str]],
                identity: dict[str, str]) -> None:
    outgoing: dict[int, set[int]] = {module.index: set() for module in modules}
    for importer, target in edges:
        if importer in outgoing and target in outgoing:
            outgoing[importer].add(target)
    # Standard modules are an ambient payload (std files write no `use`), so
    # each reaches every other standard module of the build.
    std = {module.index for module in modules if module.origin == "std"}
    for index in std:
        outgoing[index] |= std - {index}
    for module in modules:
        module.text_hash = file_hash(module)
    by_index = {module.index: module for module in modules}
    for module in modules:
        seen: set[int] = set()
        pending = list(outgoing[module.index])
        while pending:
            target = pending.pop()
            if target in seen or target == module.index:
                continue
            seen.add(target)
            pending.extend(outgoing[target])
        module.reach = seen
        module.scopes = sorted(name for owner, name in scopes if owner in seen or owner == module.index)
        module.texts = [[str(by_index[i].path), by_index[i].text_hash] for i in seen]
        module.key = module_key(identity, str(module.path), module.text_hash, module.texts, module.scopes)


def reason(module: Module, identity: dict[str, str], previous: dict) -> str:
    if not previous or str(module.path) not in previous.get("modules", {}):
        return "new"
    old_identity = previous.get("identity", {})
    for component, label in (("schema", "schema"), ("compiler", "compiler"), ("root_mode", "root-mode"),
                             ("target", "target"), ("panic", "panic"), ("opt", "opt"), ("clang", "clang")):
        if old_identity.get(component) != identity.get(component):
            return label
    old = previous["modules"][str(module.path)]
    if old.get("text") != module.text_hash:
        return "text"
    if old.get("key") != module.key:
        # The same key but for the scoped names: only its symbols moved.
        renamed = old.get("key") == module_key(identity, str(module.path), module.text_hash, module.texts,
                                               old.get("scopes", []))
        return "interface" if renamed else "dependency"
    return "unchanged"


_LOCKS_GUARD = threading.Lock()
_LOCKS: dict[str, threading.Lock] = {}


def _lock(key: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.Lock())


@dataclass
class Result:
    objects: list[Path]
    lines: list[str]
    compiled: int
    reused: int


@dataclass
class Reuse:
    """What plan_reuse predicts: the key of every module to skip, by path."""
    keys: dict[str, str] = field(default_factory=dict)
    spellings: dict[str, str] = field(default_factory=dict)    # those paths as the compiler compares them
    facts: str = ""
    tls: bool = False    # an earlier object needs the std::tls runtime
    ui: bool = False     # an earlier object needs the std::ui runtime (Windows)

    def arguments(self) -> list[str]:
        """The compiler arguments that skip those modules."""
        if not self.keys:
            return []
        return [*(f"reuse={self.spellings[path]}" for path in self.keys), f"facts={self.facts}"]


OBJECT_SUFFIX = ".obj" if os.name == "nt" else ".o"


def manifest_file(cache: Path, output: Path) -> Path:
    """The record of the last build of one output."""
    return cache / "manifests" / (hashlib.sha256(str(output.resolve()).encode("utf-8")).hexdigest()[:24] + ".json")


def read_json(path: Path) -> dict:
    """A cache record, or {} when it is missing or damaged (then a miss)."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def plan_reuse(cache: Path, output: Path, identity: dict[str, str]) -> Reuse:
    """The modules the next build of `output` should be able to reuse: their
    files, and the files of every module they reached last time (package
    manifests included), are unchanged, and their objects are still cached. Reading only: a wrong
    answer costs a second compile, never a wrong program."""
    previous = read_json(manifest_file(cache, output))
    # A build with warnings compiles every body, so each build repeats them.
    if previous.get("identity") != identity or not previous.get("clean"):
        return Reuse()
    rows = previous.get("modules", {})
    texts = {}
    for path in rows:
        try:
            texts[path] = content_hash(Path(path), Path(path).read_bytes())
        except OSError:
            texts[path] = ""
    plan = Reuse(facts=previous.get("facts", ""), tls=bool(previous.get("tls")),
                 ui=bool(previous.get("ui")))
    for path, row in rows.items():
        reaches = row.get("reaches", [])
        if any(other not in texts for other in reaches):
            continue
        key = module_key(identity, path, texts[path], [[other, texts[other]] for other in reaches],
                         row.get("scopes", []))
        if key == row.get("key") and (cache / f"{key}{OBJECT_SUFFIX}").is_file() and (cache / f"{key}.json").is_file():
            plan.keys[path] = key
            plan.spellings[path] = row["spelling"]
    return plan


def build_objects(*, clang: str, module_text: str, compiler_output: str, cache: Path, identity: dict[str, str],
                  output: Path, opt: int, run, display, compiled_ns: int, tls: bool = False, ui: bool = False,
                  reuse: Reuse | None = None) -> Result:
    """Split the program, reuse or compile one object per module.

    `run(command, label)` runs a command and returns a CompletedProcess;
    `compiled_ns` is when the compiler started (time.time_ns);
    `display(path)` shortens a module path for the report. `tls` and
    `ui` say the program needs the std::tls or std::ui runtime (for the next
    plan). `reuse` is the plan the compiler ran with; Skipped is raised when it does not hold."""
    reuse = reuse or Reuse()
    modules, edges, bodies = parse_units(compiler_output)
    if len(modules) < 2:
        raise Fallback("one module")
    if not bodies:
        raise Fallback("the compiler reported no module units")
    started = time.perf_counter()
    require_unedited(modules, compiled_ns)
    scopes = [(int(module), name) for module, name in UNIT_SCOPE.findall(compiler_output)]
    assign_keys(modules, edges, scopes, identity)
    splitter = Splitter(module_text, bodies, modules[0].index)
    if set(reuse.keys) - {str(module.path) for module in modules}:
        raise Skipped("a module left the build")
    parts: dict[int, tuple[str, list[str]]] = {}
    strong: dict[str, int] = {}
    for module in modules:
        if str(module.path) in reuse.keys:
            continue
        parts[module.index] = splitter.part(module.index)
        for line in parts[module.index][1]:
            if line.startswith("define ") and " linkonce_odr " not in line:
                strong[SYMBOL.search(line).group(0)] = module.index
    for module in modules:
        planned = reuse.keys.get(str(module.path))
        if planned is None:
            continue
        if planned != module.key:
            raise Skipped(f"{module.path.name} changed or reaches other modules")
        interface = read_json(cache / f"{module.key}.json").get("interface")
        if not isinstance(interface, list):
            raise Skipped(f"{module.path.name} left the cache")
        problem = splitter.skipped_error(module.index, interface, strong)
        if problem:
            raise Skipped(f"{module.path.name}: {problem}")
    split_seconds = time.perf_counter() - started
    cache.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_file(cache, output)
    manifest_path.parent.mkdir(exist_ok=True)
    previous = read_json(manifest_path)
    obj_ext = OBJECT_SUFFIX

    def object_path(module: Module) -> Path:
        return cache / f"{module.key}{obj_ext}"

    def reusable(module: Module) -> str:
        obj = object_path(module)
        meta = cache / f"{module.key}.json"
        if not obj.is_file() or not meta.is_file():
            return "missing"
        if module.index not in parts:
            return ""
        stored = read_json(meta).get("interface")
        if stored is None:
            return "missing"
        return "" if stored == parts[module.index][1] else "interface"

    def compile_one(module: Module) -> None:
        obj = object_path(module)
        with _lock(str(obj)), tempfile.TemporaryDirectory(prefix="freak-v4-unit-") as temporary:
            ll = Path(temporary) / "unit.ll"
            ll.write_text(parts[module.index][0], encoding="utf-8")
            tmp = obj.with_name(f"{obj.name}.tmp.{os.getpid()}.{threading.get_ident()}{obj_ext}")
            result = run([clang, "-w", f"-O{opt}", "-c", "-x", "ir", str(ll), "-o", str(tmp)],
                         f"V4 module object: {module.path.name}")
            if result.returncode != 0 or not tmp.is_file():
                tmp.unlink(missing_ok=True)
                raise RuntimeError(f"V4 module object failed for {module.path}:\n{result.stdout}{result.stderr}")
            os.replace(tmp, obj)
            meta_tmp = cache / f"{module.key}.json.tmp.{os.getpid()}.{threading.get_ident()}"
            meta_tmp.write_text(json.dumps({"interface": parts[module.index][1], "path": str(module.path)}),
                                encoding="utf-8")
            os.replace(meta_tmp, cache / f"{module.key}.json")

    states = {}
    for module in modules:
        miss = reusable(module)
        if miss and module.index not in parts:
            # Its object left the cache while the compiler skipped its bodies.
            raise Skipped(f"{module.path.name} left the cache")
        why = reason(module, identity, previous)
        if miss and why == "unchanged":
            why = miss
        states[module.index] = ("compiled" if miss else "reused", why)
    todo = [module for module in modules if states[module.index][0] == "compiled"]
    started = time.perf_counter()
    if todo:
        workers = max(1, min(len(todo), os.cpu_count() or 1, 4))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(compile_one, todo))
    object_seconds = time.perf_counter() - started
    lines = []
    for module in modules:
        state, why = states[module.index]
        lines.append(f"v4-incremental module={display(module.path)} state={state} reason={why} key={module.key[:KEY_DISPLAY]}")
    compiled = len(todo)
    # What the compiler says it skipped, not what it was asked to skip.
    skipped = len(UNIT_SKIPPED.findall(compiler_output))
    lines.append(f"v4-incremental modules={len(modules)} compiled={compiled} reused={len(modules) - compiled} "
                 f"split_ms={split_seconds * 1000:.0f} objects_ms={object_seconds * 1000:.0f} skipped={skipped}")
    facts = UNIT_FACTS.search(compiler_output)
    counts = DIAGNOSTIC_COUNTS.search(compiler_output)
    clean = facts is not None and counts is not None and all(
        count.endswith("=0") for count in counts.group(1).split())
    paths = {module.index: str(module.path) for module in modules}
    record = {"identity": identity, "clean": clean, "tls": tls, "ui": ui, "facts": facts.group(1) if facts else "",
              "modules": {str(module.path): {"text": module.text_hash, "key": module.key,
                                             "scopes": module.scopes, "spelling": module.spelling,
                                             "reaches": sorted(paths[i] for i in module.reach)}
                          for module in modules}}
    manifest_tmp = manifest_path.with_name(f"{manifest_path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    manifest_tmp.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
    os.replace(manifest_tmp, manifest_path)
    return Result([object_path(module) for module in modules], lines, compiled, len(modules) - compiled)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clang_identity(clang: str) -> str:
    try:
        version = subprocess.run([clang, "--version"], capture_output=True, text=True, timeout=30, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        version = ""
    return hashlib.sha256((clang + "\0" + version).encode("utf-8")).hexdigest()
