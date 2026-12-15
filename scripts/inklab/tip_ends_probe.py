"""Where the change in a falling stroke's apparent tip comes from.

Select the same cuts used by tip_press_report. Preserve the complete
97-point arc as well as the vector before font rounding. An argmax can
jump across a nearly flat end plate. Compare to the two flanks and
to the visual centre of the outer rim without dropping the old metric.
"""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from sources import ROOT
from tip_audit import decode
from tip_compare import Cast
from tip_editor_score import samples
from tip_practice_eval import new_targets
from tip_practice_gallery import read
from tip_press_audit import frame_rows, place_arc, rows
from tip_wide import FONTS


def collect(root, dest, source, j):
    folder = root / "nibs/press" / dest
    name = FONTS[j][0]
    q = np.load(folder / (name + "-metrics.npz"))
    tags = q["tags"]
    reg, _ = frame_rows(folder, name)
    ref, g, goal, *_ = new_targets(root, name)
    codes = tags[:, 5].astype(int)
    assert np.array_equal(ref[codes, 0], tags[:, 0])
    bank, _ = read(root / "nibs/practice", name)
    wanted = {(cp, s, k) for cp, _, k, s, *_ in tags}
    seen = {}
    for c, (parts, marks), decisions, _ in rows(folder, name):
        place = reg[c][1]
        scale, dx, dy = place[:3]
        for (layer, k, alt, act), mark in zip(decisions, marks, strict=True):
            stroke, _, path = parts[layer]
            key = (ord(c), stroke, k)
            if key not in wanted:
                continue
            f = np.asarray(mark[2], float)
            f[:4] *= scale
            f[:2] += [dx, dy]
            arc = place_arc(alt or decode(path), place)
            seen[key] = (f, *samples(arc, f[:2], k), act)
    assert set(seen) == wanted
    pen, patterns, body, status = [], [], [], []
    for cp, _, k, s, i, r in tags:
        layer = source.tags[i, 3]
        _, anchor, _, _, (prev, _), _ = bank[cp, layer]
        pen.append(samples(prev, anchor, k)[1])
        f, a, b, act = seen[cp, s, k]
        body.append(f)
        patterns.append((a, b))
        status.append(act)
    a, b = np.asarray(patterns).transpose(1, 0, 2, 3)
    curves = {
        "old": np.asarray(pen),
        "floating": a,
        "now": b,
        "ref": goal[codes],
        "f": np.stack(body),
        "g": g[codes],
        "orig": source.feat[tags[:, 4]],
        "reason": status,
        "tags": tags,
    }
    np.savez(folder / (name + "-ends.npz"), **curves)
    print(name, len(tags), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--dest", default="column")
    a = p.parse_args()
    s = Cast(a.root / "nibs/wide")
    for j in [2, 0, 3, 1]:
        collect(a.root, a.dest, s, j)
