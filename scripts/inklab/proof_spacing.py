"""Which mergers in a printed draft can be explained within one IDS layer?

Print each layer on a separate sheet. Test each for a disagreement with
the ink islands in the complete reference. Misregistration is one of
several possible causes, so the difference is not a count of strokes.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
from time import monotonic

import cv2
import numpy as np
from elastic_axes import imprint
from pieces_data import STYLES
from portions import fetch, folder
from print_data import Face
from sources import ROOT, FACES, fonts, hash_of
from structure import groups, spatial


def inspect(x, y):
    a = groups(x)
    n, m = int(a.max() + 1), int(y.max() + 1)
    common = np.bincount((a * m + y).ravel(), minlength=n * m).reshape(n, m)
    hits = common[1:, 1:] >= np.maximum(
        2, 0.125 * np.minimum(common.sum(1)[1:, None], common.sum(0)[None, 1:])
    )
    return bool((hits.sum(1) >= 2).any()), n - 1


def observe(out, goal, layers):
    stat = spatial(out, goal)
    ref = groups(goal)
    split = np.array([inspect(plane, ref) for plane in layers], int)
    before = groups(out)
    contacted = split[:, 1].sum() > int(before.max())
    malformed = bool(split[:, 0].any())
    stat.update(
        also_separate=stat["merged"] and malformed,
        only_joint=stat["merged"] and not malformed,
        contact=contacted,
        more_black=int(before.max()) > int(ref.max()),
        fewer_black=int(before.max()) < int(ref.max()),
    )
    return stat


def summarize(values):
    return {k: int(x.sum()) for k, x in values.items()}


def measure(a):
    start = monotonic()
    segments, cfg, source = fetch(a.root, a.split, a.style)
    base = folder(a.root, a.split, a.style)
    otf = base / "optical.otf"
    assert cfg["fonts"]["optical"]["sha"] == hash_of(otf)
    ref = fonts(a.root)[FACES["content"][STYLES.index(a.style)]]
    assert hash_of(ref) == FACES["files"]["fonts/" + ref.name]
    meta = dict(source=source, reference=hash_of(ref), n=len(segments), studies={})
    arrays = {}
    pairs = np.array(
        [
            s[0] in ("⿰", "⿱") and len(ports) == 2 and not any(p.get("traced") for p in ports)
            for s, (_, ports) in zip(cfg["ids"], segments, strict=True)
        ]
    )
    arrays["pair"] = pairs
    for n in a.sizes:
        out = Face(otf, n)
        original = Face(ref, n)
        stats = []
        for ch, (layers, _) in zip(cfg["chars"], segments, strict=True):
            goal = original.draw(ch) >= 128
            mask = out.draw(ch) >= 128
            stats.append(observe(mask, goal, [imprint(layer, n) >= 128 for layer in layers]))
        data = {k: np.asarray([row[k] for row in stats], bool) for k in stats[0]}
        if n == 128:
            with np.load(base / "scores.npz") as f:
                for k, v in data.items():
                    if "optical_" + k in f:
                        assert np.array_equal(v, f["optical_" + k]), k
        arrays.update({str(n) + "_" + k: v for k, v in data.items()})
        simple = {k: v[pairs] for k, v in data.items()}
        meta["studies"][n] = dict(
            total=summarize(data), two_parts=int(pairs.sum()), basic=summarize(simple)
        )
        print(a.style, n, meta["studies"][n]["total"], round(monotonic() - start, 1), flush=True)
    np.savez_compressed(base / "spatial.npz", **arrays)
    meta["records"] = hash_of(base / "spatial.npz")
    (base / "spatial.json").write_text(json.dumps(meta, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--style", required=True, choices=STYLES)
    p.add_argument("--sizes", nargs="+", default=[128, 64, 256, 512], type=int)
    cv2.setNumThreads(1)
    measure(p.parse_args())
