#!/usr/bin/env python3
"""Rewrite the time zone table at the end of std/time.fk.

    pip download --no-deps tzdata && unzip tzdata-*.whl -d tz
    curl -LO https://raw.githubusercontent.com/unicode-org/cldr/main/common/supplemental/windowsZones.xml
    python3 tools/time_zones.py tz/tzdata windowsZones.xml

The first argument is the tzdata folder of the `tzdata` wheel on PyPI (the IANA
database, compiled). The version comes from the wheel. Run this for every tz
release, then tests/v3_std_time.py. Both inputs are data the build never
downloads: the table is checked in.

One row per distinct set of rules, all fixed-width, digits in base 64:
  [0]      number of clocks (offset + daylight flag + abbreviation)
  [1..3)   number of recorded changes
  [3] [4]  the standard and the daylight clock after the last change
           (equal: the zone no longer changes)
  [5..12)  the yearly rule that starts daylight time: month, week, weekday,
           then seconds after midnight plus a week (4 digits)
  [12..19) the same for the end of daylight time
  then     clocks, 10 each: offset plus a day (3), daylight (1), name (6)
  then     changes since 1970, 7 each: UTC seconds (6), clock (1)
Clock 0 is the one in force on 1970-01-01.
"""
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
DAY = 86400
# How names and hashes are packed; time_slot_name and time_slot_of in
# std/time.fk read with the same numbers.
NAME_WIDTH = 40
NAMES_PER_PACK = 16
HASH_PACKS = 64
MODULE = Path(__file__).resolve().parents[1] / "std" / "time.fk"
MARK = "-- ── the time zone table ────────────────────────────────────"


# Unicode asks for this notice wherever its data goes (the Windows names).
UNICODE_LICENSE = """\
UNICODE LICENSE V3

COPYRIGHT AND PERMISSION NOTICE

Copyright © 1991-2026 Unicode, Inc.

NOTICE TO USER: Carefully read the following legal agreement. BY
DOWNLOADING, INSTALLING, COPYING OR OTHERWISE USING DATA FILES, AND/OR
SOFTWARE, YOU UNEQUIVOCALLY ACCEPT, AND AGREE TO BE BOUND BY, ALL OF THE
TERMS AND CONDITIONS OF THIS AGREEMENT. IF YOU DO NOT AGREE, DO NOT
DOWNLOAD, INSTALL, COPY, DISTRIBUTE OR USE THE DATA FILES OR SOFTWARE.

Permission is hereby granted, free of charge, to any person obtaining a
copy of data files and any associated documentation (the "Data Files") or
software and any associated documentation (the "Software") to deal in the
Data Files or Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, and/or sell
copies of the Data Files or Software, and to permit persons to whom the
Data Files or Software are furnished to do so, provided that either (a)
this copyright and permission notice appear with all copies of the Data
Files or Software, or (b) this copyright and permission notice appear in
associated Documentation.

THE DATA FILES AND SOFTWARE ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF
THIRD PARTY RIGHTS.

IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS INCLUDED IN THIS NOTICE
BE LIABLE FOR ANY CLAIM, OR ANY SPECIAL INDIRECT OR CONSEQUENTIAL DAMAGES,
OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS,
WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THE DATA
FILES OR SOFTWARE.

Except as contained in this notice, the name of a copyright holder shall
not be used in advertising or otherwise to promote the sale, use or other
dealings in these Data Files or Software without prior written
authorization of the copyright holder.
"""


def b64(n, width):
    out = ""
    for _ in range(width):
        out = DIGITS[n % 64] + out
        n //= 64
    assert n == 0
    return out


def read_tzif(path):
    raw = path.read_bytes()
    assert raw[:5] in (b"TZif2", b"TZif3", b"TZif4"), path
    a, c, l, t, y, ch = struct.unpack(">6l", raw[20:44])
    v = raw[44 + t * 5 + y * 6 + ch + l * 8 + c + a:]
    a, c, l, t, y, ch = struct.unpack(">6l", v[20:44])
    p = 44
    times = struct.unpack(f">{t}q", v[p:p + 8 * t])
    p += 8 * t
    index = list(v[p:p + t])
    p += t
    kinds = [struct.unpack(">lBB", v[p + 6 * i:p + 6 * i + 6]) for i in range(y)]
    p += 6 * y
    abbr = v[p:p + ch]
    p += ch + l * 12 + c + a
    kinds = [(o, d, abbr[i:abbr.index(b"\0", i)].decode()) for o, d, i in kinds]
    return times, [kinds[i] for i in index], kinds[0], v[p:].decode().strip()


def hms(text):
    sign = -1 if text.startswith("-") else 1
    parts = [int(x) for x in text.lstrip("+-").split(":")] + [0, 0]
    return sign * (parts[0] * 3600 + parts[1] * 60 + parts[2])


POSIX = re.compile(
    r"(<[^>]+>|[A-Za-z]+)([-+0-9:]+)(?:(<[^>]+>|[A-Za-z]+)([-+0-9:]+)?,"
    r"M(\d+)\.(\d)\.(\d)(?:/([-+0-9:]+))?,M(\d+)\.(\d)\.(\d)(?:/([-+0-9:]+))?)?$")


def read_footer(text):
    m = POSIX.match(text)
    assert m, text  # a new rule form needs a new row layout
    std = (-hms(m[2]), 0, m[1].strip("<>"))
    if not m[3]:
        return std, std, [0, 0, 0, 0], [0, 0, 0, 0]
    dst = (-hms(m[4]) if m[4] else std[0] + 3600, 1, m[3].strip("<>"))
    start = [int(m[5]), int(m[6]), int(m[7]), hms(m[8] or "2")]
    end = [int(m[9]), int(m[10]), int(m[11]), hms(m[12] or "2")]
    return std, dst, start, end


def irish(kind, when):
    # tzdata calls Irish summer time the standard and winter time "negative
    # daylight time". Everyone else, C# included, expects summer to be the
    # daylight half, so say it that way round.
    offset, _, name = kind
    return (offset, 1 if name == "IST" and when > 57722400 else 0, name)


def make_row(name, root):
    times, kinds, first, footer = read_tzif(root / name)
    std, dst, start, end = read_footer(footer)
    changes = []
    for when, kind in zip(times, kinds):
        if when <= 0:
            first = kind
        else:
            changes.append((when, kind))
    if name in ("Europe/Dublin", "Eire"):
        changes = [(w, irish(k, w)) for w, k in changes]
        std, dst = irish(dst, 1 << 40), irish(std, 1 << 40)
        start, end = end, start
    clocks = [first]
    for kind in [k for _, k in changes] + [std, dst]:
        if kind not in clocks:
            clocks.append(kind)
    row = b64(len(clocks), 1) + b64(len(changes), 2)
    row += b64(clocks.index(std), 1) + b64(clocks.index(dst), 1)
    for month, week, day, seconds in (start, end):
        row += b64(month, 1) + b64(week, 1) + b64(day, 1) + b64(seconds + 7 * DAY, 4)
    for offset, daylight, abbr in clocks:
        assert len(abbr) <= 6
        row += b64(offset + DAY, 3) + str(daylight) + abbr.ljust(6)
    for when, kind in changes:
        row += b64(when, 6) + b64(clocks.index(kind), 1)
    return row


def name_hash(text):
    h = 7
    for ch in text.lower().encode():
        h = (h * 131 + ch) % 2147483647
    return h


def table(name, arms, default):
    out = [f"task {name} {{", "    when id {"]
    out += [f"        {key} -> give back {value}" for key, value in arms]
    return out + [f"        _ -> give back {default}", "    }", "}", ""]


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    data, windows = Path(sys.argv[1]), sys.argv[2]
    root = data / "zoneinfo"
    version = re.search(r'IANA_VERSION = "(\w+)"', (data / "__init__.py").read_text())[1]
    names = [n for n in (data / "zones").read_text().split() if n not in ("UTC", "Factory")]
    names = ["UTC"] + sorted(names)
    rows, row_of = [], []
    for name in names:
        row = make_row(name, root)
        if row not in rows:
            rows.append(row)
        row_of.append(rows.index(row))
    place = {n: i for i, n in enumerate(names)}
    slots = [(n, i) for n, i in place.items()]
    for zone in ET.parse(windows).iter("mapZone"):
        if zone.get("territory") == "001" and zone.get("other") != "UTC":
            slots.append((zone.get("other"), place[zone.get("type")]))
    slots.append(("Z", 0))
    slots.append(("Coordinated Universal Time", 0))
    hashes = {}
    for index, (text, _) in enumerate(slots):
        assert hashes.setdefault(name_hash(text), index) == index, text

    padded = [text.ljust(NAME_WIDTH) for text, _ in slots]
    assert max(map(len, padded)) == NAME_WIDTH
    names_packed = ["".join(padded[i:i + NAMES_PER_PACK]) for i in range(0, len(padded), NAMES_PER_PACK)]
    hash_packed = ["".join(b64(h, 6) + b64(i, 2) for h, i in sorted(hashes.items()) if h % HASH_PACKS == n)
                   for n in range(HASH_PACKS)]
    aliases = "".join(b64(zone, 2) for _, zone in slots[len(names):])
    out = [
        MARK, "-- Written by tools/time_zones.py. Don't edit it by hand.",
        f"-- IANA tz database {version} (public domain) and CLDR's Windows zone names",
        "-- (the license below). The row layout is described in the generator.", "--",
        *[("-- " + line).rstrip() for line in UNICODE_LICENSE.splitlines()], "",
        f'task time_tz_version() -> word {{ give back "{version}" }}', "",
        f"task time_zone_count() -> int {{ give back {len(names)} }}", "",
        "-- A zone's own name, then the names that only point at one:",
        f"-- {NAMES_PER_PACK} to a pack, padded to {NAME_WIDTH}. Few long words build much faster than an arm each.",
        *table("time_name_pack(id: int) -> word", [(i, f'"{t}"') for i, t in enumerate(names_packed)], '""'),
        f"-- Hash of a lowercase name, modulo {HASH_PACKS} -> what is filed there: hash (6), slot (2).",
        *table("time_hash_pack(id: int) -> word", [(i, f'"{t}"') for i, t in enumerate(hash_packed)], '""'),
        "-- Slot -> zone (2 each), for the slots after the zones' own.",
        f'task time_alias_pack() -> word {{ give back "{aliases}" }}', "",
        "-- Zone -> row (2 each).",
        f'task time_row_pack() -> word {{ give back "{"".join(b64(r, 2) for r in row_of)}" }}', "",
        *table("time_row(id: int) -> word", [(i, f'"{r}"') for i, r in enumerate(rows)], '""'),
    ]
    code = MODULE.read_text(encoding="utf-8")
    code = code[:code.index(MARK)] + "\n".join(out).rstrip("\n") + "\n"
    MODULE.write_text(code, encoding="utf-8", newline="\n")
    print(f"std/time.fk: tz {version}, {len(names)} zones, {len(rows)} rows")


if __name__ == "__main__":
    main()
