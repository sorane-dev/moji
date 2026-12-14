"""Compare exported CFF drawings at print sizes never seen in training.

The size-limited automatic reader is run in score_loops, separately.
Report path economy, actual straight segments and connected whitespace
at higher resolution. A font of empty boxes could be very straight and
very compact, so the deviations from the target are reported alongside.
"""

import argparse
import json
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from cubic import Contours
from elastic_curves import polygon
from print_data import Face
from pieces_data import STYLES
from sources import ROOT, fonts, FACES, hash_of
from structure import spatial

cv2.setNumThreads(1)


def directions(paths):
    x, _, _, _, edges, _ = polygon(paths)
    x = np.rint(x / 0.128)
    length = h = v = short = 0.0
    for size in (2, 4):
        idx = np.array([e for e in edges if len(e) == size])
        if not len(idx):
            continue
        p = x[idx]
        if size == 2:
            arc = np.linalg.norm(p[:, 1] - p[:, 0], axis=1)
        else:
            q = np.linspace(0.0, 1.0, 13)
            r = 1.0 - q
            m = np.stack([r**3, 3 * q * r * r, 3 * q * q * r, q**3], 1)
            arc = np.linalg.norm(np.diff(m @ p, axis=1), axis=2).sum(1)
        length += arc.sum()
        fixed = np.ptp(p, axis=1) == 0
        h += arc[fixed[:, 1] & (arc >= 40)].sum()
        v += arc[fixed[:, 0] & (arc >= 40)].sum()
        short += np.sum(arc < 4.0)
    scale = max(1.0, length)
    return dict(
        points=len(x),
        ops=len(edges),
        loops=len(paths),
        length=length,
        horizontal=h / scale,
        vertical=v / scale,
        straight=(v + h) / scale,
        tiny=short,
    )


def runs(m):
    # Repeated width estimates on scan lines. Oblique strokes and serifs
    # also contribute. This descriptor is a distribution, not a pen ID.
    n = len(m)
    runs = []
    for a in (m, m.T):
        v = np.diff(a.astype(np.int8), axis=1, prepend=0, append=0)
        y, begin = np.nonzero(v == 1)
        _, end = np.nonzero(v == -1)
        width = (end - begin) * 1000.0 / n
        enter = width[(begin > 0) & (end < n) & (width <= 176)]
        runs.append(np.quantile(enter, np.linspace(0.10, 0.76, 17)) if len(enter) else np.zeros(17))
    return np.array(runs)


def bitmap(a):
    z = a >= 128
    return z, runs(z)


def print_match(source, goal):
    z, p = source
    y, q = goal
    m = spatial(z, y)
    m["iou"] = (z & y).sum() / max(1, (z | y).sum())
    m["across"] = abs(p[0] - q[0]).mean()
    m["down"] = abs(p[1] - q[1]).mean()
    return m


def summarize(values):
    return {k: float(np.mean([v[k] for v in values])) for k in values[0]}


def examine(letters, inputs, sizes):
    start = monotonic()
    paths = {m: Contours(f) for m, f in inputs.items()}
    prints = {m: [Face(f, n) for n in sizes] for m, f in inputs.items()}
    data = {k: [] for k in inputs}
    for i, letter in enumerate(letters):
        target = [bitmap(face.draw(letter)) for face in prints["design"]]
        ref = directions(paths["design"].read(letter))
        for k in inputs:
            geo = directions(paths[k].read(letter))
            for name in ("points", "length", "straight", "horizontal", "vertical", "loops"):
                geo["err_" + name] = abs(geo[name] - ref[name])
            if k != "design":
                for n, face, t in zip(sizes, prints[k], target, strict=True):
                    details = print_match(bitmap(face.draw(letter)), t)
                    geo.update({f"{key}_{n}": v for key, v in details.items()})
            data[k].append(geo)
        if i % 60 == 0:
            print("printing", i, round(monotonic() - start, 2), flush=True)
    for path in paths.values():
        path.close()
    return data


def quality(root, style, split, sizes, series, out):
    target = fonts(root)[FACES["content"][STYLES.index(style)]]
    base = root / ("tree-" + split)
    entry = json.loads((base / "backoff.json").read_text())[style]
    trace = base / entry["file"]
    assert hash_of(trace) == entry["sha"]
    inks = {"design": target, "tree": trace}
    all_letters = None
    for v in series:
        name, method = v.split("/")
        folder = root / (name + "-" + split) / style
        job = json.loads((folder / "manifest.json").read_text())
        part = job["fonts"][method]
        f = folder / part["path"]
        assert hash_of(f) == part["sha"] and job["split"] == split and job["style"] == style
        if method in inks:
            raise ValueError(method)
        inks[method] = f
        chars = "".join(job["chars"][j] for j in part["indices"])
        all_letters = (
            chars if all_letters is None else "".join(c for c in all_letters if c in chars)
        )
    assert all_letters
    data = examine(all_letters, inks, sizes)
    dest = out or root / ("lens-" + split) / style
    dest.mkdir(exist_ok=True, parents=True)
    file = dest / "results.npz"
    np.savez_compressed(
        file,
        **{m + "_" + k: np.array([v[k] for v in tab]) for m, tab in data.items() for k in tab[0]},
    )
    metrics = {k: summarize(vals) for k, vals in data.items()}
    report = dict(
        split=split,
        style=style,
        chars=all_letters,
        n=len(all_letters),
        sizes=sizes,
        files={k: hash_of(f) for k, f in inks.items()},
        array=hash_of(file),
        table=metrics,
    )
    (dest / "summary.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    for k, v in metrics.items():
        print(
            k,
            len(all_letters),
            *(
                round(v.get(s, -1.0), 4)
                for s in [
                    "points",
                    "straight",
                    "err_straight",
                    "iou_512",
                    "gap_error_512",
                    "across_512",
                    "down_512",
                ]
            ),
            flush=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--style", required=True, choices=STYLES)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", default="test", choices=["val", "test", "gallery"])
    p.add_argument("--series", nargs="+", default=["lend/lend"])
    p.add_argument("--sizes", nargs="+", type=int, default=[48, 256, 512])
    quality(**vars(p.parse_args()))
