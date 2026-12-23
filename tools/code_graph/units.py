"""Feed tracked translation units to the native workers and intern their facts."""
import hashlib
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import tempfile
import tomllib

CLI_MANIFEST = "packaging/cli-sources.manifest"
CRATE_MANIFEST = "src/compiler/v4/crate-sources.manifest"
# Stop a hung front end instead of blocking every later refresh. One worker
# checks one translation unit. The largest are the whole-compiler aggregates.
# Raise this if a healthy aggregate gets close to the limit on a slow machine.
UNIT_ANALYSIS_TIMEOUT_SECONDS = 120


def frame(*fields):
    text = [str(x) for x in fields]
    if any(c in value for value in text for c in "|\r\n\0"):
        raise ValueError(f"invalid graph field {text!r}")
    return ("|".join(text) + "\n").encode()


def file_record(files, path, tag="raw", *fields):
    data = files[path]
    return frame(tag, path, len(data), *fields) + data


def package_input(files, manifests, entry, std):
    """Supply local modules by identity. The CLI binder selects imports and aliases."""
    request = bytearray(b"project\n")
    request.extend(std)
    project = next((str(parent) for parent in PurePosixPath(entry).parents
                    if str(parent) in manifests), None)
    if project is None:
        return request + file_record(files, entry, "entry", -1, "@entry") + b"end\n"

    directories = [project]
    supplied = False
    for node, folder in enumerate(directories):
        request.extend(frame("package", folder))
        manifest = manifests[folder]
        for alias, spec in manifest.get("dependencies", {}).items():
            if not isinstance(spec, dict) or "path" not in spec:
                continue
            dependency = posixpath.normpath(posixpath.join(folder, spec["path"]))
            if dependency not in manifests:
                continue
            if dependency not in directories:
                directories.append(dependency)
            request.extend(frame("dependency", node, alias, directories.index(dependency)))
        for public, target in manifest.get("exports", {}).items():
            request.extend(frame("export", node, public, target))
        for module, relative in manifest.get("modules", {}).items():
            path = posixpath.normpath(posixpath.join(folder, relative))
            if path not in files:
                continue
            if path == entry:
                supplied = True
            request.extend(file_record(files, path, "entry" if path == entry else "module", node, module))
    if not supplied:
        request.extend(file_record(files, entry, "entry", 0, "@entry"))
    return request + b"end\n"


def programs(files, headers):
    manifests = {}
    for path in files:
        if PurePosixPath(path).name == "hangar.toml":
            manifests[posixpath.dirname(path) or "."] = tomllib.loads(files[path].decode("utf-8-sig"))
    std = bytearray()
    for module, spec in tomllib.loads(files.get("std/std.toml", b"").decode()).get("modules", {}).items():
        mode, relative = spec.split()
        if "std/" + relative in files:
            std.extend(file_record(files, "std/" + relative, "std", module, mode))

    # Read the manifests from this refresh, including newly tracked units.
    cli = files.get(CLI_MANIFEST, b"").decode().splitlines()
    crates = ["src/compiler/v4/" + row for row in files.get(CRATE_MANIFEST, b"").decode().splitlines()]
    compiler = [p for p in cli if p.startswith("src/compiler/v3/")] + ["src/compiler/v3/main.fk"]
    grouped = set()
    for label, paths, mode in (("compiler", compiler, "raw"), ("cli", cli, "raw"), ("bootstrap", crates, "host")):
        if paths and all(p in files for p in paths):
            grouped.update(paths)
            data = frame(mode) + b"".join(file_record(files, p) for p in paths) + b"end\n"
            yield "v35", label, data

    worker = "tools/code_graph/v35.fk"
    if worker in files and "src/cli/main.fk" in grouped:
        # The private worker replaces the CLI entry. Check its source against
        # the same declarations, without the observer hooks in the CLI copy.
        main = cli[-1]
        source, marker, _ = files[main].rpartition(b"\ntask main() { freakc_cli_main()")
        if marker:
            grouped.add(worker)
            inputs = {**files, main: source}
            yield "v35", "worker", b"raw\n" + b"".join(
                file_record(inputs, p) for p in [*cli, worker]) + b"end\n"

    def host(paths):
        # A superset of identifiers (including comments) is fine here. The
        # type checker alone decides which declarations a call references.
        source = b"\n".join(files[path] for path in paths)
        names = sorted(set(re.findall(rb"[A-Za-z_][A-Za-z_0-9]*", source)))
        prelude = b"".join(headers[name] for name in names if name in headers)
        return b"host\n" + prelude + b"".join(file_record(files, p) for p in paths) + b"end\n"

    for label, paths in [
        ("graph", ["tools/code_graph/" + p + ".fk" for p in ("index", "query", "impact", "server")]),
        ("launcher", ["src/compiler/v4/tools/preview_protocol.fk", "src/compiler/v4/tools/preview_launcher.fk"]),
    ]:
        if all(p in files for p in paths):
            grouped.update(paths)
            yield "v35", label, host(paths)

    for path, data in files.items():
        if not path.endswith(".fk") or path in grouped:
            continue
        if path.startswith(("src/compiler/v4/tests/", "src/compiler/v4/tools/")) or path == "tools/code_graph/v4.fk":
            if path.endswith("llvm_bridge_v4_probe.fk") or path.startswith("src/compiler/v4/tests/data/"):
                yield "v4", path, data
            elif headers:
                yield "v35", path, host([path])
            continue
        if not path.startswith(("tests/v4_", "benchmarks/v4/")):
            if path.startswith("std/"):
                yield "v35", path, b"raw\n" + file_record(files, path) + b"end\n"
            else:
                yield "v35", path, package_input(files, manifests, path, std)
        if not path.startswith(("build/", "std/", "packages/", "src/cli/", "src/compiler/v3/")):
            yield "v4", path, data


def worker_key(binary):
    native = hashlib.sha256(binary.read_bytes()).digest()
    identity = binary.with_suffix(".identity")
    if identity.is_file():
        fields = identity.read_bytes().split()
        if len(fields) == 2 and fields[0] == native.hex().encode() and re.fullmatch(b"[a-f0-9]{64}", fields[1]):
            return bytes.fromhex(fields[1].decode())
    return native


def analyze(cache, compiler, label, request, worker, fingerprint, counts):
    # Include the complete closure in the key. An unchanged caller can bind
    # differently after an edit to a dependency or manifest.
    key = hashlib.sha256(fingerprint + request).hexdigest().encode() + b"\n"
    dest = cache / hashlib.sha256(frame(compiler, label)).hexdigest()
    if dest.exists():
        saved = dest.read_bytes()
        if saved.startswith(key) and saved.endswith(b"done\n"):
            counts["reused"] += 1
            return saved[len(key):]
    counts["checked"] += 1
    command = [worker] if compiler == "v35" else [worker, str(len(request))]
    result = subprocess.run(command, input=request, capture_output=True,
                            timeout=UNIT_ANALYSIS_TIMEOUT_SECONDS)
    if result.returncode == 2:
        # Worker diagnostics include source excerpts. Keep only the status.
        facts = b"rejected\ndone\n"
    elif result.returncode or not result.stdout.endswith(b"done\n"):
        raise RuntimeError(f"{compiler} failed on {label}: {result.returncode} {result.stderr[-500:]!r}")
    else:
        facts = result.stdout
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        staged = Path(tmp) / "facts"
        staged.write_bytes(key + facts)
        staged.replace(dest)
    return facts


def write_graph(files, workers, graph, out, stop=None, counts=None):
    if counts is None:
        counts = {}
    counts.update(checked=0, reused=0)
    cache = graph.parent / "units"
    cache.mkdir(exist_ok=True)
    keys = {tag: worker_key(binary) for tag, binary in workers.items()}
    nodes = {}
    edges = []
    coverage = {}
    headers = {}
    for compiler, label, request in programs(files, headers):
        if stop and stop.is_set():
            return
        facts = analyze(cache, compiler, label, request, workers[compiler], keys[compiler], counts)
        if facts.startswith(b"rejected\n"):
            if label in ("compiler", "cli", "bootstrap"):
                raise RuntimeError(f"V3.5 rejected the {label} aggregate")
            continue
        local = {}
        calls = []
        paths = {label} if label in files else set()
        for row in facts.decode().splitlines():
            tag, *parts = row.split("|")
            if tag in ("header", "global"):
                if label == "bootstrap":
                    # V3.5 has separate namespaces for globals and tasks.
                    name = parts[0].encode()
                    headers[name] = headers.get(name, b"") + frame(tag, *parts)
            elif tag == "N":
                ident, path, line, name, kind = parts
                if compiler == "v4":
                    path = label
                paths.add(path)
                local[ident] = (compiler, path, name, line, kind)
            elif tag == "S":
                shape, ident = parts
                local["S" + shape] = local[ident]
            elif tag == "E":
                calls.append(parts)
            elif tag != "done":
                raise ValueError(f"unknown {compiler} record in {label}")
        for node in local.values():
            nodes.setdefault(node, len(nodes))
        for owner, target, line in calls:
            if owner.startswith("R"):
                local[owner] = (compiler, owner[1:], "<root>", "1", "script")
            if target.startswith("@"):
                local[target] = (compiler, "<builtin>", target[1:], "0", "builtin")
            if owner not in local or target not in local:
                raise ValueError(f"missing {compiler} declaration in {label}: {owner} -> {target}")
            caller = local[owner]
            # Both CLI and compiler embed V3. Multiple packages can share
            # a module too. Retain each file's sites once, including repeats.
            if (compiler, caller[1]) not in coverage:
                src = nodes.setdefault(caller, len(nodes))
                dst = nodes.setdefault(local[target], len(nodes))
                edges.append((src, dst, line))
        coverage.update(dict.fromkeys((compiler, path) for path in paths))

    out.write(b"resolved\n")
    for path in files:
        if path.endswith(".fk"):
            tags = ",".join(tag for tag in workers if (tag, path) in coverage)
            out.write(frame("C", path, tags or "lexical"))
    for node in nodes:
        out.write(frame("N", *node))
    for edge in edges:
        out.write(frame("E", *edge))
