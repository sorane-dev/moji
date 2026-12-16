"""Compare every glyf record, including control points, without rounding again."""

from argparse import ArgumentParser
from struct import unpack_from
import json

from fontTools.ttLib import TTFont
from sources import hash_of
from .hint_read import HOME, paths, METHODS


def payload(buf):
    if not buf:
        return b"", b""
    n = unpack_from(">h", buf)[0]
    if n < 0:
        raise ValueError("unexpected composite")
    off = 10 + 2 * n
    count = unpack_from(">H", buf, off)[0]
    # Instructions of odd length can introduce or remove the byte used
    # for two-byte loca alignment. Determine the end from flag runs, never
    # strip zeros blindly (zero is itself a valid coordinate byte).
    end = cursor = off + 2 + count
    remaining = unpack_from(">H", buf, off - 2)[0] + 1 if n else 0
    deltas = 0
    while remaining:
        flag = buf[cursor]
        cursor += 1
        run = 1
        if flag & 8:
            run += buf[cursor]
            cursor += 1
        assert run <= remaining
        remaining -= run
        x = 1 if flag & 2 else 0 if flag & 16 else 2
        y = 1 if flag & 4 else 0 if flag & 32 else 2
        deltas += run * (x + y)
    used = cursor + deltas
    assert used <= len(buf) and buf[used:] == bytes(used % 2)
    return buf[:off] + buf[end:used], buf[off + 2 : end]


def compact(code, limit):
    if not code:
        return 0
    assert code[:12] == bytes([75, 176, 9, 83, 75, 176, 18, 81, 90, 88, 0, 25])
    assert code[-2:] == bytes([0x30, 0x59]) and len(code) <= 4096
    cursor = 12
    seen = set()

    def point(pos):
        if code[pos] == 176:
            return code[pos + 1], pos + 2
        assert code[pos] == 184
        return unpack_from(">h", code, pos + 1)[0], pos + 3

    while cursor < len(code) - 2:
        first, cursor = point(cursor)
        assert code[cursor : cursor + 3] == bytes([32, 70, 32])
        other, cursor = point(cursor + 3)
        assert 0 <= first < limit and 0 <= other < limit and first != other and first not in seen
        seen.add(first)
        assert code[cursor : cursor + 9] == bytes([70, 96, 176, 128, 98, 32, 104, 35, 97])
        assert code[cursor + 10] <= 16 and code[cursor + 13] <= 16
        assert code[cursor + 9 : cursor + 18] == bytes(
            [176, code[cursor + 10], 140, 176, code[cursor + 13], 101, 139, 96, 72]
        )
        cursor += 18
    assert cursor + 2 == len(code)
    return len(seen) * 10


def walk(code, limit):
    cursor = 0
    total = 0
    sizes = set()
    while cursor < len(code):
        assert code[cursor : cursor + 2] == bytes([75, 176])
        ppem = code[cursor + 2]
        assert 9 <= ppem <= 18 and ppem not in sizes
        sizes.add(ppem)
        assert code[cursor + 3 : cursor + 6] == bytes([84, 88, 0])
        cursor += 6
        seen = set()
        while code[cursor] == 185:
            point, coord = unpack_from(">hh", code, cursor + 1)
            assert code[cursor + 5] == 72 and point not in seen and 0 <= point < limit
            seen.add(point)
            cursor += 6
            total += 1
        assert code[cursor : cursor + 2] == bytes([48, 89]) and seen
        cursor += 2
    assert cursor == len(code)
    return total


def measure(label, j, group):
    names = paths(label, group)
    light = METHODS[j] == "compact"
    src = HOME / label / METHODS[0] / names[0].name
    assert hash_of(src) == hash_of(names[0])
    with TTFont(src) as a, TTFont(names[j]) as b:
        assert set(a.keys()) == set(b.keys())
        for k in a.reader.keys():
            if k not in ["glyf", "loca", "head", "maxp"]:
                assert a.reader[k] == b.reader[k], k
        assert a["head"].flags == b["head"].flags ^ 4
        aa, bb = a.reader["glyf"], b.reader["glyf"]
        ia, ib = a["loca"].locations, b["loca"].locations
        assert len(ia) == len(ib) == a["maxp"].numGlyphs + 1
        used = length = longest = calls = 0
        for gid in range(len(ia) - 1):
            raw = aa[ia[gid] : ia[gid + 1]]
            fresh = bb[ib[gid] : ib[gid + 1]]
            old, z = payload(raw)
            actual, cmd = payload(fresh)
            assert not z and actual == old, (group, gid, len(old), len(actual))
            if cmd:
                contours = unpack_from(">h", raw)[0]
                points = unpack_from(">H", raw, 8 + 2 * contours)[0] + 1
                used += 1
                length += len(cmd)
                longest = max(longest, len(cmd))
                calls += (compact if light else walk)(cmd, points)
        assert (
            b["maxp"].maxStackElements == (4 if light else 2)
            and b["maxp"].maxSizeOfInstructions == longest
        )
    rolls = []
    for i in (0, j):
        t = HOME / label / METHODS[i]
        source = [
            r.split() for r in (t / "build.log").read_text().splitlines() if r.startswith("HINT ")
        ]
        stage = [r for r in source if int(r[2]) == len(ia) - 2]
        assert len(stage) == 1
        if i:
            assert list(map(int, stage[0][3:6])) == [used, length, longest]
        manifest = json.loads((t / "manifest.json").read_text())
        v = next(row for row in manifest["volumes"] if row["volume_name"] == group)
        rolls.append(
            dict(
                bytes=names[i].stat().st_size,
                sha=hash_of(names[i]),
                seconds=v["build_seconds"],
                hintSeconds=int(stage[0][6]) / 1e9,
            )
        )
    result = dict(
        checked=len(ia) - 1, affected=used, added=length, longest=longest, moves=calls, both=rolls
    )
    print(label, METHODS[j], group, result, flush=True)
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("labels", nargs="+", choices=["regular", "gothic"])
    for label in p.parse_args().labels:
        stats = {
            q: {g: measure(label, j, g) for g in ("MJ", "GJ")} for j, q in enumerate(METHODS) if j
        }
        (HOME / label / "tables.json").write_text(json.dumps(stats, indent=1) + "\n")
