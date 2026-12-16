#!/usr/bin/env python3
"""Illustrate GJ006562 with actual contours and checked browser pixels."""

import argparse
import logging
from hashlib import sha256
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np
from finish_plan import require
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from trial_catalog import FACES, hashfile
from trial_review import DEFAULT, evidence, priority


def glyph(path, name, code):
    with TTFont(path, lazy=True) as f:
        require(f.getBestCmap()[code] == name, "different assignment")
        bars = f.getGlyphSet()
        size = 200 / f["head"].unitsPerEm
        t = (size, 0, 0, -size, 0, size * f["hhea"].ascent)
        pen = SVGPathPen(bars, ntos=lambda z: f"{z:.4f}".rstrip("0").rstrip("."))
        bars[name].draw(TransformPen(pen, t))
        return pen.getCommands()


def strip(archive, web, hand, label, trial):
    pixels = archive[f"{hand}-{label}-{trial}"]
    require(
        sha256(pixels.tobytes()).hexdigest()
        == web["controls"][hand + "/" + label][trial]["ink"],
        "browser or volume changed",
    )
    offset = 0
    result = {}
    for size in range(9, 19):
        for cp in web["codepoints"]:
            side = size + 6
            result[cp, size] = pixels[offset : offset + side * side].reshape(side, side)
            offset += side * side
    require(len(pixels) == offset, "strip size")
    return result


def paths(root, proof, hand, label):
    for i, h in enumerate(proof["prints"][hand + "/" + label]["files"]):
        path = root / str(i) / hand / (label + "." + FACES[label][0])
        require(hashfile(path) == h, "trial volume changed")
        yield path


INK, SOFT, BRICK, FERN = "#132f33", "#455f60", "#a33821", "#04635e"


def caption(x, y, size, text, fill=INK, weight=500, serif=False, anchor="start"):
    family = "serif" if serif else "sans"
    return f'<text x="{x}" y="{y}" class="{family}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escape(text)}</text>'


def pixels(tile, x, y, step):
    """Encode density as neutral grey without lightening or interpolating ink."""
    rows = [
        f'<g shape-rendering="crispEdges" transform="translate({x} {y}) scale({step})">'
    ]
    for i, j in zip(*np.nonzero(tile), strict=True):
        v = format(255 - int(tile[i, j]), "02x")
        rows.append(f'<path d="M{j} {i}h1v1h-1Z" fill="#{v * 3}"/>')
    return "".join(rows) + "</g>"


def plate(root, src, out):
    cases, table, web = evidence(src)
    chrome = web["chromium"]
    rev = {r["id"]: r for r in priority(table, web)}
    trials = [r for r in table["cases"] if r["id"].startswith("GJ006562-")]
    require([r["batch"] for r in trials] == [1, 2], "changed trials")
    a, b = [cases[r["id"]]["change"] for r in trials]
    require(
        a["before"] == b["before"]
        and [s.split(":")[-1] for s in (a["before"], a["after"], b["after"])]
        == ["150", "149", "148.5"],
        "different edits",
    )
    require(
        not rev[a["id"]]["flags"] and rev[b["id"]]["flags"] == ["small"],
        "update the verdict",
    )
    cp = int(a["cp"].removeprefix("U+"), 16)
    drawn = [
        glyph(path, "gj006562", cp)
        for path in paths(root / "alternatives", table, "regular", "ttf")
    ]
    with np.load(root / "chromium.npz", allow_pickle=False) as tiles:
        raw = np.array(
            [strip(tiles, chrome, "medium", "ttf", i)[cp, 12] for i in range(3)]
        )
    require(all(t[3:-3, 3:-3].sum() == t.sum() for t in raw), "ink in margins")
    cells = raw[:, 3:-3, 3:-3].astype(int)
    diff = abs(cells - cells[0])
    rows = [
        """<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 1120 862" width="1120" height="862" role="img" aria-labelledby="title desc" lang="ja">
<title id="title">同じ縦画の終点を1と1.5縮めて比較</title>
<desc id="desc">GJ006562 の下の囲みに注目。両案とも白が開く。12ピクセルの中太では1.5縮めた案に、上の画まで移動する様子が見られる。</desc>
<style>.serif{font-family:"Noto Serif CJK JP","Yu Mincho",serif}.sans{font-family:"Noto Sans CJK JP","Yu Gothic",sans-serif}</style>
<rect width="1120" height="862" fill="#f8f6ef"/>
<path d="M42 37h36" stroke="#a33821" stroke-width="5"/>""",
        caption(92, 44, 17, "外字の試し刷り　　GJ006562　　文選明朝", BRICK, 700),
        caption(40, 105, 38, "縦画の先を、あと0.5だけ縮めると", INK, 700, True),
        caption(
            42,
            146,
            19,
            "下の囲みと横画の間を開ける。二つの案を、小さな活字でも比べる。",
            SOFT,
        ),
        '<path d="M42 178H1078M42 494H1078M42 785H1078" stroke="#b6c4bd"/>',
        caption(42, 220, 19, "囲みの左足", INK, 700),
        caption(42, 250, 16, "標準 ・ TTF", SOFT),
        f'<g transform="translate(39 270) scale(.91)"><path fill="{INK}" d="{drawn[0]}"/><rect x="32" y="132" width="52" height="46" fill="none" stroke="{BRICK}" stroke-width="2.3"/></g>',
        caption(42, 535, 19, "小さな活字", INK, 700),
        caption(42, 565, 16, "中太 ・ TTF", SOFT),
        caption(42, 596, 16, "Chrome 12 px", SOFT),
        caption(42, 627, 16, "1画素を16倍に拡大", SOFT),
        caption(42, 689, 16, "上半分の濃度差", SOFT, 600),
        caption(42, 715, 15, "原稿との絶対差の和", SOFT),
        caption(42, 741, 15, "各画素 0〜255", SOFT),
    ]
    for i, center in enumerate([369, 646, 923]):
        color = [INK, FERN, BRICK][i]
        rows.extend(
            [
                caption(
                    center,
                    219,
                    22,
                    ["元の原稿", "1 縮める", "1.5 縮める"][i],
                    color,
                    700,
                    False,
                    "middle",
                ),
                f'<rect x="{center - 129}" y="238" width="258" height="237" rx="2" fill="#fff" stroke="#d3d8cc"/>',
                f'<svg x="{center - 113}" y="248" width="226" height="184" viewBox="32 132 52 46" overflow="hidden"><path d="{drawn[i]}" fill="#172a2b"/></svg>',
                caption(
                    center,
                    461,
                    17,
                    ["終点 150　接触", "終点 149　離れる", "終点 148.5　離れる"][i],
                    color,
                    600,
                    False,
                    "middle",
                ),
                f'<rect x="{center - 129}" y="519" width="258" height="248" rx="2" fill="#fff" stroke="#d3d8cc"/>',
                pixels(cells[i], center - 96, 531, 16),
                caption(
                    center,
                    752,
                    19,
                    "比較の基準" if not i else f"濃度差　{int(diff[i, :6].sum()):,}",
                    color,
                    600,
                    False,
                    "middle",
                ),
            ]
        )
    rows.extend(
        [
            caption(
                42,
                820,
                18,
                "1 縮めた案を先に目視する。上の「羽」の形と、左足の先の尖りは別に確かめたい。",
                INK,
                600,
            ),
            caption(1078, 821, 16, "未承認", BRICK, 700, False, "end"),
            "</svg>",
        ]
    )
    out.write_text("\n".join(rows) + "\n")


if __name__ == "__main__":
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--evidence", type=Path, default=DEFAULT)
    a = p.parse_args()
    plate(a.folder, a.evidence, a.out)
