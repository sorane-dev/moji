"""Weak directions and positions, for reading training and support prints only.

KanjiVG © Ulrich Apel and contributors, CC BY-SA 3.0. A separate KAGE
program is used for anonymous context. No KanjiVG paths are rendered.
"""

import json

import numpy as np

from sources import ROOT, fonts, hash_of
from tip_exchange import DEV, KNOWN
from tip_labels import CHARS, ET, LABELS, TracePen, gunzip, parse_path, sample_line
from tip_practice_inputs import panel
from tip_wide import FONTS

DOTS = "立父斧終谷必然恋糸示貝寒火少術烈"
RISES = "化元孔宅礼巻己皆旨熊頃紫悪想忠念"
AXES = np.array([[-1.0, 0], [0, -1.0], [0, 1.0], [2**-0.5, -(2**-0.5)]])


def read_card(root):
    card = panel(root) + DOTS + RISES
    assert len(card) == len(set(card)) == 64 and set(card[32:]) <= set(CHARS["train"])
    assert set(card).isdisjoint(CHARS["test"] + CHARS["val"] + CHARS["extra"])
    return card


def values(xs, n=2):
    return [round(float(x), n) for x in xs]


def entries(i, t, pts):
    kinds = (
        [0]
        if t in "㇐㇆㇇㇕㇖"
        else [1, 2]
        if t == "㇑"
        else [1]
        if t in "㇚㇟㇙"
        else [3]
        if t == "㇒"
        else []
    )
    if not kinds:
        return
    v = sample_line(pts, 32) * (1000.0 / 109)
    for k in kinds:
        p = v[::-1] if k == 2 else v
        along = (p[0] - p) @ AXES[k]
        length = along.max()
        if length < [66, 78, 78, 115][k]:
            continue
        near = p[np.argmin(abs(along - min(length * 0.75, 120)))]
        tangent = p[0] - near
        norm = np.linalg.norm(tangent)
        if norm < 24 or tangent @ AXES[k] < norm * [0.915, 0.935, 0.935, 0.835][k]:
            continue
        yield [i, k, *values([*p[0], length, *list(tangent / norm)])]


def corner(i, t, pts):
    path = sample_line(pts, 65) * (1000.0 / 109)
    a = np.argmax(path[:, 0] - 0.88 * path[:, 1])
    if not 2 <= a <= 62:
        return
    x, y = path[a]
    width = x - path[0, 0]
    after = path[a:]
    span = (after[:, 1] - y).max()
    if min(width, span) < 50:
        return
    near = after[np.argmin(abs(after[:, 1] - y - min(90, 0.65 * span)))]
    drift = (x - near[0]) / max(24, near[1] - y)
    return [i, "㇕㇇㇆".index(t), *values([x, y, width, span, drift], 3)]


def boxes(traces, corners):
    for i, k, _, _, width, span, _ in corners:
        if i == 0 or k == 1:
            continue
        typ, p = traces[i - 1]
        if not typ or typ[0] not in "㇑㇒㇓":
            continue
        left = traces[i][1][0]
        if np.linalg.norm(left - p[0]) > 86 or p[-1, 1] - p[0, 1] < 70:
            continue
        yield [i, 0, *values([*((left + p[0]) / 2), width, span])]
        if k == 2 or typ[0] != "㇑":
            continue
        end = traces[i][1][-1]
        bars = []
        for j, (t, path) in enumerate(traces[i + 1 :], i + 1):
            if not t or t[0] != "㇐":
                continue
            f, g = path[[0, -1]]
            dx, dy = g - f
            if dx < 0.48 * width or abs(dy) > 0.36 * dx:
                continue
            d0, d1 = np.linalg.norm(f - p[-1]), np.linalg.norm(g - end)
            if max(d0, d1) > 119:
                continue
            bars.append((d0 + d1, j))
        if not bars:
            continue
        _, j = min(bars)
        f, g = traces[j][1][[0, -1]]
        yield [i, 1, *values([*f, width, span])]
        yield [i, 2, *values([*g, width, span])]


def clues(node):
    traces = []
    captions = []
    folds = []
    dots = []
    ups = []
    for i, tag in enumerate(node.iter("path")):
        typ = next((v for k, v in tag.attrib.items() if k.endswith("}type")), "")
        pen = TracePen()
        parse_path(tag.get("d"), pen)
        p = pen.points
        if len(p) < 2:
            traces.append(("", None))
            continue
        traces.append((typ, sample_line(p, 33) * (1000.0 / 109)))
        if not typ:
            continue
        t = typ[0]
        captions.extend(entries(i, t, p))
        if t in "㇕㇇㇆":
            q = corner(i, t, p)
            if q:
                folds.append(q)
        if t in "㇔㇒㇓㇑":
            a, b = np.array([p[0], p[-1]]) * (1000.0 / 109)
            dx, dy = b - a
            length = np.hypot(dx, dy)
            if (
                48 <= length <= 490
                and dy >= 10
                and (t == "㇔" or (dy <= 295 and length <= 320))
            ):
                dots.append([i, int(t != "㇔"), *values([*a, *b])])
        if t in "㇟㇃":
            xy = np.array(p) * (1000.0 / 109)
            x, y = xy.max(0)
            if y - xy[0, 1] >= 97:
                ups.append([i, int(t == "㇃"), *values([*xy[0], x, y, *xy[-1]])])
    return {
        "entries": captions,
        "folds": folds,
        "doors": list(boxes(traces, folds)),
        "dots": dots,
        "rises": ups,
    }


def make(root=ROOT):
    home = root / "nibs"
    dest = home / "craft"
    dest.mkdir(exist_ok=True)
    files = list((root / "sources/kanjivg").glob("kanjivg-*.xml.gz"))
    if len(files) != 1:
        raise ValueError("one KanjiVG release required")
    source = hash_of(files[0])
    targets = json.loads((home / "hints.json").read_text())
    if source != targets["kanjivg"]:
        raise ValueError("KanjiVG labels do not match")
    guides = {}
    with gunzip(files[0], "rb") as f:
        for _, node in ET.iterparse(f):
            if node.tag != "kanji":
                continue
            c = chr(int(node.get("id").split("_")[-1], 16))
            if c in LABELS:
                guides[c] = clues(node)
                guides[c]["ends"] = targets["hints"].get(c, [None, []])[1]
            node.clear()
    samples = read_card(root)
    paths = fonts(root)
    names = [n for n, _ in FONTS[:4]] + KNOWN + DEV
    controls = list(json.loads((home / "press/input.json").read_text())["card"])
    item = {
        "panel": samples,
        "sets": {k: CHARS[k] for k in ["val", "test", "train", "show"]},
        "source": source,
        "fonts": [[n, str(paths[n]), hash_of(paths[n])] for n in names],
        "builtins": [[n, str(paths[n]), hash_of(paths[n])] for n in controls],
        "guides": guides,
    }
    (dest / "plan.json").write_text(
        json.dumps(item, ensure_ascii=False, separators=(",", ":"))
    )
    print(
        len(guides),
        sum(len(g["ends"]) for g in guides.values()),
        len(names),
        len(controls),
    )


if __name__ == "__main__":
    make()
