"""Variable-width V4 compiler fixtures. The spelling is part of the benchmark."""

def gen(kind, n):
    if n < 1:
        raise ValueError(n)
    if kind in ("fields", "backwards"):
        order = range(n) if kind == "fields" else reversed(range(n))
        fields = "".join(f"    f{i}: int\n" for i in range(n))
        values = ", ".join(f"f{i}: {i % 11}" for i in order)
        return ("shape Record {\n" + fields + "}\ntask main() -> int {\n"
                "    pilot v = Record { " + values + " }\n    give back v.f0\n}\n")
    if kind == "literal":
        values = ", ".join(str(i % 11 + 1) for i in range(n))
        return (f"task main() -> int {{\n    pilot v: [int; {n}] = ["
                + values + "]\n    give back v[0]\n}\n")
    if kind == "branches":
        return ("task main() -> int {\n    pilot t = 0\n"
                + "".join(f"    pilot v{i} = {i % 7}\n" for i in range(n))
                + "    if t < 12345 { t = t + 1 }\n" * n
                + "    give back t % 200\n}\n")
    if kind == "words":
        return ("task main() -> int {\n"
                + "".join(f'    pilot w{i} = "x"\n' for i in range(n))
                + "    give back 0\n}\n")
    if kind == "locals":
        return ("task main() -> int {\n    pilot sum = 0\n"
                + "".join(f"    pilot v{i} = {i % 7}\n    sum = sum + v{i}\n" for i in range(n))
                + "    give back sum % 200\n}\n")
    if kind == "reverse":
        return ("".join(f"task f{i}(x: int) -> int {{ give back f{i+1}(x) }}\n" for i in range(n))
                + f"task f{n}(x: int) -> int {{ give back x }}\n"
                + "task main() -> int { give back f0(17) }\n")
    if kind == "names":
        return ("".join(f"task t{i}() -> int {{ give back {i % 8} }}\n" for i in range(n))
                + "task main() -> int {\n    pilot sum = 0\n"
                + "".join(f"    sum = sum + t{i}()\n" for i in range(n))
                + "    give back sum % 200\n}\n")
    if kind == "shapes":
        return ("".join(f"shape V{i} {{ x: int }}\ntask read{i}(a: V{i}) -> int {{ give back a.x }}\n"
                        for i in range(n))
                + "task main() -> int { give back read0(V0 { x: 7 }) }\n")
    if kind == "manywords":
        return ("task main() -> int {\n"
                + "".join(f'    say "value {i}"\n' for i in range(n))
                + "    give back 0\n}\n")
    raise ValueError(kind)
