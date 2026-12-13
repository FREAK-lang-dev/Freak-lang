"""Generate random FREAK programs inside the Kernel FREAK fragment.

The hand-written safety corpus only has a few dozen cases the kernel can
read. This generator writes many more: small programs over words and ints
that move, lend, lend mut, reassign, branch and loop, so diff_meiya.py can
run the proven checker and Meiya on each one and report every verdict they
disagree on. Programs are deterministic for a given seed.

Every program has the same helper tasks (one per parameter-passing shape)
and a random body in two places: `main`, and a task `mix` whose parameters
cover all three modes (lend, lend mut, by value), so the rules for writing
through or moving out of a parameter get exercised too.
"""
from __future__ import annotations

import random

HELPERS = """\
task eat(w: word) -> int { give back 0 }
task peek(lend w: word) -> int { give back w.length() }
task poke(lend mut w: word) -> int {
    w = "z"
    give back 0
}
task two(lend a: word, lend b: word) -> int { give back 0 }
task both(lend mut a: word, lend mut b: word) -> int { give back 0 }
task pair(lend a: word, lend mut b: word) -> int { give back 0 }
task keep(lend a: word, v: word) -> int { give back 0 }
task make() -> word { give back "m" }
"""

# Helper call shapes: (name, argument kinds). "v" = by value, "l" = lend,
# "m" = lend mut.
CALLS = [("eat", "v"), ("peek", "l"), ("poke", "m"), ("two", "ll"), ("both", "mm"),
         ("pair", "lm"), ("keep", "lv")]


class Gen:
    def __init__(self, rng: random.Random):
        self.rng = rng
        self.counter = 0
        # Half the programs are "careful": they move and freeze bindings
        # rarely, so more of them are accepted and Meiya's acceptance side
        # (where a soundness hole would show) gets exercised too.
        self.risk = 0.08 if rng.random() < 0.5 else 0.5

    def fresh(self, stem: str) -> str:
        self.counter += 1
        return f"{stem}{self.counter}"

    def call(self, words: list[str]) -> str:
        name, kinds = self.rng.choice(CALLS)
        args = []
        for kind in kinds:
            if kind == "v" and self.rng.random() > self.risk:
                args.append(self.rng.choice(['"t"', "make()"]))
                continue
            target = self.rng.choice(words)
            args.append({"v": target, "l": f"lend {target}", "m": f"lend mut {target}"}[kind])
        return f"{name}({', '.join(args)})"

    def stmts(self, words: list[str], ints: list[str], depth: int, indent: str, count: int) -> list[str]:
        out = []
        for _ in range(count):
            out.extend(self.stmt(words, ints, depth, indent))
        return out

    def stmt(self, words: list[str], ints: list[str], depth: int, indent: str) -> list[str]:
        roll = self.rng.random()
        if roll < 0.34:
            return [indent + self.call(words)]
        if roll < 0.46:
            target = self.rng.choice(words)
            source = self.rng.choice(['"r"', "make()"])
            if self.rng.random() < self.risk:
                source = self.rng.choice(words)
            return [f"{indent}{target} = {source}"]
        if roll < 0.56:
            return [f"{indent}say {self.rng.choice(words)}"]
        if roll < 0.62 and ints:
            return [f"{indent}{self.rng.choice(ints)} += {self.rng.choice(words)}.length()"]
        if depth >= 2:
            return [indent + self.call(words)]
        inner = indent + "    "
        if roll < 0.80:
            lines = [f"{indent}if process::args_count() > 1 {{"]
            lines += self.stmts(words, ints, depth + 1, inner, self.rng.randint(1, 2))
            if self.rng.random() < 0.6:
                lines.append(f"{indent}}} else {{")
                lines += self.stmts(words, ints, depth + 1, inner, self.rng.randint(1, 2))
            lines.append(f"{indent}}}")
            return lines
        if roll < 0.90:
            lines = [f"{indent}repeat 2 times {{"]
            lines += self.stmts(words, ints, depth + 1, inner, self.rng.randint(1, 2))
            lines.append(f"{indent}}}")
            return lines
        counter = self.fresh("i")
        lines = [f"{indent}pilot mut {counter} = 0", f"{indent}while {counter} < 2 {{"]
        lines += self.stmts(words, ints + [counter], depth + 1, inner, self.rng.randint(1, 2))
        lines.append(f"{inner}{counter} += 1")
        lines.append(f"{indent}}}")
        return lines

    def decls(self, indent: str, count: int) -> tuple[list[str], list[str]]:
        lines, names = [], []
        for _ in range(count):
            name = self.fresh("w")
            binder = self.rng.choice(["pilot", "pilot mut"])
            if self.rng.random() < self.risk:
                binder = "fixed pilot"
            init = self.rng.choice(['"a"', '"bb"', "make()"])
            lines.append(f"{indent}{binder} {name} = {init}")
            names.append(name)
        return lines, names

    def program(self) -> str:
        mix_decls, mix_words = self.decls("    ", self.rng.randint(0, 1))
        mix_body = self.stmts(["p", "q", "r"] + mix_words, [], 0, "    ", self.rng.randint(1, 4))
        main_decls, main_words = self.decls("    ", self.rng.randint(1, 3))
        main_body = self.stmts(main_words, ["n"], 0, "    ", self.rng.randint(2, 6))
        call_mix = []
        if len(main_words) >= 3 and self.rng.random() < 0.7:
            a, b, c = main_words[:3]
            call_mix = [f"    n += mix(lend {a}, lend mut {b}, {c})"]
        return "\n".join([
            "-- generated by formal/rocq/diff/gen_programs.py",
            HELPERS,
            "task mix(lend p: word, lend mut q: word, r: word) -> int {",
            *mix_decls, *mix_body,
            "    give back 0",
            "}",
            "",
            "task main() -> int {",
            "    pilot mut n = 0",
            *main_decls, *main_body, *call_mix,
            "    give back n",
            "}",
            "",
        ])


def generate(seed: int) -> str:
    return Gen(random.Random(seed)).program()


if __name__ == "__main__":
    import sys
    print(generate(int(sys.argv[1]) if len(sys.argv) > 1 else 0))
