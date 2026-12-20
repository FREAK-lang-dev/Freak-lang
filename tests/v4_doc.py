#!/usr/bin/env python3
"""Contracts for freak-doc, the Maverick (V4) documentation generator.

    python tests/v4_doc.py [path/to/freak-doc]

Without a path the tool is built first with src/compiler/v4/tools/build_doc.py.
The fixtures live in tests/v4_doc/: `squadron` is a two-module program
(private items documented, like cargo doc for binaries) and `armory` a
library (launched items only). `drills` and `misfire` hold doc examples for
`freak doc --test`: every drill passes, every misfire fails.
"""
from __future__ import annotations

import html.parser
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "v4_doc"
sys.path.insert(0, str(ROOT / "tools"))
from release_version import read_version  # noqa: E402

failures: list[str] = []


def check(condition: bool, label: str, detail: object = "") -> None:
    if condition:
        print(f"ok   {label}")
    else:
        print(f"FAIL {label}" + (f": {detail}" if detail != "" else ""))
        failures.append(label)


def run(tool: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(tool), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=600)


class Anchors(html.parser.HTMLParser):
    """Collects ids and hrefs of one page."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name == "id" and value:
                self.ids.add(value)
            if name == "href" and value:
                self.hrefs.append(value)


def parse_page(path: Path) -> Anchors:
    page = Anchors()
    page.feed(path.read_text(encoding="utf-8"))
    return page


def check_links(out: Path, label: str) -> None:
    """Every local link of every page names a page and an id that exist."""
    pages = {path.name: parse_page(path) for path in out.glob("*.html")}
    broken = []
    for name, page in pages.items():
        for href in page.hrefs:
            if re.match(r"^[a-z]+:", href):
                continue
            target, _, fragment = href.partition("#")
            target = target or name
            if target not in pages and not (out / target).is_file():
                broken.append(f"{name} -> {href} (no page)")
            elif fragment and (target not in pages or fragment not in pages[target].ids):
                broken.append(f"{name} -> {href} (no id)")
    check(not broken, f"{label}: every local link resolves", broken[:5])


def squadron(tool: Path, work: Path) -> None:
    out = work / "squadron"
    result = run(tool, str(FIXTURES / "squadron" / "main.fk"), "-o", str(out), "--json")
    check(result.returncode == 0, "squadron: exit 0", result.stdout + result.stderr)
    check("11 item(s) in 2 module(s), 2 without docs, 1 broken link(s)" in result.stdout,
          "squadron: summary counts items, modules, undocumented items and broken links", result.stdout)
    warnings = [line for line in result.stdout.splitlines() if line.startswith("warning:")]
    check(warnings == ["warning: unresolved doc link [Nowhere] in Box"],
          "squadron: an unresolved intra-doc link warns once, naming the item", warnings)
    for name in ("index.html", "tactics.html", "all.html", "style.css", "search.js", "search-index.js", "doc.json"):
        check((out / name).is_file(), f"squadron: writes {name}")

    doc = json.loads((out / "doc.json").read_text(encoding="utf-8"))
    check(doc["format"] == "freak-doc-json-v1", "json: format tag")
    check(doc["title"] == "squadron", "json: a main.fk entry takes its directory's name", doc["title"])
    modules = {module["name"]: module for module in doc["modules"]}
    check(set(modules) == {"", "tactics"}, "json: entry and imported module, std never", sorted(modules))
    check(modules[""]["docs"].startswith("# Squadron\nA tiny squadron manager."),
          "json: --! lines are the module docs", modules[""]["docs"])
    check(modules["tactics"]["docs"] == "Battle tactics.", "json: each module keeps its own --! docs")
    items = {(item["kind"], item["name"]): item for item in doc["items"] if item["kind"] != "impl"}

    pilot = items[("shape", "Pilot")]
    check(pilot["docs"] == "How ready a pilot is.\n\nPass it to [`launch_check`] or compare with [Formation].",
          "json: --- lines document the item below, a bare --- is a blank line", pilot["docs"])
    check(pilot["declaration"] == "launch shape Pilot", "json: declaration keeps launch", pilot["declaration"])
    check([(m["name"], m["kind"], m["declaration"], m["docs"]) for m in pilot["members"]] ==
          [("name", "field", "name: word", "The callsign, like `Valkyrie`."), ("power", "field", "power: int", "")],
          "json: fields and their docs", pilot["members"])
    outcome = items[("route", "Outcome")]
    check([(m["name"], m["declaration"], m["docs"]) for m in outcome["members"]] ==
          [("Victory", "Victory", "Everyone came home."), ("Retreat", "Retreat { losses: int }", "")],
          "json: route cases with payloads", outcome["members"])
    check_task = items[("task", "launch_check")]
    check(check_task["attributes"] == "@deprecated", "json: attributes between docs and item", check_task["attributes"])
    check(check_task["docs"].startswith("Checks a pilot before launch."),
          "json: a ---- banner above the docs is not part of them", check_task["docs"])
    check(check_task["declaration"] == "launch task launch_check(p: Pilot) -> bool",
          "json: task declaration without its body", check_task["declaration"])
    flyer = items[("doctrine", "Flyer")]
    check([(m["name"], m["docs"]) for m in flyer["members"]] == [("altitude", "How high, in meters.")],
          "json: doctrine tasks", flyer["members"])
    check(items[("task", "helper")]["docs"] == "",
          "json: a blank line ends the doc block, and --- in a string is no doc")
    check(not items[("task", "main")]["public"] and items[("task", "helper")]["public"] is False,
          "json: a program documents private items, marked private")
    check(items[("const", "WINGS")]["declaration"] == "launch fixed pilot WINGS = 2", "json: const declaration")
    impls = [item for item in doc["items"] if item["kind"] == "impl"]
    check(sorted((item["target"], item["doctrine"]) for item in impls) == [("Box<T>", ""), ("Pilot", ""), ("Pilot", "Flyer")],
          "json: impl targets and doctrines from TY", [(item["target"], item["doctrine"]) for item in impls])

    index = (out / "index.html").read_text(encoding="utf-8")
    check("-- inferred: int" in index, "html: a const without annotation shows TY's inferred type")
    check('href="index.html#shape.Box.get"' in index, "html: [Box::get] links to an impl method on its type")
    check('<a href="index.html#task.launch_check"><code>launch_check</code></a>' in index,
          "html: [`launch_check`] links to the task")
    check('href="tactics.html#shape.Formation"' in index, "html: links cross modules")
    check('<a class="ty" href="index.html#shape.Pilot">Pilot</a>' in index, "html: declaration types link to their items")
    check("pilot setup" not in index, "html: '# ' lines of a freak example are hidden")
    check('<span class="kw">pilot</span> <span class="kw">ok</span> = launch_check(' in index, "html: examples are highlighted by the V4 lexer")
    check("<strong>Strong</strong>" in index and "<em>fast</em>" in index, "html: emphasis")
    check('<span class="kw">impl</span> <a class="ty" href="index.html#doctrine.Flyer">Flyer</a>' in index,
          "html: implementors of a doctrine")
    check('class="attr deprecated"' in index, "html: @deprecated badge")
    check("<h3 class=\"md\" id=\"Squadron\">Squadron</h3>" in index, "html: doc headings sit below item headings")
    search = (out / "search-index.js").read_text(encoding="utf-8")
    check('["Pilot::boost","method","","index.html#shape.Pilot.boost","Doubles power. **Strong** and *fast*; see [Box::get]."]' in search,
          "search: impl methods are indexed under their type")
    check_links(out, "squadron")


def armory(tool: Path, work: Path) -> None:
    out = work / "armory"
    result = run(tool, str(FIXTURES / "armory" / "armory.fk"), "-o", str(out), "--json")
    check(result.returncode == 0, "armory: exit 0", result.stdout + result.stderr)
    doc = json.loads((out / "doc.json").read_text(encoding="utf-8"))
    names = [item["name"] for item in doc["items"]]
    check(names == ["Weapon", "rack_size"], "armory: a library documents launched items only", names)
    check(doc["items"][1]["declaration"] == "launch(package) task rack_size() -> int",
          "armory: launch(package) stays in the declaration", doc["items"][1]["declaration"])
    private = run(tool, str(FIXTURES / "armory" / "armory.fk"), "-o", str(work / "armory-private"), "--json", "--private")
    names = [item["name"] for item in json.loads((work / "armory-private" / "doc.json").read_text(encoding="utf-8"))["items"]]
    check(private.returncode == 0 and "secret_formula" in names, "armory: --private adds private items", names)
    check_links(out, "armory")


def page_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def edges(tool: Path, work: Path) -> None:
    entry = str(FIXTURES / "edges" / "main.fk")
    out = work / "edges"
    result = run(tool, entry, "-o", str(out), "--json", "--private")
    check(result.returncode == 0, "edges: exit 0", result.stdout + result.stderr)
    doc = json.loads(page_text(out / "doc.json"))
    pages = {module["name"]: module["page"] for module in doc["modules"]}
    check(pages == {"": "index.html", "all": "all_.html", "index": "index_.html"},
          "edges: modules named all/index never take generated page names", pages)
    check("A module named like the all-items page." in page_text(out / "all_.html")
          and "All items" in page_text(out / "all.html")
          and "A public pilot." in page_text(out / "index.html"),
          "edges: all.html and index.html keep their own content")
    items = {(item["kind"], item["name"]): item for item in doc["items"]}
    fields = [(m["name"], m["declaration"], m["docs"]) for m in items[("shape", "Pilot")]["members"]]
    check(fields == [("name", "@deprecated name: word", "The callsign."), ("power", "power: int", "")],
          "edges: an attribute line above a field keeps the field and its docs", fields)
    methods = [(m["name"], m["declaration"], m["docs"]) for m in items[("impl", "Pilot")]["members"]]
    check(methods == [("get", "@deprecated task get(me) -> int", "Gets the power."),
                      ("old", "@deprecated task old(me) -> int", "The old way.")],
          "edges: attributed methods keep their names and docs", methods)
    check(("task", "helper") in items and ("task", "all::helper") not in items,
          "edges: private items of an imported module use their source name", sorted(items))
    check("unresolved" not in result.stdout, "edges: [helper] resolves inside its module", result.stdout)
    check('href="all_.html#task.helper"' in page_text(out / "all_.html"),
          "edges: [helper] links to the private helper")
    check_links(out, "edges --private")

    public = work / "edges-public"
    result = run(tool, entry, "-o", str(public), "--json", "--public")
    check(result.returncode == 0, "edges --public: exit 0", result.stdout + result.stderr)
    doc = json.loads(page_text(public / "doc.json"))
    kinds = sorted((item["kind"], item["name"], item.get("doctrine", "")) for item in doc["items"])
    check(("impl", "Secret", "") not in kinds and ("impl", "Hush", "Hush") not in kinds and ("impl", "Pilot", "") in kinds,
          "edges --public: impls of private types and private doctrines are hidden", kinds)
    pages_text = "".join(path.read_text(encoding="utf-8") for path in public.glob("*.html"))
    check("reveal" not in pages_text and "Hush" not in pages_text,
          "edges --public: no page shows a hidden impl", "")
    search = page_text(public / "search-index.js")
    check("reveal" not in search and "Hush" not in search, "edges --public: the search index skips hidden impls")
    check_links(public, "edges --public")


def no_leftovers(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir() if path.name.startswith(".freak-doctest"))


def doc_examples(tool: Path, work: Path) -> None:
    """`freak doc --test` builds and runs the ```freak examples. From a
    checkout tests/v4_doc_builder.py stands in for the freak-v4 launcher."""
    builder = ["--compiler", sys.executable, "--compiler-arg", str(ROOT / "tests" / "v4_doc_builder.py")]
    drills = FIXTURES / "drills"
    result = run(tool, str(drills / "drills.fk"), "--test", *builder)
    out = result.stdout
    check(result.returncode == 0, "--test: drills exit 0", out + result.stderr)
    check("running 9 doc example(s)" in out, "--test: every FREAK fence is an example, a text fence is not", out)
    check("drills.fk - module docs example 1 ... ok" in out, "--test: module docs examples run", out)
    check(re.search(r"drills\.fk - double \(line \d+\) example 1 \.\.\. ok", out) is not None,
          "--test: hidden `# ` setup lines are part of the example", out)
    check(re.search(r"double \(line \d+\) example 2 \.\.\. ok", out) is not None,
          "--test: an example with its own main runs as written", out)
    check(re.search(r"double \(line \d+\) example 3 \.\.\. ok", out) is not None,
          "--test: `use` lines stay outside the main wrapper", out)
    check("drills.fk - Sergeant::reps example 1 ... ok" in out, "--test: member docs examples run (no_run builds only)", out)
    check(re.search(r"fail_hard \(line \d+\) example 1 \.\.\. ok", out) is not None
          and re.search(r"fail_hard \(line \d+\) example 2 \.\.\. ok", out) is not None,
          "--test: should_panic and compile_fail examples pass when they fail", out)
    check(re.search(r"fail_hard \(line \d+\) example 3 \.\.\. ignored", out) is not None,
          "--test: ignore examples are not built", out)
    check(re.search(r"secret \(line \d+\) example 1 \.\.\. skipped \(not launched\)", out) is not None,
          "--test: examples on items that are not launched are skipped", out)
    check("doc examples: ok. 7 passed; 0 failed; 1 ignored; 1 skipped" in out, "--test: drills summary", out)
    check(no_leftovers(drills) == [], "--test: example sources and programs are removed", no_leftovers(drills))

    misfire = FIXTURES / "misfire"
    result = run(tool, str(misfire / "misfire.fk"), "--test", *builder)
    out = result.stdout
    check(result.returncode == 1, "--test: a failing example exits 1", out + result.stderr)
    check("doc examples: FAILED. 0 passed; 4 failed; 0 ignored; 0 skipped" in out, "--test: misfire summary", out)
    for needle, label in [("exited 1", "a non-zero exit fails"),
                          ("built, but the example is marked compile_fail", "compile_fail must not build"),
                          ("build failed", "a build error fails and shows the compiler output"),
                          ("exited 0, but the example is marked should_panic", "should_panic must exit non-zero"),
                          ("use misfire::*", "the report shows the program that was built")]:
        check(needle in out, f"--test: {label}", out)
    check(no_leftovers(misfire) == [], "--test: failed examples leave nothing behind", no_leftovers(misfire))

    squadron_run = run(tool, str(FIXTURES / "squadron" / "main.fk"), "--test", *builder)
    check(squadron_run.returncode == 0 and "1 passed; 0 failed" in squadron_run.stdout,
          "--test: a program's entry module is importable by its examples", squadron_run.stdout)

    missing = run(tool, str(drills / "drills.fk"), "--test", "--compiler", str(work / "no" / "freak-v4"))
    check(missing.returncode == 2 and "does not exist" in missing.stdout, "--test: a missing compiler exits 2", missing.stdout)

    page = work / "drills"
    result = run(tool, str(drills / "drills.fk"), "-o", str(page))
    index = page_text(page / "index.html")
    check(result.returncode == 0 and "pilot base" not in index, "drills: hidden `# ` lines stay off the page", result.stdout)
    check(index.count('class="code freak"') == 8, "drills: compile_fail, should_panic and no_run fences render as FREAK",
          index.count('class="code freak"'))


def command_line(tool: Path, work: Path) -> None:
    version = run(tool, "--version")
    check(version.stdout.strip() == f"freak-doc {read_version()}", "--version reports the release version", version.stdout)
    unknown = run(tool, "--wat")
    check(unknown.returncode == 2 and "unknown option --wat" in unknown.stdout, "unknown options exit 2", unknown.stdout)
    missing = run(tool, str(work / "nope.fk"), "-o", str(work / "nope"))
    check(missing.returncode == 1 and "cannot read" in missing.stdout, "a missing entry exits 1", missing.stdout)
    broken = work / "broken.fk"
    broken.write_text("launch task oops( -> int {\n", encoding="utf-8")
    result = run(tool, str(broken), "-o", str(work / "broken"))
    check(result.returncode == 1 and "needs a file that parses" in result.stdout, "a parse error stops the docs", result.stdout)


def main() -> int:
    if len(sys.argv) > 1:
        tool = Path(sys.argv[1]).resolve()
    else:
        suffix = ".exe" if sys.platform.startswith("win") else ""
        tool = ROOT / "build" / f"freak-doc{suffix}"
        subprocess.run([sys.executable, str(ROOT / "src" / "compiler" / "v4" / "tools" / "build_doc.py"), "-o", str(tool)], check=True)
    with tempfile.TemporaryDirectory(prefix="freak-doc-") as temp:
        work = Path(temp)
        squadron(tool, work)
        armory(tool, work)
        edges(tool, work)
        doc_examples(tool, work)
        command_line(tool, work)
    if failures:
        print(f"{len(failures)} freak-doc contract(s) failed")
        return 1
    print("freak-doc contracts passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
