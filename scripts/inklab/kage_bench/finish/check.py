"""Independent readback of exported TTF/CFF, including original fallback cases."""

import csv
import itertools
import json
from argparse import ArgumentParser

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont
from sources import hash_of

from ..sfnt import CHECK
from ..signals import TAGS, lines
from ..weight.family import draw
from ..weight.read import changed
from .fonts import DEST, LAB, RESPONSE, VARIANTS, ZIP, controls, font, params
from .port import BINARY

MODES = ("ttf", "cff")
VOLUMES = ("MJ", "GJ")


def count_changes(old, new):
    def data(face):
        raw = face.reader["glyf"]
        where = face["loca"].locations
        return [raw[a:b] for a, b in itertools.pairwise(where)]

    src, dst = data(old), data(new)
    assert all(bool(a) == bool(b) for a, b in zip(src, dst, strict=True))
    return sum(a != b for a, b in zip(src, dst, strict=True))


def verify(name, volume):
    opt = params(name)
    label = opt["weight"]
    style = opt["finish"].title()
    path = font(name, volume, "ttf")
    source = controls(name, volume, "ttf")
    stats = json.loads((DEST / (name + "-files.json")).read_text())
    assert stats["archive"] == hash_of(ZIP) and stats["binary"] == hash_of(BINARY)
    assert stats["files"][path.name]["sha"] == hash_of(path)
    if name == "default":
        assert hash_of(path) == hash_of(source)
        return {"exact": True}
    cff = font(name, volume, "cff")
    assert stats["files"][cff.name]["sha"] == hash_of(cff)
    with (
        TTFont(path, checkChecksums=2) as t,
        TTFont(cff, checkChecksums=2) as c,
        TTFont(source) as s,
    ):
        assert c.getGlyphOrder() == t.getGlyphOrder() == s.getGlyphOrder()
        assert t.reader["cmap"] == s.reader["cmap"]
        for tag in CHECK:
            assert t.reader[tag] == c.reader[tag], tag
        changes = count_changes(s, t)
        for tag in ("hmtx", "vmtx"):
            assert [t[tag].metrics[k][0] for k in t.getGlyphOrder()] == [
                s[tag].metrics[k][0] for k in s.getGlyphOrder()
            ]
        weight = {"light": 300, "regular": 400, "medium": 500}[label]
        assert t["OS/2"].usWeightClass == weight

        def text(i):
            return t["name"].getDebugName(i)

        family = text(16) or text(1)
        sub = text(17) or text(2)
        assert sub == label.title()
        if style != "Original":
            assert family.endswith(" " + style)
        else:
            assert not changes
        assert c["CFF "].cff.fontNames == [text(6)]
        assert t["maxp"].numGlyphs == {"MJ": 60787, "GJ": 9422}[volume]
        uvs = [q for q in t["cmap"].tables if q.format == 14]
        seq = sum(len(v) for tab in uvs for v in tab.uvsDict.values())
        return {
            "changed": changes,
            "encoded": len(t.getGlyphOrder()) - 1,
            "weight": weight,
            "family": family,
            "style": sub,
            "ivs": seq,
            "cmap": len(t.getBestCmap()),
            "ttf": path.stat().st_size,
            "cff": cff.stat().st_size,
        }


def audits(name, mode):
    opt = params(name)
    cohort = opt["weight"]
    if cohort == "regular":
        control = LAB / "gj" / (mode + "-reg")
    else:
        control = RESPONSE / "fonts/balanced" / cohort / mode

    def get(prefix):
        letters = lines(prefix.with_suffix(".jsonl"))
        with prefix.with_suffix(".tsv").open() as f:
            q = list(csv.DictReader(f, delimiter="\t"))
        pairs = [
            (r["base"], r["a"], r["b"], r["left"], r["right"], r["ref"]) for r in q
        ]
        topo = np.asarray([[row["topology"][t] for t in TAGS] for row in letters])
        alerts = np.asarray([r["collapsed"] == "true" for r in q])
        return (
            [r["name"] for r in letters],
            pairs,
            topo,
            alerts,
            np.array([r["iou"] for r in letters]),
        )

    keys, pairs, base, ivs, iou0 = get(control)
    newer, present, after, alerts, iou1 = get(DEST / name / mode)
    assert (
        keys == newer and pairs == present and len(keys) == 2706 and len(pairs) == 8261
    )
    beforeBad = base.any(1)
    afterBad = after.any(1)
    return {
        "flags": changed(beforeBad, afterBad),
        "categories": {
            t: changed(base[:, k] > 0, after[:, k] > 0) for k, t in enumerate(TAGS)
        },
        "ivs": changed(ivs, alerts),
        "count": len(keys),
        "variants": len(pairs),
        "bases": len({r[0] for r in pairs}),
        "beforeIoU": float(iou0.mean()),
        "afterIoU": float(iou1.mean()),
        "fixed": [keys[j] for j in np.flatnonzero(beforeBad & ~afterBad)],
        "added": [keys[j] for j in np.flatnonzero(afterBad & ~beforeBad)],
        "newPairs": [pairs[j][:3] for j in np.flatnonzero(alerts & ~ivs)],
        "resolvedPairs": [pairs[j][:3] for j in np.flatnonzero(ivs & ~alerts)],
    }


def run(name):
    entries = {v: verify(name, v) for v in VOLUMES}
    print(name, entries, flush=True)
    quality = {}
    if params(name)["finish"] != "original":
        for fmt in MODES:
            info = audits(name, fmt)
            print(name, fmt, info["flags"], info["ivs"], flush=True)
            quality[fmt] = info
    (DEST / (name + "-check.json")).write_text(
        json.dumps({"entries": entries, "quality": quality}, indent=1) + "\n"
    )


def order(volume, mode):
    paths = [font(name, volume, mode) for name in ("book-light", "book", "book-medium")]
    with TTFont(paths[1]) as h:
        labels = h.getGlyphOrder()
    faces = [ft.Face(str(s)) for s in paths]
    for f in faces:
        assert f.num_glyphs == len(labels)
        f.set_pixel_sizes(0, 192)
    ink = np.zeros((len(labels) - 1, 3), dtype=np.int64)
    examples = []
    for i in range(1, len(labels)):
        if i % 10000 == 0:
            print(volume, mode, i, flush=True)
        v = [draw(f, i) for f in faces]
        ink[i - 1] = v
        if max(v) > 0 and (v[0] <= 0 or v[1] <= v[0] or v[2] <= v[1]):
            big = []
            for f in faces:
                f.set_pixel_sizes(0, 512)
                big.append(draw(f, i))
                f.set_pixel_sizes(0, 192)
            examples.append({"gid": i, "key": labels[i], "ink": v, "big": big})
    margin = np.diff(ink, axis=1).min(1)
    empty = ink.max(1) == 0
    data = {
        "checked": len(ink),
        "empty": int(empty.sum()),
        "inOrder": int((margin > 0).sum()),
        "reversedAt192": int((margin < 0).sum()),
        "equalAt192": int(((margin == 0) & ~empty).sum()),
        "reversedAt512": sum(bool(min(np.diff(v["big"])) < 0) for v in examples),
        "blanked": int(((ink.min(1) == 0) & ~empty).sum()),
        "samples": examples,
        "sha": [hash_of(path) for path in paths],
        "freetype": ft.version(),
    }
    print(
        volume,
        mode,
        {k: v for k, v in data.items() if k not in ("sha", "samples")},
        examples[:2],
        flush=True,
    )
    (DEST / ("order-" + volume + "-" + mode + ".json")).write_text(
        json.dumps(data, indent=1) + "\n"
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("what", nargs="+", choices=[*VARIANTS, "order"])
    args = p.parse_args()
    for what in args.what:
        if what == "order":
            for v in VOLUMES:
                for m in MODES:
                    order(v, m)
        else:
            run(what)
