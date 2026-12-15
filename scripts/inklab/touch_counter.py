"""Independent reprint check on enclosed white and the size of the type face."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from kana_data import PANEL, QUERY, files, REF
from panel_context import PLATES, read_json, write
from panel_estimate import averages, stats
from print_data import Face
from sources import ROOT, hash_of

SELECT = "おすなのぬはほまみむめゆる"
SIX = "".join(c for c in SELECT if c in QUERY)
assert len(SIX) == 6
HIRA = QUERY[:19]
SIZE = 384


def white(x):
    shape = (x >= 128).astype("uint8")
    left, top, width, height = cv2.boundingRect(shape)
    if width * height == 0:
        raise ValueError("empty glyph")
    # 4-connected white, exterior padded by one pixel including the corners.
    z = 1 - np.pad(shape[top : top + height, left : left + width], 1)
    cv2.floodFill(z, None, (0, 0), 0, flags=4)
    closed = z.sum() / float(width * height)
    return np.array([width * height / SIZE**2, x.mean() / 255.0, closed])


def book(file, chars):
    reader = Face(file, SIZE)
    return np.stack([white(reader.draw(c)) for c in chars])


def compare(y, truth, han):
    ids = [HIRA.index(c) for c in SIX]

    def summarize(v):
        x = v[:, :, 0].mean(-1) / han
        density = v[:, :, 1].mean(-1)
        a = v[:, ids]
        ratio = (a[:, :, 0] * a[:, :, 2]).sum(-1) / a[:, :, 0].sum(-1)
        return np.stack((x, density, ratio), 1)

    target = summarize(truth)
    value = summarize(y)
    keys = ["body_to_kanji", "density", "closed"]
    out = {}
    for i, k in enumerate(keys):
        out["error_" + k] = 100.0 * abs(value[:, i] - target[:, i])
        out["signed_" + k] = 100.0 * (value[:, i] - target[:, i])
    out["per_glyph_closed"] = 100.0 * np.abs(y[:, ids, 2] - truth[:, ids, 2]).mean(-1)
    out["per_glyph_size"] = 100.0 * np.abs(y[:, :, 0] - truth[:, :, 0]).mean(-1)
    return out


def run(root, split, layout):
    start = monotonic()
    sources = files(root)
    labels = PANEL[split]
    reference = np.stack([book(sources[name], HIRA + REF) for name in labels])
    han = reference[:, len(HIRA) :, 0].mean(1)
    bank = reference[:, : len(HIRA)]
    dest = root / ("panel-" + split)
    meta = dict(
        faces=labels,
        ch=HIRA,
        selected=SIX,
        condition=REF,
        scale=SIZE,
        layout=layout,
        sources={name: hash_of(sources[name]) for name in labels},
        plates={},
    )
    data = {}
    for key in PLATES:
        folder = dest / (key + "-" + layout)
        listing = folder / "edition.json"
        edition = read_json(listing)
        outputs = {}
        for name, rows in edition["inventory"].items():
            assert all(hash_of(folder / q["file"]) == q["sha"] for q in rows)
            actual = np.stack([book(folder / q["file"], HIRA) for q in rows])
            scores = averages(compare(actual, bank, han), labels)
            outputs[name] = {k: v.tolist() for k, v in scores.items()}
            data.setdefault(name, []).append(scores)
        meta["plates"][key] = dict(source=hash_of(listing), measure=outputs)
        print(split, key, round(monotonic() - start, 2), flush=True)
    groups = {
        name: {k: np.mean([t[k] for t in v], axis=0) for k in v[0]} for name, v in data.items()
    }
    meta["summary"] = {k: stats(v) for k, v in groups.items()}
    anchor = "old" if "old" in groups else "base"
    meta["delta"] = {k: stats(v, groups[anchor]) for k, v in groups.items()}
    for name, s in groups.items():
        print(split, name, np.round([v.mean() for v in s.values()], 5), flush=True)
    write(dest / (layout + "-counter.json"), meta)


if __name__ == "__main__":
    cv2.setNumThreads(1)
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--split", choices=["val", "test", "final"], nargs="+", default=["val", "test", "final"]
    )
    p.add_argument("--layout", default="touch")
    a = p.parse_args()
    for split in a.split:
        run(a.root, split, a.layout)
