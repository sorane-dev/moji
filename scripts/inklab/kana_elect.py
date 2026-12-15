"""Can seeing a join in a specimen recover another design choice?"""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp

from atlas_data import loops_of, signed_area
from atlas_style import Style
from elastic_curves import Contours
from kana_data import PANEL, QUERY, read, index, positions, files
from kana_fit import KANA, Library, FOLDER
from kana_links import FEATURES, Links, panel, factors
from kana_rules import weights, groups
from panel_context import PLATES, write, read_json
from panel_estimate import averages, stats
from sources import ROOT, hash_of
from touch_metric import Choice, by_ref

# Compare models by giving all the same sets of supported signatures.
# Old, morph and tree aren't post-hoc tuned on the evaluation faces.
CONSTANTS = dict(
    prior=[1, 0, 0, 0, 0, 0],
    old=[1, 1, 0, 0, 0, 0],
    morph=[1, 0, 1, 0, 0, 0],
    tree=[1, 0, 0, 1, 0, 0],
    separate=[1, 0, 0, 0, 1, 1],
    add=[1, 0, 1, 0, 1, 1],
)
FITS = dict(drawing=[0, 1, 2], coupled=[0, 1, 2, 3, 4, 5], openings=[0, 1, 2, 4, 5])
COST = 0.011
FILE = "alternates.json"


def training(root):
    labels = PANEL["train"]
    base = weights(labels)
    lib = Library(root)
    book = Style(root)
    wizard = Choice(root, book)
    refs = list(dict.fromkeys([*PLATES.values(), *book.cfg["panels"]]))
    images = read(root)[positions("train")][:, index(KANA)]
    observations = [panel(KANA, v) for v in images]
    features = []
    for letters in refs:
        x = by_ref(wizard.neural, wizard.raw, book.data, index(letters))
        morph = (x / x.mean((0, 1)).clip(1e-6)) @ wizard.meta["models"]["morph"]["metric"]
        old = x[:, :, : len(book.data["strength"])] @ book.data["strength"]
        features.append(np.stack((old, morph), axis=-1))
    features = np.stack(features)
    with np.load(root / "kana-atlas/rings.npz") as z:
        y = z["shape"]
    # For each family remove every related design from the tree, the
    # drawable outcomes and the conditional vote. The two distance metrics
    # themselves are the fixed ones learned on the whole training panel.
    d = []
    for family in groups(labels):
        keep = np.setdiff1d(np.arange(len(labels)), family)
        w = base.copy()
        w[family] = 0
        w /= w.sum()
        forest = Links.learn(root, keep)
        for i in family:
            choices = []
            for j, c in enumerate(KANA):
                options = [r for r in lib.forms[c] if w[r["sources"]].sum() > 0]
                shapes = [r["signature"] for r in options]
                if len(options) > 1 and y[i, j].tolist() in shapes:
                    choices.append((c, options, shapes, shapes.index(y[i, j].tolist())))
            for k, letters in enumerate(refs):
                obs = {c: observations[i][c] for c in letters if c in KANA}
                ev = forest.evidence(obs)
                p = features[k, i]
                # logit of each donor is defined only up to a constant.
                r = w[:, None] * np.exp(p.min(0) - p)
                style = [w, *r.T]
                for c, options, shapes, goal in choices:
                    if c not in letters:
                        x = factors(options, style, forest.suggest(c, shapes, ev))
                        d.append((x, goal, base[i]))
    print("training", len(d), flush=True)
    weight = np.array([k for _, _, k in d])
    weight /= weight.sum()
    mask = np.full((len(d), max(len(x) for x, _, _ in d)), -np.inf)
    x = np.zeros((*mask.shape, len(FEATURES)))
    for j, (values, goal, _) in enumerate(d):
        mask[j, : len(values)] = 0
        x[j, : len(values)] = values - values[goal]
    fits = {}
    for key, active in FITS.items():

        def risk(u, reg=COST):
            coef = np.zeros(len(FEATURES))
            coef[active] = u
            z = mask + x @ coef
            nll = weight @ logsumexp(z, axis=1)
            g = (weight[:, None, None] * softmax(z, axis=1)[:, :, None] * x).sum((0, 1))
            return float(nll + reg * u @ u), g[active] + 2 * reg * u

        sol = minimize(
            risk,
            np.zeros(len(active)),
            method="L-BFGS-B",
            jac=True,
            bounds=[(0.0, 4.0)] * len(active),
        )
        assert sol.success
        fit = np.zeros(len(FEATURES))
        fit[active] = sol.x
        fits[key] = fit.tolist()
        print(key, np.round(fit, 4), risk(sol.x, 0)[0], flush=True)
    graph = Links.learn(root)
    meta = dict(
        features=FEATURES,
        models={**CONSTANTS, **fits},
        penalty=COST,
        cases=len(d),
        folds=len(groups(labels)),
        train=labels,
        refs=refs,
        curves=lib.stamp,
        style=hash_of(root / "kana-atlas/style.json"),
        rings=hash_of(root / "kana-atlas/rings.npz"),
        metric=wizard.sha,
        trees=graph.data,
    )
    write(root / FOLDER / FILE, meta)


def inspect(file, letters):
    reader = Contours(file)
    y = {}
    try:
        for c in letters:
            rings = loops_of(reader.get(c))
            n = sum(signed_area(x) < 0 for x in rings)
            y[c] = [n, len(rings) - n]
    finally:
        reader.close()
    return y


def measure(root, split):
    labels = PANEL[split]
    src = files(root)
    filled = read(root)[positions(split)]
    truth = [inspect(src[f], QUERY) for f in labels]
    lib = Library(root)
    path = root / FOLDER / FILE
    meta = read_json(path)
    assert lib.stamp == meta["curves"]
    forest = Links(meta["trees"])
    wizard = Choice(root, Style(root))
    assert wizard.sha == meta["metric"]
    methods = meta["models"]
    coef = np.stack(list(methods.values())).T
    pri = weights(PANEL["train"])
    result = dict(
        weights=hash_of(path),
        labels=labels,
        sources={n: hash_of(src[n]) for n in labels},
        query=QUERY,
        refs=PLATES,
        outline=truth,
        reports={},
        evidence={},
    )
    values = {k: [] for k in methods}
    for name, letters in PLATES.items():
        votes = []
        for x in filled[:, index(letters)]:
            obs = panel(letters, x)
            e = forest.evidence(obs)
            v = wizard.analyze(letters, x)
            style = [pri, v["old"], v["morph"]]
            cases = {}
            for c in QUERY:
                rows = lib.forms[c]
                shapes = [r["signature"] for r in rows]
                inputs = factors(rows, style, forest.suggest(c, shapes, e))
                cases[c] = softmax(inputs @ coef, axis=0).T
            votes.append(cases)
        result["evidence"][name] = [
            {c: t.round(7).tolist() for c, t in v.items() if len(lib.forms[c]) > 1} for v in votes
        ]
        result["reports"][name] = {}
        for m, method in enumerate(methods):
            scores = []
            for v, t in zip(votes, truth, strict=True):
                row = []
                for c in QUERY:
                    shapes = [r["signature"] for r in lib.forms[c]]
                    p = v[c][m]
                    target = t[c]
                    correct = shapes[int(np.argmax(p))] == target
                    support = target in shapes
                    q = float(p[shapes.index(target)]) if support else 0.0
                    brier = 1 - 2 * q + float(p @ p)
                    row.append(
                        [
                            len(shapes) > 1,
                            support,
                            correct,
                            q,
                            brier,
                            shapes[p.argmax()][0] == target[0],
                            shapes[p.argmax()][1] == target[1],
                        ]
                    )
                multi, possible, correct, mass, brier, black, white = np.asarray(row).T
                ok = (multi * possible) > 0
                focus = multi > 0
                scores.append(
                    dict(
                        coverage=possible.mean(),
                        overall=correct.mean(),
                        multi=correct[focus].mean(),
                        islands=black[focus].mean(),
                        counters=white[focus].mean(),
                    )
                )
                if ok.any():
                    scores[-1].update(
                        solve=correct[ok].mean(),
                        prob=mass[ok].mean(),
                        brier=brier[ok].mean(),
                        nll=-np.log(mass[ok].clip(1e-9)).mean(),
                    )
            summary = averages(
                {
                    k: np.array([s[k] for s in scores])
                    for k in scores[0]
                    if all(k in s for s in scores)
                },
                labels,
            )
            result["reports"][name][method] = {k: x.tolist() for k, x in summary.items()}
            values[method].append(summary)
    print(split, len(labels), len(groups(labels)), len(result["evidence"][name][0]), flush=True)
    means = {key: {k: np.mean([t[k] for t in v], 0) for k in v[0]} for key, v in values.items()}
    result["summary"] = {k: stats(s) for k, s in means.items()}
    result["delta"] = {k: stats(s, means["morph"]) for k, s in means.items()}
    for name, s in means.items():
        print(name, np.round([v.mean() for v in s.values()], 5), flush=True)
    dest = root / ("panel-" + split)
    dest.mkdir(exist_ok=True)
    write(dest / FILE, result)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--train", action="store_true")
    p.add_argument("--split", choices=["val", "test", "final", "extra"], nargs="+")
    a = p.parse_args()
    if a.train:
        training(a.root)
    for split in a.split or []:
        measure(a.root, split)
