"""Measure local arc, end position, and directional contour features.

The hard exposed point can jump between the two corners of a blunt edge.
Keep it as a separate observable, alongside a small fan and its breadth.
The score is not a perceptual judgement.
"""

import json
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from sources import ROOT
from tip_edge_read import SLOPES, read
from tip_exchange import DEV
from tip_matrix import Matrix
from tip_practice_eval import measurements
from tip_serif import decode
from tip_wide import FONTS

NAMES = [
    "arc",
    "mark",
    "area",
    "turn",
    "join",
    "coverage",
    "y",
    "master",
    "fan",
    "spread",
    "targetSpread",
    "peakBias",
    "soft",
    "softBias",
    "obliquity",
]


def fan(p, temp):
    x, y = p.transpose(2, 0, 1)
    cols = []
    for slope in SLOPES:
        v = x + y * slope
        if temp:
            w = np.exp((v - v.max(1, keepdims=True)) / temp)
            t = (w * y).sum(1) / w.sum(1)
        else:
            t = y[np.arange(len(y)), v.argmax(1)]
        cols.append(t)
    return np.column_stack(cols)


def spread(p):
    x, y = p.transpose(2, 0, 1)
    w = np.exp((x - x.max(1, keepdims=True)) / 5)
    w /= w.sum(1, keepdims=True)
    return np.sqrt((w * (y - (w * y).sum(1, keepdims=True)) ** 2).sum(1))


def oblique(p):
    x, y = p.transpose(2, 0, 1)
    k = np.arange(len(p))
    a = np.tan(np.deg2rad(18))
    dx, dy = (p[k, (x + y * a).argmax(1)] - p[k, (x - y * a).argmax(1)]).T
    return np.rad2deg(np.arctan2(dx, np.maximum(1, dy)))


def score(p, f, y, g, k):
    m = measurements(p, f, y, g, k)
    soft = fan(p, 2) - fan(y, 2)
    hard = np.abs(fan(p, 0) - fan(y, 0)).mean(1)
    s = spread(y)
    return np.c_[
        m,
        hard,
        abs(spread(p) - s),
        s,
        m[:, 6] - m[:, 7],
        abs(soft).mean(1),
        soft[:, 2],
        abs(oblique(p) - oblique(y)),
    ]


def by_role(k, v):
    return np.stack([v[k == i].mean(axis=0, dtype=np.float64) for i in range(4)])


def display(name, method, rows):
    print(
        name,
        method,
        round(rows[:, 0].mean(), 2),
        *rows[:, 0].round(2),
        "/",
        *rows[:, 1].round(2),
        "/",
        *rows[1:3, 8].round(2),
        "/",
        *rows[1:3, 9].round(2),
        "/",
        round(rows[0, 2]),
        flush=True,
    )


def check(o):
    from tip_edge_model import predict, restore

    m = Matrix(o.root)
    from tip_edge_adapt import coaching

    names = DEV if o.scope == "dev" else [v[0] for v in FONTS[:4]]
    folder = o.root / "nibs/edge"
    models = {k: restore(folder / k, m) for k in o.models}
    groups, roles = {}, []
    sheets = {}
    for name in names:
        d = read(folder, name)
        if o.scope == "dev":
            assert (d["split"] == 1).all()
        support = read(folder, name + "-control")
        paths = {k: d[k] for k in ("old", "all")}
        for k, model in models.items():
            paths[k] = predict(model, m, d, support)
        if o.adapt:
            for k, net in [("old", None), *models.items()]:
                paths[k + "+fit"] = paths[k] + coaching(o.root, m, name, net)[d["kind"]]
        for key, code in paths.items():
            v = score(decode(m, code, d["f"]), d["f"], d["goal"], d["g"], d["kind"])
            groups.setdefault(key, []).append(v)
            rows = by_role(d["kind"], v)
            sheets.setdefault(name, {})[key] = rows.tolist()
            display(name, key, rows)
        roles.append(d["kind"])
    k = np.concatenate(roles)
    for key, values in groups.items():
        rows = by_role(k, np.vstack(values))
        display("combined", key, rows)
        sheets.setdefault("combined", {})[key] = rows.tolist()
    if o.output:
        o.output.write_text(
            json.dumps({"fields": NAMES, "rows": sheets}, allow_nan=False, indent=1) + "\n"
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--scope", choices=["dev", "biz"], default="dev")
    p.add_argument("--adapt", action="store_true")
    p.add_argument("--models", nargs="*", default=["glance"])
    p.add_argument("--output", type=Path)
    check(p.parse_args())
