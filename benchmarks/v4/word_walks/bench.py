"""Use the pinned V4 paired harness described in README.md."""

import sys

import paired


def transfers(n):
    rows = ['task take(v: word) -> int { give back v.bytes() }',
            'task main() -> int {']
    rows.extend(f'    pilot w{i} = "x"' for i in range(n))
    rows.extend(f'    take(w{i})' for i in reversed(range(n)))
    rows.append('    give back 0')
    rows.append('}')
    return "\n".join(rows) + "\n", 0, ""


def captures(n):
    rows = ['task main() -> int {', '    pilot threshold: int = 100',
            '    pilot title: word = "ace"']
    rows.extend(f'    pilot copied{i} = copy |x: int| => x > threshold' for i in range(n))
    rows.append('    give back title.bytes()')
    rows.append('}')
    return "\n".join(rows) + "\n", 3, ""


def main():
    paired.scale.GENERATORS["transfers"] = transfers
    paired.scale.GENERATORS["captures"] = captures
    if sys.argv[1:2] == ["count"]:
        import count

        del sys.argv[1]
        count.main()
        return
    # Geometric widths expose repeated prefix scans. Keep three controls
    # without a large population of flat owned locals and one with captures.
    paired.SUITES["repeat"] = [
        ("words", 64), ("words", 128), ("words", 256), ("words", 512),
        ("transfers", 128), ("transfers", 256),
        ("captures", 32), ("locals", 256), ("loops", 128), ("tasks", 128),
    ]
    if sys.argv[-1:] == ["recheck"]:
        # Revisit the controls with a different case order and fresh paths.
        paired.SUITES["repeat"] = [("tasks", 128), ("locals", 256), ("captures", 32)]
        sys.argv[-1] = "repeat"
    paired.SUITES["native"] = [("words", 512), ("transfers", 256), ("captures", 32)]
    paired.main()


if __name__ == "__main__":
    main()
