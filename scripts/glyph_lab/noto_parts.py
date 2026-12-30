"""Pinned Noto CJK JP sources and hand-selected controls for Bunsen Study."""

from __future__ import annotations

import hashlib
from pathlib import Path

import freetype as ft
import pathops
import uharfbuzz as hb
from fontTools.pens.recordingPen import RecordingPen, replayRecording
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[2]
HASHES = {
    "Sans": "b76b0433203017ca80401b2ee0dd69350349871c4b19d504c34dbdd80541690a",
    "Serif": "5d9c31a059600193c9d7968a998bde886ccdc77e934006ad243b41794c496a7d",
}
# Both styles use the same drawing plan. Contour order and spacing are
# style-specific. Controls never replace the real drawings.
ADDITIONS = {"𠮭": ("叫", "的"), "𣳘": ("清", "丗")}
CONTROLS = {
    "𠮧": ("叩", "刊"),
    "清": ("涌", "情"),
    "村": ("相", "封"),
    "時": ("暗", "持"),
}

# Each record is (contour IDs, x offset) for the left and right sources.
PARTS = {
    "Sans": {
        "𠮧": (((0, 1), 39), ((0, 1), -33)),
        "𠮭": (((1, 2), -8), ((0, 4), 6)),
        "𣳘": (((0, 1, 2), 0), ((0, 1, 2), 0)),
        "清": (((0, 1, 2), 0), ((3, 4, 5, 6), 12)),
        "村": (((4,), 0), ((0, 1), -9)),
        "時": (((7, 8, 9), -6), ((0, 1), 12)),
    },
    "Serif": {
        "𠮧": (((1, 2), 28), ((0, 1), -42)),
        "𠮭": (((1, 2), -14), ((0, 4), 9)),
        "𣳘": (((0, 1, 2), 0), ((0, 1, 2), 0)),
        "清": (((0, 1, 2), 0), ((3, 4, 5, 6), 9)),
        "村": (((4,), 0), ((0, 1), -6)),
        "時": (((6, 7, 8), -16), ((0, 1, 2), 14)),
    },
}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def original(folder, style):
    path = folder / f"Noto{style}CJK-Regular.ttc"
    check(sha(path) == HASHES[style], f"Unexpected {path}")
    f = TTFont(path, fontNumber=0, lazy=True, recalcTimestamp=False, recalcBBoxes=False)
    check(f["name"].getDebugName(1) == f"Noto {style} CJK JP", "JP face expected")
    check(
        f["head"].unitsPerEm == 1000 and f["OS/2"].usWeightClass == 400,
        "Regular expected",
    )
    return f


def contours(f, c):
    return rings(f.getGlyphSet()[f.getBestCmap()[ord(c)]])


def rings(glyph):
    p = RecordingPen()
    glyph.draw(p)
    out = []
    for command, args in p.value:
        if command == "moveTo":
            out.append([])
        out[-1].append((command, args))
    check(all(path[-1] == ("closePath", ()) for path in out), "Unclosed contour")
    return out


def spacing(style, x, y):
    """Narrow 丗 by moving the three uprights intact. Only the spaces shrink."""
    if style == "Sans":
        return x + (
            275
            if x < 150
            else 215
            if x < 350
            else 137
            if x < 600
            else 58
            if x < 890
            else 12
        )
    return x + (
        297
        if x < 150
        else 191
        if x < 350
        else 116
        if x < 650
        else 37
        if x < 829 or y > 750
        else 16
    )


def assemble(f, style, c):
    halves = []
    for donor, (indices, dx) in zip(
        (ADDITIONS | CONTROLS)[c], PARTS[style][c], strict=True
    ):
        source = contours(f, donor)
        if donor == "的":
            # U+20BAD has a horizontal stroke inside 勹. Use only that
            # stroke from the alternate. Its Sans outer path includes 白.
            alt = unicode_map(f)[ord("的"), 0xE0101]
            source[0] = rings(f.getGlyphSet()[alt])[0]
        ops = []
        for j in indices:
            for command, args in source[j]:
                pts = tuple(
                    (spacing(style, x, y) if donor == "丗" else x + dx, y)
                    for x, y in args
                )
                ops.append((command, pts))
        halves.append(ops)
    paths = []
    for ops in halves:
        p = pathops.Path()
        replayRecording(ops, p.getPen())
        check(p.area > 0, f"Empty {c}")
        paths.append(p)
    both = pathops.op(*paths, pathops.PathOp.INTERSECTION)
    check(not both.area, f"Joined components at {c} ({style})")
    return halves


def unicode_map(font):
    cmap = font.getBestCmap()
    return {
        (cp, sel): n or cmap[cp]
        for t in font["cmap"].tables
        if t.format == 14
        for sel, rows in t.uvsDict.items()
        for cp, n in rows
    }


def signature(face, gid):
    face.load_glyph(
        gid, ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP
    )
    o = face.glyph.outline
    return o.points, o.tags, o.contours


def shape(font, order, seq, direction):
    buf = hb.Buffer()
    buf.add_codepoints(list(seq))
    buf.guess_segment_properties()
    buf.direction = direction
    buf.language = "ja"
    hb.shape(font, buf)
    return [
        (order[g.codepoint], p.x_advance, p.y_advance, p.x_offset, p.y_offset)
        for g, p in zip(buf.glyph_infos, buf.glyph_positions, strict=True)
    ]


def notices(folder, out):
    credits = []
    for style in HASHES:
        with original(folder, style) as f:
            names = f["name"]
            credits.append(f["CFF "].cff.topDictIndex[0].Notice)
            credits.extend(
                names.getDebugName(i) for i in (1, 5, 0, 7, 8, 9, 10, 11, 12, 13, 14)
            )
            credits.append("")
    credits.extend(
        [
            "Additional attribution from the Debian fonts-noto-cjk package (Files: *):",
            "Copyright: 2010-2012, Google Corporation",
            "",
            "Modifications (c) 2026 moji contributors. SIL Open Font License, Version 1.1.",
            "Combined Japanese glyphs and components with Bunsen KAGE v0.14.0,",
            "renamed fonts and updated mappings, metrics and metadata.",
        ]
    )
    (out / "NOTICE.txt").write_text("\n".join(credits) + "\n", encoding="utf8")
    (out / "OFL.txt").write_bytes((ROOT / "OFL.txt").read_bytes())
