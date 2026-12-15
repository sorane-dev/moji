"""Cross-letter, cross-family benchmark with support and paired uncertainty."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np

from kana_data import PANEL, QUERY, names, positions
from kana_rules import groups
from panel_context import PLATES, write
from ribbon_eye import FOLDER
from ribbon_forecast import PENALTIES, Forecast, link_table
from ribbon_traits import DEVREF, VALID, reconstruct
from sources import ROOT, hash_of

LABELS = [
    "z",
    "angle",
    "bow",
    "depth",
    "thickness",
    "pressure",
    "extent",
    "placement",
    "line",
    "edges",
]
BASELINES = ("mean", "closest", "joint", "single", "link")


def residual(x, y, scale):
    _, u, h = reconstruct(x)
    _, v, g = reconstruct(y)
    # Error integrated from left to right at corresponding relative
    # positions. Disentangle position, flatness and weight from the area.
    center = u - v
    thickness = h - g
    pure = center - (x[..., 3:4] - y[..., 3:4])
    return np.stack(
        [
            np.mean(abs(x - y) / scale, -1),
            abs(np.degrees(np.arctan(x[..., 0]) - np.arctan(y[..., 0]))),
            abs(x[..., 1] - y[..., 1]) * y[..., 5],
            abs(x[..., 3] - y[..., 3]),
            abs(np.exp(x[..., 6]) - np.exp(y[..., 6])),
            abs(thickness).mean(-1),
            abs(x[..., 5] - y[..., 5]),
            abs(x[..., 4] - y[..., 4]),
            abs(pure).mean(-1),
            np.maximum(abs(center), 0.5 * abs(thickness)).mean(-1),
        ],
        axis=-1,
    )


def tune(f):
    out = {}
    for method in ["joint", "single"]:
        scores = []
        for penalty in PENALTIES:
            f.penalty[method] = penalty
            errors = []
            for i in positions("val"):
                q, guesses = f.predict(i, DEVREF, VALID, strategies=[method])
                z = abs(guesses[method] - f.m.values[i, q]) / f.sd[q]
                e = z[f.m.seen[i, q]]
                errors.append(0.75 * e.mean() + 0.25 * e[:, :2].mean())
            scores.append(float(np.mean(errors)))
        f.penalty[method] = PENALTIES[np.argmin(scores)]
        out[method] = scores
    return dict(chosen=f.penalty.copy(), grid=PENALTIES, validation=out)


def per_face(f, i, plate, letters, strategies=BASELINES):
    m = f.m
    q, guesses = f.predict(i, plate, letters, strategies)
    measurements = np.stack([residual(pred, m.values[i, q], f.sd[q]) for pred in guesses.values()])
    return q, measurements


def ci(x, split, rng):
    fam = groups(PANEL[split])
    raw = np.stack([x[g].mean(0) for g in fam])
    bootstrap = rng.integers(len(fam), size=(5000, len(fam)))
    delta = raw[..., 4, :] - raw[..., 3, :]
    return np.stack(
        [delta.mean(0), *np.quantile(delta[bootstrap].mean(1), [0.025, 0.975], axis=0)]
    ).tolist()


def evaluate(f, split, plate, letters, rng):
    faces = positions(split)
    m = f.m
    by = []
    use = []
    count = []
    for i in faces:
        q, err = per_face(f, i, plate, letters)
        mask = m.seen[i, q]
        by.append(err)
        use.append(mask)
        count.append(len(m.refs(i, plate)))
    out = dict(letters=letters, plate=plate, fonts=[names()[j] for j in faces], examples=count)
    for key, sel in [("all", np.ones(len(q), bool)), ("long", m.stable[q])]:
        hit = sel & np.stack(use)
        totals = hit.sum(1)
        data = (np.stack(by) * hit[:, None, :, None]).sum(2) / totals[:, None, None]
        out[key] = dict(
            available=int(sel.sum()),
            hit=totals.tolist(),
            scores=data.tolist(),
            mean=data.mean(0).tolist(),
            family=ci(data, split, rng),
        )
    return out


def run(root, name, seed):
    link_table(root, name)
    f = Forecast(root, name)
    rng = np.random.default_rng(seed)
    choices = tune(f)
    print("penalty", choices["chosen"], flush=True)
    scores = {}
    for split in ("test", "final", "extra"):
        scores[split] = {}
        for mode, plate in PLATES.items():
            group = evaluate(f, split, plate, QUERY, rng)
            scores[split][mode] = group
            if mode == "both":
                print(split, "long", np.array(group["long"]["mean"]).round(3), flush=True)
    path = root / FOLDER / (name + "-report.json")
    write(
        path,
        dict(
            model=name,
            source=hash_of(root / FOLDER / (name + "-map.npy")),
            metrics=LABELS,
            methods=BASELINES,
            seed=seed,
            validation=choices,
            report=scores,
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--name", default="shared")
    p.add_argument("--seed", type=int, default=66773)
    run(**vars(p.parse_args()))
