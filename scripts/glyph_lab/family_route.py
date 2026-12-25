"""Choose between two full CFF candidates using paired validation identities.

Calibration derives a risk model separately for every outer group. No held-out
glyph, subset of its strokes, or score at weight 550 enters the fit. Keep both
negative controls (always use old, always use new) in the selection.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from family_data import EVAL, FOLDS, SELECT, STYLE, label, open_family, partition
from family_pair import NAME, cached, outputs
from family_study import METHOD
from metrics import components, iou, save_json
from prepare import digest
from quality import SIZES, contact, holes, matches
from scipy import ndimage as ndi
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

SEED = 21671
INNER = 4
CUTS = (-0.4, -0.15, 0.0, 0.10, 0.25, 0.45, 0.8)
FOCUS = (1.0, 0.8, 0.65, 0.55)
RIDGE = 400.0


def shape(x):
    labels, count, _ = components(x)
    return labels, holes(x), count


def statistics(x, y):
    other = y >= 128
    labels, spaces, count = shape(x)
    ink = np.bincount(labels.ravel())[1:]
    white = np.bincount(spaces.ravel())[1:]

    def sizes(v):
        return [len(v), sum(v <= 1), sum(v <= 4), sum(v <= 16), min(v, default=0)]

    def fragile(mask):
        a, n = ndi.label(mask, np.ones((3, 3), bool))
        b = np.bincount(a.ravel())[1:]
        return [
            n - count,
            int((b <= 3).sum()),
            ndi.label(~np.pad(mask, 1))[1] - 1 - len(white),
        ]

    return [
        *(sizes(ink)),
        *(sizes(white)),
        contact(labels, other),
        contact(spaces, ~other),
        *fragile(x >= 108),
        *fragile(x >= 148),
    ]


def features(source, guide, base, adapted, w):
    left, x = base
    right, y = adapted
    if (
        set(left) != set(SIZES)
        or set(right) != set(SIZES)
        or any(
            z.shape != (256, 256) or z.dtype != np.uint8 for z in (source, guide, x, y)
        )
    ):
        raise ValueError("unpaired observations")
    d = [w / 700, float(w == STYLE)]
    for z in [x, y, source, guide]:
        d.extend([z.mean(), np.mean((z > 0) & (z < 255)), *statistics(z, source)])
    for q in (source, guide, x, y):
        for z in (left[256], right[256]):
            d.extend([iou(z, q), float((z >= 128).sum() - (q >= 128).sum())])
    for s in SIZES:
        a, b = left[s], right[s]
        u, v = statistics(a, b), statistics(b, a)
        d.extend([*u, *v, *(np.asarray(v) - u)])
        diff = a.astype(np.float32) - b
        k = (a >= 128) != (b >= 128)
        d.extend(
            [
                iou(a, b),
                k.sum(),
                diff.mean(),
                np.abs(diff).mean(),
                np.abs(diff).max(),
                np.abs(diff).std(),
                np.sum(a >= 128),
                np.sum(b >= 128),
            ]
        )
        for z in (a, b):
            d.extend([np.sum(k & (z >= 128)), np.sum(k & (z >= 85) & (z < 170))])
    return d


def risk(truth, methods, clipped):
    # Relative penalties are fixed before training. Require overlap and
    # preserve independent islands, even if global counts are unchanged.
    costs = np.zeros(len(methods))
    strict = np.ones(len(methods), bool)
    for s, weight in zip(SIZES, FOCUS, strict=True):
        a, h, _ = shape(truth[s])
        for k, tiles in enumerate(methods):
            b, t, _ = shape(tiles[s])
            bad = not (matches(a, b) and matches(h, t))
            lost = contact(a, b) > 0
            extra = contact(b, a) > 0
            overflow = bool(clipped[k][s])
            costs[k] += weight * (
                bad
                + 2 * lost
                + 0.85 * extra
                + 2 * overflow
                + 25 * (1 - iou(truth[s], tiles[s]))
            )
            strict[k] &= not (bad or overflow)
    return costs + 3 * (~strict), strict


def views(root, w, n):
    folder = root / "family" / label(w)
    report = read(folder / f"{METHOD}.json")
    if (
        report["data"] != digest(root / "family/data.json")
        or report["estimate"] != digest(folder / "estimate.raw")
        or report["font"] != digest(folder / "preview.otf")
        or any(digest(folder / k) != v for k, v in report["files"].items())
    ):
        raise ValueError("changed adapted results")
    tiles = {
        s: np.memmap(folder / f"{METHOD}-{s}.raw", np.uint8, "r", shape=(n, s, s))
        for s in SIZES
    }
    raw = np.memmap(folder / "estimate.raw", np.uint8, "r", shape=(n, 256, 256))
    return (
        tiles,
        raw,
        {
            s: [
                i + 1 for i, row in enumerate(report["rows"]) if row[str(s)]["overflow"]
            ]
            for s in SIZES
        },
    )


def single(planes, j):
    return {s: t[j] for s, t in planes.items()}


def extract(root, w, data):
    start = monotonic()
    rows, src, guides, truth, _, doc = data
    n = len(rows)
    old, ori, out = cached(root, w, None, np.arange(n))
    new, pred, bounds = views(root, w, n)
    folder = root / NAME / label(w)
    for fold in range(FOLDS):
        _, val, test = partition(doc, fold)
        if w not in SELECT:
            val = val[:0]
        config = {
            "base": digest(outputs(root, w, None) / "meta.json"),
            "new": digest(root / "family" / label(w) / f"{METHOD}.json"),
            "val": digest(outputs(root, w, fold) / "meta.json") if len(val) else None,
            "fold": fold,
            "validation": val.tolist(),
            "test": test.tolist(),
            "w": w,
        }
        p = folder / f"choice-{fold}.npz"
        if p.with_suffix(".json").exists():
            if read(p.with_suffix(".json")) != {"config": config, "arrays": digest(p)}:
                raise ValueError("changed family routing data")
            continue
        if len(val):
            alt, raw, over = cached(root, w, fold, val)
        aux = []
        target = []
        test_rows = []
        clipped = []
        for stage, idx in enumerate([val, test]):
            for j, i in enumerate(idx):
                left = single(old, i)
                right = single(new, i) if stage else single(alt, j)
                y = pred[i] if stage else raw[j]
                feature = features(src[i], guides[w][i], (left, ori[i]), (right, y), w)
                clips = [
                    {s: int(index + 1) in flags[s] for s in SIZES}
                    for index, flags in ((i, out), (i, bounds) if stage else (j, over))
                ]
                if stage:
                    test_rows.append(feature)
                else:
                    aux.append(feature)
                    costs, strict = risk(single(truth[w], i), (left, right), clips)
                    target.append(
                        [costs[0] - costs[1], int(strict[1]) - int(strict[0])]
                    )
                clipped.append([[x[s] for s in SIZES] for x in clips])
        np.savez_compressed(
            p,
            X=np.asarray(aux, np.float32),
            Y=np.asarray(target),
            U=np.asarray(test_rows, np.float32),
            over=np.asarray(clipped),
        )
        save_json(p.with_suffix(".json"), {"config": config, "arrays": digest(p)})
        print(w, fold, len(val), len(test), round(monotonic() - start, 1), flush=True)


def read_features(root, w, doc, fold):
    _, val, test = partition(doc, fold)
    if w not in SELECT:
        val = val[:0]
    p = root / NAME / label(w) / f"choice-{fold}.npz"
    meta = read(p.with_suffix(".json"))
    config = meta["config"]
    if (
        meta["arrays"] != digest(p)
        or config["validation"] != val.tolist()
        or config["test"] != test.tolist()
        or config["w"] != w
        or config["fold"] != fold
        or config["new"] != digest(root / "family" / label(w) / f"{METHOD}.json")
        or config["base"] != digest(outputs(root, w, None) / "meta.json")
        or config["val"]
        != (digest(outputs(root, w, fold) / "meta.json") if len(val) else None)
    ):
        raise ValueError("different test fold")
    with np.load(p, allow_pickle=False) as z:
        return {k: z[k] for k in z.files}, digest(p.with_suffix(".json"))


def nested(doc, val, seed):
    owner = np.arange(len(doc["fold"]))
    for g in doc["merged"]:
        owner[g] = min(g)
    rng = np.random.default_rng(seed)
    order = rng.permutation(np.unique(owner[val]))
    assignment = {name: i % INNER for i, name in enumerate(order)}
    return np.array([assignment[owner[i]] for i in val])


def predict(x, y, test, seed):
    model = ExtraTreesRegressor(
        n_estimators=140,
        min_samples_leaf=7,
        max_features=0.5,
        n_jobs=1,
        random_state=seed,
    )
    tree = model.fit(x, y).predict(test)
    regular = (
        make_pipeline(StandardScaler(), Ridge(alpha=RIDGE)).fit(x, y).predict(test)
    )
    return {"tree": tree, "ridge": regular, "mix": 0.7 * tree + 0.3 * regular}


def decision(score, flags, cut):
    if flags.shape != (len(score), 2, len(SIZES)) or not np.isfinite(score).all():
        raise ValueError("mismatched routing signals")
    # Never introduce a new clip at a previously unclipped size.
    left, right = flags.transpose(1, 0, 2)
    allowed = ~(right & ~left).any(1)
    return allowed & ((score > cut) | (left & ~right).any(1))


def select(data, groups, seed):
    x, y, clips = data
    if len(groups) != len(y) or len(x) != len(groups) or len(clips) != len(x):
        raise ValueError("paired calibration rows required")
    cross = {}
    for k in range(INNER):
        a = groups != k
        output = predict(x[a], y[a, 0], x[~a], seed + k)
        for kind, v in output.items():
            cross.setdefault(kind, np.zeros(len(y)))[~a] = v
    cross.update(original=np.full(len(y), -1.0), adapted=np.full(len(y), 1.0))
    table = []
    for mode, values in cross.items():
        for t in (0.0,) if mode in ("original", "adapted") else CUTS:
            apply = decision(values, clips, t)
            # Penalize regressions in addition to the net structural score.
            delta = y[apply]
            won, loss = int((delta[:, 1] > 0).sum()), int((delta[:, 1] < 0).sum())
            s = float(delta[:, 0].sum() + 2 * won - 3 * loss)
            table.append(
                {
                    "mode": mode,
                    "cut": t,
                    "selected": int(apply.sum()),
                    "gained": won,
                    "lost": loss,
                    "benefit": s,
                }
            )
    return max(table, key=lambda a: (a["benefit"], -a["lost"], -a["selected"])), table


def assign(root, doc, w):
    values = np.full(len(doc["fold"]), np.nan)
    selected = np.zeros(len(values), bool)
    plans = []
    for fold in range(FOLDS):
        _, val, test = partition(doc, fold)
        weights = (STYLE,) if w == STYLE else (300, 700)
        inputs = {}
        config = {}
        for k in dict.fromkeys((*weights, w)):
            inputs[k], config[label(k)] = read_features(root, k, doc, fold)
        keys = ["X", "Y", "over"]
        x, y, z = [
            np.concatenate([inputs[k][v][: len(val)] for k in weights]) for v in keys
        ]
        seed = SEED + fold
        inner = np.tile(nested(doc, val, seed), len(weights))
        winner, table = select((x, y, z), inner, seed)
        query = inputs[w]
        yhat = predict(x, y[:, 0], query["U"], seed + INNER)
        yhat.update(original=np.full(len(test), -1.0), adapted=np.full(len(test), 1.0))
        scores = yhat[winner["mode"]]
        if np.isfinite(values[test]).any():
            raise ValueError("overlap among family tests")
        values[test] = scores
        selected[test] = decision(scores, query["over"][-len(test) :], winner["cut"])
        plans.append(
            {"fold": fold, "decision": winner, "table": table, "inputs": config}
        )
        print(w, fold, winner, "used", int(selected[test].sum()), flush=True)
    if not np.isfinite(values).all():
        raise ValueError("missing family tests")
    save_json(
        root / NAME / label(w) / "selection.json",
        {
            "models": plans,
            "training": list(weights),
            "condition": w,
            "seed": SEED,
            "values": values.tolist(),
            "selected": selected.tolist(),
        },
    )
    return selected


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("weights", nargs="+", type=int, choices=EVAL)
    p.add_argument("--assign", action="store_true")
    a = p.parse_args()
    data = open_family(a.root)
    for w in a.weights:
        if a.assign:
            assign(a.root, data[-1], w)
        else:
            extract(a.root, w, data)
