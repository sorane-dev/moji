"""Independent proof of the printed ends at a larger point size.

Establish position/orientation correspondences once, on the untreated
design. Reuse those identical windows for every printed variant, whether
a proposed change was accepted, rejected or never attempted.
"""

from argparse import ArgumentParser
from pathlib import Path

import cv2
import numpy as np

from cap_data import match, extract
from cap_book import RECIPES
from kana_data import QUERY, PANEL, read, index, files, positions
from panel_context import read_json, write, PLATES
from panel_estimate import averages, stats
from print_data import Face
from sources import ROOT, hash_of

SIZE = 384
RX = 40
Y, X = np.mgrid[0:40, 0:40] + 0.5
XY = np.stack([1.7 * (X / RX - 0.5), 1.55 * (Y / RX) - 0.12], axis=-1)


def frame(t):
    center = (t[:, :2] + 1.0) * 64.0
    axis = t[:, 2:4]
    side = np.column_stack([axis[:, 1], -axis[:, 0]])
    width = np.exp(t[:, 4]) * 8.0
    depth = width * (t[:, 5] + 1.0)
    return np.asarray(
        center[:, None, None, :]
        + XY[None, :, :, :1] * (width[:, None] * side)[:, None, None, :]
        + XY[None, :, :, 1:] * (depth[:, None] * axis)[:, None, None, :],
        np.float32,
    )


def tiles(ink, at):
    p = at.reshape(-1, RX, 2) * (SIZE / 128.0) - 0.5
    return cv2.remap(ink, p, None, cv2.INTER_LINEAR).reshape(-1, RX, RX).astype(float) / 255.0


def fields(z):
    h, v = np.gradient(z, axis=(1, 2))
    total = np.hypot(h, v)
    x = (v * v - h * h) / (total * total + 1e-6)
    y = 2 * v * h / (total * total + 1e-6)

    def mean(t):
        return (t * total).sum((1, 2)) / total.sum((1, 2)).clip(0.001)

    return np.column_stack([z.mean((1, 2)), mean(x), mean(y), mean(x * x - y * y), mean(x * y * 2)])


def measure(real, generated):
    d = np.abs(fields(real) - fields(generated))
    return np.column_stack([np.abs(real - generated).mean((1, 2)), d[:, 0], d[:, 1:].mean(1)])


def run(root, split, refs):
    truth = files(root)
    source = read(root)[positions(split)][:, index(QUERY)]
    dest = root / ("panel-" + split)
    labels = PANEL[split]
    rates = {}
    for ref in refs:
        loc = dest / (ref + "-caps")
        edition = read_json(loc / "edition.json")
        plan = edition["inventory"]
        candidates = {k: [] for k in RECIPES}
        notes = {k: [] for k in RECIPES}
        table = []
        for i, name in enumerate(labels):
            printed = Face(truth[name], SIZE)
            actual = {c: printed.draw(c) for c in QUERY}
            detected = {c: extract(t, c) for c, t in zip(QUERY, source[i], strict=True)}
            for base in ("separate", "openings"):
                cases = [base, *[k for k, v in RECIPES.items() if v[0] == base and k != base]]
                standard = Face(loc / plan[base][i]["file"], 128)
                windows = {}
                unedited = 0
                for c in QUERY:
                    x = extract(standard.draw(c), c)
                    t = detected[c]
                    unedited += len(x)
                    if not len(x) or not len(t):
                        continue
                    a, b = match(x, t)
                    if len(a):
                        windows[c] = (frame(x[a]), tiles(actual[c], frame(t[b])))
                total = sum(len(v[0]) for v in windows.values())
                table.append(dict(label=name, policy=base, strokes=unedited, paired=total))
                if total < 1:
                    raise ValueError("no homologous terminals")
                for key in cases:
                    row = plan[key][i]
                    file = loc / row["file"]
                    assert row["sha"] == hash_of(file)
                    art = read_json(file.with_suffix(".json"))["items"]
                    probe = Face(file, SIZE)
                    z = np.vstack(
                        [measure(t, tiles(probe.draw(c), p)) for c, (p, t) in windows.items()]
                    )
                    candidates[key].append(z.mean(0))
                    edits = sum(len(n.get("accepted", [])) for n in art)
                    tips = sum(n.get("observed", 0) for n in art)
                    notes[key].append(
                        dict(
                            edits=edits,
                            offered_on_changed=tips,
                            letters=sum(bool(n.get("accepted")) for n in art),
                        )
                    )
            print(ref, split, i, flush=True)
        cases = {
            k: averages(
                dict(zip(("patch", "area", "direction"), np.array(x).T, strict=True)), labels
            )
            for k, x in candidates.items()
        }
        result = dict(
            edition=hash_of(loc / "edition.json"),
            faces=labels,
            size=SIZE,
            side=RX,
            inventory=table,
            proposals=notes,
            means={k: stats(v) for k, v in cases.items()},
            summary={k: {name: t.tolist() for name, t in v.items()} for k, v in cases.items()},
            change={k: stats(v, cases[RECIPES[k][0]]) for k, v in cases.items()},
        )
        write(loc / "tips.json", result)
        rates[ref] = cases
    if len(rates) == len(PLATES):
        for k in RECIPES:
            diff = np.array(
                [v[k]["patch"] - v[RECIPES[k][0]]["patch"] for v in rates.values()]
            ).mean(0)
            print(k, stats(dict(delta=diff)), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=list(PLATES))
    a = p.parse_args()
    cv2.setNumThreads(1)
    for split in a.split:
        run(a.root, split, a.refs)
