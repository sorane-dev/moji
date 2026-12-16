"""Independent table and CFF control-point checks. No reference font required."""

import json
import struct
import logging
import re
from argparse import ArgumentParser
from pathlib import Path

from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
from sources import hash_of
from .readback import LAB, LABELS, pair, SUFFIXES

CHECK = ("name", "cmap", "hhea", "hmtx", "vhea", "vmtx", "OS/2")
OPS = {"moveTo": (1, 1), "lineTo": (2, 1), "curveTo": (3, 3), "closePath": (4, 0)}


def volume(label, group):
    style, weight = LABELS[label]
    paths = {m: pair(label, group, m) for m in SUFFIXES}
    with TTFont(paths["ttf"], checkChecksums=2) as original:
        tables = {key: original.reader[key] for key in CHECK}
        order = original.getGlyphOrder()
        cmap = original.getBestCmap()
        ivs = sum(
            len(entries)
            for t in original["cmap"].tables
            if t.format == 14
            for entries in t.uvsDict.values()
        )
    ref = LAB / "fonts" / ("gothic" if label == "gothic" else "mincho") / paths["ttf"].name
    if label in ("regular", "gothic"):
        assert hash_of(paths["ttf"]) == hash_of(ref)
    names = {}
    for mode, path in paths.items():
        with TTFont(path, checkChecksums=2) as font:
            assert font.getGlyphOrder() == order
            assert all(tables[tag] == font.reader[tag] for tag in CHECK)
            assert font["maxp"].numGlyphs == len(order)
            assert font["OS/2"].usWeightClass == weight
            name = font["name"]
            assert name.getDebugName(2) == style
            assert {v.toUnicode() for v in name.names if v.nameID == 2} == {style}
            info = {"bytes": path.stat().st_size, "sha": hash_of(path)}
            if mode != "ttf":
                assert font.sfntVersion == "OTTO" and font["maxp"].tableVersion == 0x5000
                assert font["post"].formatType == 3.0 and "glyf" not in font and "loca" not in font
                c = font["CFF "].cff
                assert c.fontNames == [name.getDebugName(6)]
                assert c.topDictIndex[0].FontMatrix == [1 / 2048, 0, 0, 1 / 2048, 0, 0]
                info.update(subrs=len(c.GlobalSubrs))
            names[mode] = info
    return dict(
        glyphs=len(order),
        cmap=len(cmap),
        ivs=ivs,
        name=name.getDebugName(1),
        style=style,
        weight=weight,
        files=names,
    )


def verify(path, curvefile, mode):
    """Match each operator and control point by glyph index, including subrs."""
    limit = 0.5 if mode == "cff" else 1 / 128
    maximum = 0.0
    n = 0
    cubics = 0
    total = 0.0
    with TTFont(path) as font, curvefile.open("rb") as raw:
        top = font["CFF "].cff.topDictIndex[0]
        widths = font["hmtx"].metrics
        pen = RecordingPen()
        for i, g in enumerate(font.getGlyphOrder()[1:], 1):
            size = struct.unpack("<I", raw.read(4))[0]
            data = raw.read(size)
            assert len(data) == size
            seq = top.CharStrings[g]
            pen.value.clear()
            seq.draw(pen)
            assert seq.width == widths[g][0], (g, seq.width, widths[g])
            index = 0
            for verb, points in pen.value:
                code, num = OPS[verb]
                assert data[index] == code and num == len(points), (i, g, verb, index, data[index])
                index += 1
                cubics += code == 3
                for x, y in points:
                    u, v = struct.unpack_from("<dd", data, index)
                    index += 16
                    d = max(abs(x - u), abs(y - v))
                    assert d <= limit + 1e-8, (i, g, x, y, u, v)
                    maximum = max(maximum, d)
                    total += d
                    n += 1
            assert index == size, (i, g, index, size)
            if i % 10000 == 0:
                print(mode, i, n, flush=True)
        assert not raw.read(1)
    return dict(controlsAndEnds=n, cubics=cubics, maxLinf=maximum, meanLinf=total / n, checked=i)


def times(path):
    """Parse renderer-independent build timings from a single invocation log."""
    units = {"s": 1.0, "ms": 1e-3, "µs": 1e-6, "ns": 1e-9}
    current = None
    rows = {}
    for line in path.read_text().splitlines():
        if line.startswith("Rendering "):
            current = line.split(" -> ")[1].split(" (")[0]
        elif " BUILD " in line:
            _, _, *extra, t, size = line.split()
            tag = {"ttf": "ttf", "otf": "cff", "fine.otf": "fine"}[(extra or ["ttf"])[0]]
            value, unit = re.fullmatch(r"([0-9.]+)(\D+)", t).groups()
            key = Path(current).parent.name + "-" + Path(current).stem.split("-")[-1]
            rows.setdefault(key, {})[tag] = [int(size), round(float(value) * units[unit], 7)]
    return rows


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build-log", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--group", choices=["GJ", "MJ"])
    parser.add_argument("labels", nargs="+", choices=LABELS)
    o = parser.parse_args()
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    timings = times(o.build_log) if o.build_log else {}
    for label in o.labels:
        for group in [o.group] if o.group else ["GJ", "MJ"]:
            content = volume(label, group)
            info = label + "-" + group
            root = LAB / "inspect" / label
            if o.verify:
                curve = root / pair(label, group, "ttf").with_suffix(".curves").name
                for mode in ("cff", "fine"):
                    path = pair(label, group, mode)
                    assert hash_of(root / path.name) == hash_of(path)
                    record = verify(path, curve, mode)
                    content["files"][mode]["shape"] = record
                    print(label, group, mode, record, flush=True)
            if timings:
                for mode, (size, duration) in timings[info].items():
                    assert content["files"][mode]["bytes"] == size
                    content["files"][mode]["seconds"] = duration
            print(info, content, flush=True)
            out = LAB / ("controls-" if o.verify else "tables-")
            out.with_name(out.name + info + ".json").write_text(
                json.dumps(content, indent=1) + "\n"
            )
