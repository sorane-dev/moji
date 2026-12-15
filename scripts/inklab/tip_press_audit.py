"""Check the proof as a whole against the original layers and a paired font.

The contact reference is the untouched KAGE print, not the pre-adjusted
stock. Inspect every pair belonging to different strokes on two grids.
"""

from argparse import ArgumentParser
from collections import Counter
from itertools import combinations
from pathlib import Path
from time import monotonic
import json

import cv2
import numpy as np
import pathops

from elastic_curves import render
from print_data import Face
from sources import ROOT, fonts, hash_of
from tip_audit import atlas, curve, decode, pair
from tip_wide import FONTS


def paths(raw, marks=None):
    parts, tags = raw
    changes = {}
    if marks is not None:
        for (layer, k, p, _), m in zip(marks, tags, strict=True):
            assert m[:2] == [layer, k]
            if p:
                changes[layer] = p
    results = []
    for i, (s, main, *other) in enumerate(parts):
        line = decode(main)
        if other:
            cap = changes.get(i) or decode(other[0])
            assert line[:2] == cap[-2:] and line[-2:] == cap[:2]
            line.extend(cap[2:])
        results.append((s, line))
    return results


def check(current, altered, integer):
    def contours(data):
        dst = {}
        for s, line in data:
            dst.setdefault(s, []).append(curve(line, integer))
        return dst

    def value(ink, m, n):
        return max(pair(a, b) for a in ink[m] for b in ink[n])

    left, right = contours(current), contours(altered)
    assert left.keys() == right.keys()
    count, skipped = 0, 0
    reports = []
    for m, n in combinations(left, 2):
        try:
            before, after = value(left, m, n), value(right, m, n)
        except pathops.PathOpsError:
            skipped += 1
            continue
        count += 1
        if (before > 0.25) != (after > 0.25):
            reports.append([m, n, round(before, 6), round(after, 6)])
    return count, skipped, reports


def proof(parts, side):
    points, tags, ends = [], [], []
    for _, v in parts:
        points.extend(v[:2])
        tags.append(1)
        t = 2
        while t < len(v):
            m = v[t]
            points.extend(v[t + 1 : t + 1 + 2 * m])
            tags.extend([1] if m == 1 else [2, 2, 1])
            t += 1 + 2 * m
        ends.append(len(tags) - 1)
    xy = np.floor(np.array(points).reshape(-1, 2) + 0.5)
    return render(xy * 0.128, np.array(tags, np.uint8), np.array(ends, np.int16), side)


def paper(alpha):
    # Stable *count* of closed white components at one specific size.
    im = (alpha < 128).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(im, connectivity=4)
    good = stats[:, 4] >= 4
    good[0] = False
    for v in labels[0], labels[-1], labels[:, 0], labels[:, -1]:
        good[v] = False
    return int(good.sum())


def print_fit(im, ref):
    ink = im.mean() / 255
    counters = paper(im)
    if ref is None:
        return [ink, counters, 0, 0, 0]
    target = ref.mean() / 255
    overlap = np.minimum(im, ref).sum() / np.maximum(im, ref).sum()
    return [ink, counters, abs(ink - target), overlap, abs(counters - paper(ref))]


def rows(folder, name):
    draft = folder / (name + ".jsonl")
    ends = folder / (name + ".ink.jsonl")
    meta = json.loads(draft.with_suffix(".json").read_text())
    brush = json.loads(ends.with_suffix(".json").read_text())
    assert hash_of(draft) == brush["parent"] == meta["sha"]
    assert hash_of(ends) == brush["sha"] and not meta["failures"]
    with draft.open() as a, ends.open() as b:
        for (c, raw, stats), (letter, decisions) in zip(
            map(json.loads, a), map(json.loads, b), strict=True
        ):
            assert c == letter
            yield c, raw, decisions, stats


def frame_rows(folder, name):
    doc = json.loads((folder / (name + ".frame.json")).read_text())
    ink = json.loads((folder / (name + ".ink.json")).read_text())
    assert doc["pen"] == ink["sha"] and doc["hand"] == name
    entries = {c: (a, b) for c, a, b in doc.pop("decisions")}
    assert len(entries) == ink["n"]
    return entries, doc


def place_arc(p, layout):
    s, dx, dy = layout[:3]
    tmp = [p[0] * s + dx, p[1] * s + dy]
    i = 2
    while i < len(p):
        n = p[i]
        tmp.append(n)
        i += 1
        for j in range(n):
            tmp.extend((p[i] * s + dx, p[i + 1] * s + dy))
            i += 2
    return tmp


def place(parts, layout):
    if layout == [1, 0, 0]:
        return parts
    return [(j, place_arc(p, layout)) for j, p in parts]


def edges(parts, integer):
    all_bounds = [curve(p, integer).bounds for _, p in parts]
    l, u, r, b = zip(*all_bounds)
    return [min(l), min(u), 1000 - max(r), 1000 - max(b)]


def audit(o):
    cv2.setNumThreads(1)
    start = monotonic()
    name, sans = FONTS[o.face]
    folder = o.root / "nibs/press" / o.dest
    real = Face(fonts(o.root)[name], 128)
    pages = {k: dict(checked=0, skipped=0, flags={}) for k in ("screen", "integer")}
    pages.update(strokes=0, extrapolated=0)
    presses, outcomes, scores = Counter(), Counter(), []
    examples = rows(folder, name)
    if o.placed:
        positions, pages["frame"] = frame_rows(folder, name)
        pages.update(overflow=0, margin=[1000] * 4, marginOTF=[1000] * 4, manual=[])
    for i, (line, job) in enumerate(zip(atlas(o.root, True), examples, strict=True)):
        c, style = json.loads(line)
        assert c == job[0]
        _, raw, ends, stats = job
        assert stats["levels"] == 8
        presses.update(stats["strength"])
        outcomes.update(t[3] for t in ends)
        source = paths(style[int(sans)])
        final = paths(raw, ends)
        body = paths(raw)
        if o.placed:
            a, b = positions[c]
            pages["overflow"] += int(min(edges(final, False)) < 0)
            body, final = place(body, a), place(final, b)
            for key, grid in [("margin", False), ("marginOTF", True)]:
                gap = edges(final, grid)
                pages[key] = list(map(min, pages[key], gap))
            if len(b) > 3:
                pages["manual"].append(c)
        pages["strokes"] += len(stats["strength"])
        pages["extrapolated"] += int(stats["extrapolated"])
        for s in ["screen", "integer"]:
            n, bad, flags = check(source, final, s == "integer")
            pages[s]["checked"] += n
            pages[s]["skipped"] += bad
            if flags:
                pages[s]["flags"][c] = flags
        goal = real.draw(c)
        summary = [print_fit(proof(p, 128), goal) for p in (source, body, final)]
        scores.append([ord(c), int(goal is not None), *np.ravel(summary)])
        if (i + 1) % 500 == 0:
            print(
                name,
                i + 1,
                *(len(pages[s]["flags"]) for s in ("screen", "integer")),
                round(monotonic() - start, 1),
                flush=True,
            )
        if o.limit and i + 1 >= o.limit:
            break
    pages.update(
        count=len(scores), strengths=presses, attempts=outcomes, refs=hash_of(fonts(o.root)[name])
    )
    prefix = name + ("-placed" if o.placed else "") + ("-quick" if o.limit else "")
    out = folder / (prefix + "-audit.json")
    out.write_text(json.dumps(pages, allow_nan=False, ensure_ascii=False, indent=1) + "\n")
    np.save(folder / (prefix + "-prints.npy"), np.stack(scores))
    print(len(scores), pages["strokes"], presses, outcomes)
    print(*(len(pages[s]["flags"]) for s in ("screen", "integer")), round(monotonic() - start, 1))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dest", default="browser")
    p.add_argument("--face", type=int, required=True)
    p.add_argument("--placed", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    audit(p.parse_args())
