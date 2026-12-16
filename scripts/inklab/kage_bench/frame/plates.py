"""Recorded, same-character comparisons of release candidates.

The selection set is also the measurement set here. Require improvement
over BOTH legacy and the earlier all-or-nothing choice, in both printed
formats. No reference outlines are copied into the plate.
"""

import json
import logging
import re
from collections import Counter

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from sources import hash_of

from .atlas import check, read
from .teacher import HOME

ROOT = HOME.parent
PANEL = "book-combined"
STEPS = ("next", "joint", "subset")


def volumes(root, fmt, policy="subset"):
    plan = root / "plans"
    for step in (*STEPS[:2], policy):
        folder = (
            root
            / "audit"
            / (step + "-" + fmt)
            / ("current" if step == "next" else PANEL)
        )
        manifest = read(folder / "quality_drawing.json")
        if step != "next":
            report = read(plan / step / (PANEL + "-check.json"))
            check(
                report["verified"]
                and hash_of(plan / step / (PANEL + ".json")) == report["sha256"],
                "stale plan",
            )
        yield folder, manifest


def stream(folder):
    with (folder / "quality_glyphs.jsonl").open() as f:
        yield from map(json.loads, f)


def recorded(root, fmt, policy="subset"):
    current = read(root / "plans" / policy / (PANEL + "-check.json"))
    joint = read(root / "plans/joint" / (PANEL + "-check.json"))
    fallbacks = read(root / "plans" / policy / (PANEL + ".json"))["subset"]
    inputs = list(volumes(root, fmt, policy))
    a, b, c = (
        current["measurements"][fmt][0],
        joint["audits"][1 if fmt == "ttf" else 2]["measurements"][-1],
        current["measurements"][fmt][-1],
    )
    check(
        all(
            g["compiled"] == manifest["compiled"]
            for g, (_, manifest) in zip((a, b, c), inputs, strict=True)
        ),
        "stale volume",
    )
    check(
        inputs[0][1]["references"]
        == inputs[1][1]["references"]
        == inputs[2][1]["references"],
        "mixed references",
    )
    observations = {}
    warnings = Counter()
    tracked = Counter()
    field = ("name", "cp", "gid", "source", "valid")
    for rows in zip(*(stream(folder) for folder, _ in inputs), strict=True):
        check(len({tuple(r[k] for k in field) for r in rows}) == 1, "misaligned glyphs")
        old, previous, new = rows
        if not old["valid"]:
            continue
        for i, r in enumerate(rows):
            tracked[i] += 1
            warnings[i] += bool(r["regions"])
        if old["source"] != "Ipamj" or not re.fullmatch(
            r"U\+[A-Fa-f0-9]{4,6}", old["cp"]
        ):
            continue
        if old["regions"] and previous["regions"] and not new["regions"]:
            key = old["name"]
            check(key not in observations, "ambiguous source")
            observations[key] = {
                "character": chr(int(old["cp"].removeprefix("U+"), 16)),
                "cp": old["cp"],
                "pen": fallbacks.get(key, "BookCombined"),
                "strokes": old["strokes"],
                "warnings": [r["regions"] for r in rows],
            }
    for i, entry in enumerate((a, b, c)):
        check(
            (tracked[i], warnings[i]) == (entry["valid"], entry["with_regions"]),
            "invalid volume counts",
        )
    return observations, (a, b, c)


def compare(root=ROOT, policy="subset"):
    results = {}
    found = []
    for fmt in ("ttf", "otf"):
        items, counts = recorded(root, fmt, policy)
        results[fmt] = counts
        found.append(items)
    shared = {}
    for name in sorted(set(found[0]) & set(found[1])):
        info = {k: v for k, v in found[0][name].items() if k != "warnings"}
        check(all(v == found[1][name][k] for k, v in info.items()), "mismatched proofs")
        shared[name] = {
            **info,
            **{
                f: table[name]["warnings"]
                for f, table in zip(results, found, strict=True)
            },
        }
    current = read(root / "plans" / policy / (PANEL + "-check.json"))
    joint = read(root / "plans/joint" / (PANEL + "-check.json"))
    return {
        "scope": "Regular. Columns are baseline, joint and selected proof. Warnings are regions at 128 px in the same audits used for selection. Examples are base MJ rows still flagged after joint and now clear in both formats. No inference about reader preference. Coordinates are half open, from top left.",
        "stages": ["next", "joint", policy],
        "counts": [{}, {"BookCombined": joint["accepted"]}, current["counts"]],
        "plans": [None, joint["sha256"], current["sha256"]],
        "measurements": results,
        "cleared": len(shared),
        "byPen": dict(Counter(v["pen"] for v in shared.values())),
        "cases": shared,
    }


def pull(font, ch, source=None):
    name = font.getBestCmap()[ord(ch)]
    if source is not None:
        check(name == "mj" + source.removeprefix("jmj-"), "different MJ glyph")
    gs = font.getGlyphSet()
    pen = SVGPathPen(gs)
    gs[name].draw(pen)
    return font["head"].unitsPerEm, font["OS/2"].sTypoAscender, pen.getCommands()


def proofs(root, report, fmt, letters, indices=(0, 1, 2)):
    out = {ch: [] for ch in letters}
    names = {r["character"]: k for k, r in report["cases"].items()}
    for index in indices:
        stage = report["stages"][index]
        tag = "-BookCombined" if index else ""
        path = root / "fonts" / stage / f"BunsenMincho{tag}-MJ.{fmt}"
        check(
            hash_of(path) == report["measurements"][fmt][index]["compiled"]["mj"],
            "stale font",
        )
        with TTFont(path, lazy=True) as f:
            for ch in letters:
                out[ch].append(pull(f, ch, names[ch]))
    return out


def image(info, x, y, size, box=(0, 0, 128), color="#12292c", height=None):
    em, asc, d = info
    l, t, w = box
    height = height or size
    return (
        f'<svg x="{x}" y="{y}" width="{size}" height="{height}" viewBox="{l} {t} {w} {w * height / size}" overflow="hidden">'
        f'<path fill="{color}" d="{d}" transform="scale({128 / em}) translate(0 {asc}) scale(1 -1)"/></svg>'
    )


def plate(root, report, ch="量"):
    src = next(v for v in report["cases"].values() if v["character"] == ch)
    x, y, r, b = src["ttf"][0][0]["rect"]
    side = max(r - x, b - y) + 14
    crop = ((x + r - side) / 2, (y + b - side) / 2, side)
    marks = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1064" height="566" viewBox="0 0 1064 566" role="img">',
        f"<title>{ch}　同じ原稿の中で仕上げを切り替える</title>",
        '<rect width="1064" height="566" fill="#f7f5ef"/>',
    ]

    def note(s, x, y, size, color="#183336"):
        marks.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-family="sans-serif" font-size="{size}">{s}</text>'
        )

    note("文選明朝　／　Regular", 32, 42, 20)
    ink = "#ac3618"
    teal = "#13635e"
    note("TTF の輪郭　／　警告の判定は 128 px", 710, 41, 16)
    for i, (item, label) in enumerate(
        zip(
            proofs(root, report, "ttf", [ch], (1, 2))[ch],
            ("併用を保留した形", "囲みの足だけを採用"),
            strict=True,
        )
    ):
        x = 32 + 507 * i
        tone = teal if i else ink
        marks.append(f'<rect x="{x}" y="68" width="492" height="458" fill="#fffefa"/>')
        note(label, x + 27, 111, 23, tone)
        left = x + 48
        scale = 224 / 128
        marks.append(image(item, x + 134, 125, 224))
        u, v, w = crop
        v += 0.35 * w
        marks.append(
            f'<rect x="{x + 134 + u * scale}" y="{125 + v * scale}" width="{w * scale}" height="{w * 123 / 396 * scale}" stroke="{tone}" fill="none" stroke-width="1.5"/>'
        )
        marks.append(image(item, left, 373, 396, (u, v, w), height=123))
    marks.append("</svg>")
    return "\n".join(marks) + "\n"


if __name__ == "__main__":
    logging.getLogger("fontTools.ttLib.tables._h_e_a_d").setLevel(logging.ERROR)
    report = compare()
    print(report["cleared"], report["byPen"], flush=True)
    (HOME / "selection.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1) + "\n"
    )
    (HOME / "selection.svg").write_text(plate(ROOT, report))
