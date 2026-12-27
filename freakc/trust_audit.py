"""What `freak audit-trust` reads: `trust me` blocks and the calls to C.

This works on the text, not on a parse, so files in V4 syntax that the Python
front end cannot parse are listed too. It finds calls by the name an `extern`
block declares. A call through a pointer to a C task has another name; its
`trust me` block is still listed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Dict, List, Set

_TRUST = re.compile(r"\btrust[ \t]+me\b")
_HONOR = re.compile(r"\bas\s+\.(\w+)")
_EXTERN_BLOCK = re.compile(r"\bextern\b\s*(?:\[[^\]]*\]\s*)?\{")
_EXTERN_TASK = re.compile(r"\bextern\s+task\s+(\w+)")
_TASK = re.compile(r"\btask\s+(\w+)")


@dataclass
class CCall:
    line: int
    name: str


@dataclass
class TrustBlock:
    file: str
    line: int
    honor_level: str
    reason: str
    calls: List[CCall] = field(default_factory=list)

    def __str__(self) -> str:
        head = f'  {self.file}:{self.line}: trust me (honor: .{self.honor_level}) — "{self.reason}"'
        return "\n".join([head, *(f"      line {call.line}: calls C task {call.name}" for call in self.calls)])


@dataclass
class FileTrust:
    file: str
    blocks: List[TrustBlock]
    bare_calls: List[CCall]


def _body_end(source: str, at: int) -> int:
    """The `}` of the `{expr}` that starts at `at` inside a string, or -1: a
    brace with no partner on its line is ordinary text."""
    if source[at] != "{":
        return -1
    depth = 0
    quoted = False
    while at < len(source) and source[at] != "\n":
        if source[at] == "\\":
            at += 1
        elif source[at] == '"':
            quoted = not quoted
        elif not quoted and source[at] in "{}":
            depth += 1 if source[at] == "{" else -1
            if depth == 0:
                return at
        at += 1
    return -1


def code_only(source: str) -> str:
    """The source with comments and text blanked, every offset kept. The code
    inside a string's `{ }` stays: `"{abs(x)}"` is a call."""
    out = list(source)
    index = 0

    def blank(at: int) -> None:
        if out[at] != "\n":
            out[at] = " "

    def text(at: int) -> int:
        blank(at)
        at += 1
        while at < len(source) and source[at] != '"':
            if source[at] == "\\" and at + 1 < len(source):
                blank(at)
                blank(at + 1)
                at += 2
            elif (end := _body_end(source, at)) > 0:
                blank(at)
                at += 1
                while at < end:
                    at = text(at) if source[at] == '"' else at + 1
                blank(end)
                at = end + 1
            else:
                blank(at)
                at += 1
        if at < len(source):
            blank(at)
        return at + 1

    while index < len(source):
        if source.startswith("--", index):
            while index < len(source) and source[index] != "\n":
                blank(index)
                index += 1
        elif source[index] == '"':
            index = text(index)
        elif source[index] == "'":
            end = source.find("'", index + (3 if source.startswith("\\", index + 1) else 2))
            if 0 < end <= index + 12:
                for at in range(index, end + 1):
                    blank(at)
                index = end + 1
            else:
                index += 1
        else:
            index += 1
    return "".join(out)


def _close(code: str, opening: int) -> int:
    """The offset after the brace that closes the one at `opening`."""
    depth = 0
    for at in range(opening, len(code)):
        depth += {"{": 1, "}": -1}.get(code[at], 0)
        if depth == 0:
            return at + 1
    return len(code)


def _extern_spans(code: str) -> List[range]:
    return [range(match.start(), _close(code, match.end() - 1)) for match in _EXTERN_BLOCK.finditer(code)]


def _declared(code: str) -> tuple[Set[str], Set[str]]:
    """(C tasks, FREAK tasks) that this file declares."""
    spans = _extern_spans(code)
    c_tasks = {match[1] for match in _EXTERN_TASK.finditer(code)}
    own: Set[str] = set()
    for match in _TASK.finditer(code):
        if any(match.start() in span for span in spans):
            c_tasks.add(match[1])
        elif match[1] not in c_tasks:
            own.add(match[1])
    return c_tasks, own


def audit(sources: Dict[str, str]) -> List[FileTrust]:
    """One entry per file. C tasks are shared: an `extern` in one file may be
    called from another, unless that file declares a task of the same name."""
    codes = {name: code_only(source) for name, source in sources.items()}
    declared = {name: _declared(code) for name, code in codes.items()}
    everywhere = set().union(*(c_tasks for c_tasks, _ in declared.values())) if declared else set()
    result = []
    for name, code in codes.items():
        line = lambda offset: code.count("\n", 0, offset) + 1  # noqa: E731
        blocks: List[tuple[range, TrustBlock]] = []
        for match in _TRUST.finditer(code):
            opening = code.find("{", match.end())
            if opening < 0:
                continue
            head = sources[name][match.end():opening]
            honor = _HONOR.search(code, match.end(), opening)
            reason = re.search(r'"((?:[^"\\]|\\.)*)"', head)
            blocks.append((range(opening, _close(code, opening)), TrustBlock(
                name, line(match.start()), honor[1] if honor else "cadet",
                reason[1][:80] if reason else "(no reason given)")))
        visible = (everywhere - declared[name][1]) | declared[name][0]
        bare: List[CCall] = []
        if visible:
            spans = _extern_spans(code)
            names = "|".join(sorted(map(re.escape, visible), key=len, reverse=True))
            for match in re.finditer(rf"(?<![\w.])({names})\b(?=\s*\()|\|>\s*({names})\b(?!\s*\()", code):
                if any(match.start() in span for span in spans) or re.search(r"\btask\s+$", code[:match.start()]):
                    continue
                call = CCall(line(match.start()), match[1] or match[2])
                inside = [block for span, block in blocks if match.start() in span]
                (inside[-1].calls if inside else bare).append(call)
        result.append(FileTrust(name, [block for _, block in blocks], bare))
    return result
