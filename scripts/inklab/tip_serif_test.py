"""Horizontal size, mass, shape and decisions within a single character."""

from argparse import ArgumentParser
import json
from pathlib import Path
import numpy as np
import torch

from sources import ROOT, hash_of
from tip_matrix import Matrix
from tip_exchange import FACES, groups
from tip_serif_path import rows as read_inputs, wing, load_shape
from tip_serif import rise, decode
from tip_exam import measure
from tip_compare import Cast

MEASURES = [
    "arc",
    "turn",
    "height",
    "area",
    "reach",
    "corner",
    "shaft",
    "rise",
    "wing",
    "targetHeight",
    "targetArea",
]


def shape(points, width):
    # The first and last several steps expose defects right at a splice.
    # Compare the location of the upper corner only where the original
    # master has a rise of at least ten units.
    y = points[:, :, 1]
    radius = rise(points, width)
    apex = points[np.arange(len(y)), y.argmin(1), 0]
    return radius, wing(points, width), apex


def shoulder(points, feat):
    a = points[:, 4] - points[:, 0]
    b = points[:, -5] - points[:, -1]
    v = np.stack([a, b], 1)
    v = v / np.maximum(0.001, np.linalg.norm(v, axis=2, keepdims=True))
    return np.degrees(np.arccos((v * feat[:, 4:].reshape(-1, 2, 2)).sum(-1).clip(-1, 1))).mean(1)


def metrics(p, goal, f, g):
    v = measure(p, goal)
    h, w, x = shape(p, f[:, 3])
    r, m, u = shape(goal, g[:, 3])
    return np.column_stack(
        [v[:, 0], v[:, 2], abs(h - r), abs(w - m), v[:, 4], abs(x - u), shoulder(p, f), h, w, r, m]
    )


def average(arr):
    num = arr.mean(0, dtype=np.float64)
    mask = arr[:, 9] >= 10
    a = dict(zip(MEASURES, np.round(num, 6).tolist()))
    a["n"] = len(arr)
    a["raised"] = int(mask.sum())
    a["corner"] = round(float(arr[mask, 5].mean()), 6) if mask.any() else None
    return a


def together(h, arr, mask=None):
    # All unordered pairs of source bars with an automatically matched
    # destination, within a letter and a weight. No reuse restriction here.
    ids = np.arange(len(arr))
    if mask is not None:
        ids = ids[mask]
    keep = []
    for rows in groups(np.c_[h["chars"][ids], h["hand"][ids]]):
        if len(rows) > 1:
            a, b = np.triu_indices(len(rows), k=1)
            keep.append(np.column_stack([ids[rows[a]], ids[rows[b]]]))
    if not keep:
        return dict(n=0)
    i, j = np.concatenate(keep).T
    return differences(arr, i, j)


def differences(arr, i, j):
    pred = arr[i, 7] - arr[j, 7]
    goal = arr[i, 9] - arr[j, 9]
    out = dict(n=len(i), mae=round(float(abs(pred - goal).mean()), 5))
    for label, mask in [("distinct", abs(goal) >= 5), ("equal", abs(goal) < 1)]:
        got = pred[mask]
        ref = goal[mask]
        correct = got * np.sign(ref) > 0.05
        tied = abs(got) <= 0.05
        res = dict(
            n=len(got),
            wins=int(correct.sum()),
            ties=int(tied.sum()),
            large=int((abs(got) >= 5).sum()),
        )
        if len(got):
            res.update(
                rate=round(float((correct.sum() + 0.5 * tied.sum()) / len(got)), 6),
                error=round(float(abs(got - ref).mean()), 6),
                predicted=round(float(abs(got).mean()), 6),
                target=round(float(abs(ref).mean()), 6),
            )
        out[label] = res
    return out


def method(s):
    # A suffix refers to a predictor or a blend, not another trained path.
    vals = s.split(":")
    return vals[0], vals[1] if len(vals) > 1 else "group", float(vals[2]) if len(vals) > 2 else 1.0


@torch.inference_mode()
def draw(net, h, q, name):
    _, key, w = method(name)
    src = torch.from_numpy(h["code"][q])
    now = torch.from_numpy(h["peak"][q])
    panel = torch.from_numpy(h["panels"][h["hand"][q]])
    if key == "median":
        aim = panel[:, 0]
    else:
        aim = torch.from_numpy(h["prediction"][q, int(key == "single")])
    end = net(torch.from_numpy(h["state"][q]), src, now, aim, panel)
    return (src + w * (end - src)).numpy()


def test(base, m, scope, mode, cast, models, out):
    h, meta = read_inputs(base, scope, mode)
    chk = {}
    store = {k: h[k] for k in ["hand", "chars", "pair", "truth", "prediction"]}
    live = mode == "kage"
    comparison = base / ("transfer-held" if scope == "held" else "transfer-dev")
    with np.load(comparison / f"{scope}-{mode}.npz") as z:
        select = np.full(z["pairs"][:, 1].max() + 1, -1, np.int32)
        # Preserve repeated print pairs. The horizontal rows are in input order.
        select[h["pair"][:, 1]] = 1
        mask = select[z["pairs"][:, 1]] == 1
        assert np.array_equal(z["pairs"][mask], h["pair"])
        old = z["echo-long-code"][mask]
        assert np.array_equal(z["paired@1.5-code"][mask], h["code"])
    for name in [*(["kage"] if live else []), "echo-long", "transfer", *models]:
        result = []
        codes = []
        for k in range(0, len(h["pair"]), 1536):
            q = slice(k, k + 1536)
            f = h["features"][q]
            target = h["goalIndex"][q]
            if name == "kage":
                p = cast.original[h["pair"][q, 0]]
            else:
                if name == "echo-long":
                    v = old[q]
                elif name == "transfer":
                    v = h["code"][q]
                else:
                    v = draw(models[name], h, q, name)
                    codes.append(v)
                p = decode(m, v, f)
            result.append(metrics(p, h["goal"][target], f, h["goalFeatures"][target]))
        arr = np.vstack(result)
        res = average(arr)
        if live or mode == "same":
            res["pairs"] = together(h, arr)
        res["fonts"] = {FACES[j]: average(arr[h["hand"] == j]) for j in np.unique(h["hand"])}
        store[name] = arr
        if codes:
            store[name + "-code"] = np.vstack(codes)
        chk[name] = res
        print(
            scope,
            mode,
            name,
            np.round([res[t] for t in MEASURES[:7]], 3),
            res.get("pairs", {}).get("distinct", {}).get("rate", ""),
        )
    np.savez(out / f"{scope}-{mode}.npz", **store)
    return dict(scores=chk, source=meta)


def run(o):
    torch.set_num_threads(o.threads)
    base = o.root / "nibs"
    out = base / o.run
    out.mkdir(exist_ok=True)
    cast = Cast(o.root) if "kage" in o.modes else None
    m = Matrix(o.root)
    models = {s: load_shape(base / method(s)[0]) for s in o.models}
    meta = {name: hash_of(base / method(name)[0] / "model.safetensors") for name in models}
    result = dict(weights=meta, measures=MEASURES)
    for scope in o.scopes:
        result[scope] = {key: test(base, m, scope, key, cast, models, out) for key in o.modes}
        (out / "results.json").write_text(json.dumps(result, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--scopes", nargs="+", default=["dev", "valid"])
    p.add_argument("--modes", nargs="+", default=["kage", "parallel", "same"])
    p.add_argument("--models", nargs="+", default=["serif-shape"])
    p.add_argument("--run", default="serif-dev")
    p.add_argument("--threads", type=int, default=3)
    run(p.parse_args())
