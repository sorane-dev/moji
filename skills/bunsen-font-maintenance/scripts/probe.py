#!/usr/bin/env python3
"""List Noto regional glyphs and zero-based contour boxes, optionally as SVG.

Give the donor cache followed by characters, U+XXXX or base+selector pairs.
This reports donor CIDs, not relationships between registered figure IDs.
"""

import argparse
import csv
import hashlib
import html
import re
import sys
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen, replayRecording
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTCollection

PINS = (
    (
        "2.003",
        "NotoSerifCJK-Regular.ttc",
        "5d9c31a059600193c9d7968a998bde886ccdc77e934006ad243b41794c496a7d",
    ),
    (
        "1.001",
        "NotoSerifCJK-1.001-Regular.ttc",
        "fca4e00f179520aca910b246b70d6c9d388e219048281e5e5221860b42c93dab",
    ),
)


def codes(text):
    if re.fullmatch(
        r"(?:U\+)?[0-9a-fA-F]{4,6}(?:[ +](?:U\+)?[0-9a-fA-F]{4,6})?",
        text,
        re.IGNORECASE,
    ):
        v = tuple(int(x, 16) for x in re.split("[ +]", text.upper().replace("U+", "")))
    else:
        v = tuple(map(ord, text))
    if len(v) not in (1, 2) or any(c > 0x10FFFF or 0xD800 <= c <= 0xDFFF for c in v):
        raise ValueError(f"one Unicode scalar or variation sequence expected: {text}")
    if len(v) == 2 and not (0xFE00 <= v[1] <= 0xFE0F or 0xE0100 <= v[1] <= 0xE01EF):
        raise ValueError(f"not a variation selector: {text}")
    return v


def measure(glyph):
    recording = RecordingPen()
    glyph.draw(recording)
    parts = []
    for op, args in recording.value:
        if op == "moveTo":
            parts.append([])
        parts[-1].append((op, args))
    boxes = []
    for n, ring in enumerate(parts):
        pen = BoundsPen(None)
        replayRecording(ring, pen)
        if pen.bounds:
            boxes.append(str(n) + ":" + ",".join(str(round(c)) for c in pen.bounds))
    drawing = SVGPathPen(None, ntos=lambda x: format(x, ".1f"))
    recording.replay(drawing)
    return " ".join(boxes), drawing.getCommands()


def candidates(cache, queries):
    for version, name, expected in PINS:
        path = cache / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"unexpected input {name}")
        with TTCollection(path, lazy=True) as fonts:
            seen = set()
            memo = {}
            for f in fonts.fonts:
                region = f["name"].getDebugName(1).rsplit(" ", 1)[-1]
                if region not in {"JP", "KR", "SC", "TC", "HK"} or region in seen:
                    continue
                seen.add(region)
                cmap = f.getBestCmap()
                uvs = {
                    (cp, vs): g or cmap[cp]
                    for t in f["cmap"].tables
                    if t.format == 14
                    for vs, rows in t.uvsDict.items()
                    for cp, g in rows
                }
                gs = f.getGlyphSet()
                for i, seq in enumerate(queries):
                    glyph = cmap.get(seq[0]) if len(seq) == 1 else uvs.get(seq)
                    if glyph and glyph not in memo:
                        memo[glyph] = measure(gs[glyph])
                    boxes, d = memo.get(glyph, ("", ""))
                    yield i, version, region, glyph or "-", boxes, d


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache", type=Path)
    p.add_argument("characters", nargs="+", type=codes)
    p.add_argument("--sheet", type=Path)
    args = p.parse_args()
    output = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    output.writerow(
        ["sequence", "version", "region", "cid", "contours_0_based_xMin_yMin_xMax_yMax"]
    )
    cells = {}
    for i, version, region, glyph, boxes, d in candidates(args.cache, args.characters):
        points = " ".join(f"U+{cp:04X}" for cp in args.characters[i])
        output.writerow([points, version, region, glyph, boxes])
        cells.setdefault((version, region), []).append((points, glyph, d))
    if args.sheet:
        w = 190 * len(cells)
        h = 220 * len(args.characters)
        data = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
            '<rect width="100%" height="100%" fill="white"/>',
        ]
        for i, ((v, reg), examples) in enumerate(cells.items()):
            for j, (key, cid, d) in enumerate(examples):
                title = html.escape(f"{v} {reg} {cid}")
                data.extend(
                    [
                        f'<g transform="translate({i * 190} {j * 220})" fill="#192d2b">',
                        f'<text x="9" y="18" font-family="monospace" font-size="13">{title}</text>',
                        f'<path d="{d}" transform="translate(7 171) scale(.172 -.172)"/>'
                        if d
                        else "",
                        f'<text x="9" y="210" font-family="monospace" font-size="12">{key}</text></g>',
                    ]
                )
        args.sheet.write_text("\n".join(data + ["</svg>", ""]), encoding="utf-8")


if __name__ == "__main__":
    main()
