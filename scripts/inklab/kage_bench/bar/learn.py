"""Learn the reach and two sides of a horizontal terminal in a chamber.

Inputs are distances to ink outside the terminal. No KAGE drawing, target
terminal coordinates, font or glyph identifier are needed to run a pen.
Five-fold out-of-sample prediction by parent and exact context duplicates.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256

import numpy as np
import torch
from cool import pace
from sklearn.linear_model import Ridge
from sources import hash_of
from torch import nn

from . import FACES, HOME, pack, read, require, stream

SEED = 40961
FIELDS = ("weight", "width", "up", "down", "ink", "post_up", "post_down", "enclosed")
TARGETS = (
    "gap",
    "rise",
    "span",
    "apex",
    "foot",
    "toe",
    "nose_1x",
    "nose_1y",
    "nose_2x",
    "nose_2y",
    "blade_1x",
    "blade_1y",
    "blade_2x",
    "blade_2y",
)
METHODS = ("median", "ridge", "inside", "alone", "joint", "general")
LOGS = (1, 2, 3, 5, 6)


def collect():
    rows = []
    parent = {}

    def root(k):
        t = parent.setdefault(k, k)
        if t != k:
            parent[k] = root(t)
        return parent[k]

    def combine(k, j):
        a, b = root(k), root(j)
        parent[max(a, b)] = min(a, b)

    repeats = {}
    for w, face in enumerate(FACES):
        path = HOME / (face + ".jsonl")
        require(
            hash_of(path) == read(HOME / (face + ".json"))["observations"],
            "different extract",
        )
        for keys, record in stream(path):
            k = keys[0]
            for j in keys:
                combine(k, j)
            for r in record:
                if r["wall"] is None:
                    continue
                gap, bottom, top, inside = r["wall"]
                if gap > 110 or not r["roof"] or not r["floor"]:
                    continue
                right = r["pos"][0] + gap
                width = right - max(r["start"])
                ink = r["ink"]
                up, down = r["roof"], r["floor"]
                nose = r["nose"][1]
                x = [
                    w - 1,
                    width,
                    up,
                    down,
                    ink,
                    top + nose - ink / 2,
                    bottom - nose + ink / 2,
                    inside,
                ]
                if min(x[1:-1]) <= 0:
                    continue
                y = [
                    gap,
                    r["height"] - ink,
                    r["breadth"],
                    r["apex"],
                    *r["nose"],
                    *r["front"][0],
                    *r["front"][1],
                    *r["blade"][0],
                    *r["blade"][1],
                ]
                require(len(x) == len(FIELDS) and len(y) == len(TARGETS), "shape")
                # Keep both versions of the same drawing and every cut
                # of a given parent character on the same side of a split.
                if inside:
                    signature = tuple(x)
                    combine(k, repeats.setdefault(signature, k))
                rows.append((k, x, y))
    labels, x, y = zip(*rows, strict=True)
    groups = np.array([root(k) for k in labels])
    folds = np.array(
        [int(sha256(f"kanji/{k}".encode()).hexdigest()[:9], 16) % 5 for k in groups]
    )
    return (
        np.array(labels),
        groups,
        folds,
        np.array(x, dtype=np.float32),
        np.array(y, dtype=np.float32),
    )


def features(x):
    t = x.copy()
    t[:, LOGS] = np.log1p(t[:, LOGS])
    return t


def data(x, y):
    x = features(x)
    center = x.mean(0)
    scale = x.std(0).clip(0.08)
    avg = np.median(y, axis=0)
    sd = y.std(0).clip(0.75)
    return center, scale, avg, sd


def limit(p, x):
    """Keep the contour directed and in its own bay. All lengths in 1000/em."""
    out = np.array(p, dtype=np.float64).copy()
    _, width, up, _, ink, *_ = x.T
    gap, rise, span, apex, foot, toe, a, b, c, d, e, f, g, h = out.T
    gap[:] = np.clip(gap, 0, np.minimum(110, width * 0.52))
    span[:] = np.clip(span, 8, (width - gap) * 0.985)
    rise[:] = np.clip(rise, 1.0, np.maximum(1.0, up - 0.5))
    apex[:] = np.clip(apex, span * 0.18, span * 0.92)
    foot[:] = np.clip(foot, 3, apex * 0.94)
    toe[:] = np.clip(toe, 1, ink + rise - 1)
    a[:] = np.clip(a, 0, foot)
    b[:] = 0
    c[:] = np.clip(c, 0, a)
    d[:] = np.clip(d, 0, toe)
    e[:] = np.clip(e, 0, apex)
    f[:] = np.clip(f, toe, rise + ink)
    g[:] = np.clip(g, e, apex)
    h[:] = np.clip(h, f, rise + ink)
    return out


def model_from_layers(layers, params):
    c, s, m, d = params
    return {
        "version": 1,
        "center": c.tolist(),
        "scale": s.tolist(),
        "mean": m.tolist(),
        "dev": d.tolist(),
        "layers": layers,
    }


def predict(model, x):
    z = (features(x.astype("d")) - model["center"]) / model["scale"]
    for i, layer in enumerate(model["layers"]):
        z = z @ np.array(layer["weight"]).T + layer["bias"]
        if i != len(model["layers"]) - 1:
            z = z / (1.0 + np.exp(-z))
    return z * model["dev"] + model["mean"]


def train(name, x, y, device, steps):
    if name == "median":
        return np.stack([np.median(y[x[:, 0] == w], axis=0) for w in (-1, 0, 1)])
    params = data(x, y)
    c, s, m, d = params
    z = (features(x) - c) / s
    t = (y - m) / d
    if name == "ridge":
        fit = Ridge(alpha=7.0).fit(z, t)
        return model_from_layers(
            [{"weight": fit.coef_.tolist(), "bias": fit.intercept_.tolist()}], params
        )
    torch.manual_seed(SEED)
    net = nn.Sequential(
        nn.Linear(8, 32), nn.SiLU(), nn.Linear(32, 32), nn.SiLU(), nn.Linear(32, 14)
    ).to(device)
    opt = torch.optim.AdamW(
        net.parameters(), lr=0.009, weight_decay=0.012, foreach=False
    )
    decay = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps, eta_min=0.00036)
    X, T = [torch.as_tensor(v, device=device) for v in (z, t)]
    weights = torch.as_tensor(
        np.where(x[:, -1:] == 1, 3.0, 1.0).astype("f"), device=device
    )
    importance = torch.tensor(
        [3.0, 2.0, 1.6, 1.0, 0.6, 0.7, 0.4, 0.1, 0.4, 0.4, 0.8, 0.8, 0.4, 0.4],
        device=device,
    )
    for _ in range(steps):
        opt.zero_grad(set_to_none=True)
        diff = net(X) - T
        loss = (
            weights * importance * (torch.sqrt(diff.square() + 0.15) - 0.15**0.5)
        ).mean()
        loss.backward()
        opt.step()
        decay.step()
        pace(device)
    require(torch.isfinite(loss).item(), "fit failed")
    layers = [
        {
            "weight": l.weight.detach().cpu().tolist(),
            "bias": l.bias.detach().cpu().tolist(),
        }
        for l in net
        if isinstance(l, nn.Linear)
    ]
    return model_from_layers(layers, params)


def chosen(name, inside):
    if name in ("median", "inside", "ridge"):
        return inside
    if name == "alone":
        return ~inside
    return np.ones(len(inside), dtype=bool)


def fit(name, x, y, trainset, tests, device, steps):
    use = trainset & chosen(name, x[:, -1] == 1)
    a = x.copy()
    if name in ("general", "alone"):
        a[:, -1] = 0
    model = train(name, a[use], y[use], device, steps)
    pred = (
        model[(x[tests, 0] + 1).astype(int)]
        if name == "median"
        else predict(model, a[tests])
    )
    return model, limit(pred, x[tests])


def score(y, guess, x):
    # Local landmark errors. These quantities alone are not a quality score.
    err = np.abs(y[:, :6] - guess[:, :6])
    up = x[:, 2]
    diff = lambda a: np.minimum(a[:, 0], up - a[:, 1])
    air = np.abs(diff(y) - diff(guess))
    # Displacement of each landmark relative to the wall. Do not give a
    # free translation of the tip if the air gap prediction was wrong.
    move = guess[:, 0] - y[:, 0]
    top = np.hypot(move + guess[:, 3] - y[:, 3], guess[:, 1] - y[:, 1])
    beak = np.hypot(move, guess[:, 5] - y[:, 5])
    seat = np.abs(move + guess[:, 2] - y[:, 2])
    return np.column_stack([err, air, (top + beak + seat) / 3])


def summary(rows):
    return dict(
        zip((*TARGETS[:6], "air", "landmarks"), rows.mean(0).tolist(), strict=True)
    )


def interval(delta, parents):
    _, index = np.unique(parents, return_inverse=True)
    mass = np.bincount(index)
    data = np.bincount(index, weights=delta)
    res = np.random.default_rng(SEED).integers(0, len(mass), size=(4000, len(mass)))
    boot = data[res].sum(1) / mass[res].sum(1)
    return {
        "delta": float(delta.mean()),
        "ci": np.percentile(boot, [2.5, 97.5]).tolist(),
        "better": int(sum(delta < -0.02)),
        "worse": int(sum(delta > 0.02)),
    }


def run(device, steps):
    labels, groups, folds, x, y = collect()
    inside = x[:, -1] == 1
    scores = defaultdict(lambda: np.zeros(y.shape, dtype="d"))
    print(
        "Training",
        len(inside),
        int(sum(inside)),
        len(set(labels[inside])),
        len(set(groups[inside])),
        Counter(folds[inside].tolist()),
        flush=True,
    )
    for k in range(5):
        use = folds != k
        tests = ~use & inside
        for method in METHODS:
            _, test = fit(method, x, y, use, tests, device, steps)
            scores[method][tests] = test
        print(
            "held-out",
            k,
            {
                m: round(summary(score(y[tests], v[tests], x[tests]))["landmarks"], 3)
                for m, v in scores.items()
            },
            flush=True,
        )
    compare = {
        k: score(y[inside], pred[inside], x[inside]) for k, pred in scores.items()
    }
    info = {
        "seed": SEED,
        "steps": steps,
        "inputs": list(FIELDS),
        "targets": list(TARGETS),
        "sources": {f: read(HOME / (f + ".json")) for f in FACES},
        "broad": int(sum(~inside)),
        "enclosed": int(sum(inside)),
        "glyphs": len(set(labels[inside])),
        "families": len(set(groups[inside])),
        "folds": np.bincount(folds[inside]).tolist(),
        "held": {m: summary(a) for m, a in compare.items()},
        "difference": {
            k: {
                m: interval(compare["joint"][:, j] - a[:, j], groups[inside])
                for m, a in compare.items()
                if m != "joint"
            }
            for k, j in [("gap", 0), ("air", -2), ("landmarks", -1)]
        },
    }
    for m, err in info["held"].items():
        print(m, {k: round(v, 3) for k, v in err.items()})
    tag = HOME / "fit"
    tag.mkdir(exist_ok=True)
    np.savez(
        tag / "cv.npz",
        x=x[inside],
        y=y[inside],
        labels=labels[inside],
        groups=groups[inside],
        folds=folds[inside],
        **{k: a[inside] for k, a in scores.items()},
    )
    info["models"] = {}
    for m in ["median", "ridge", "inside", "joint", "general", "alone"]:
        model, _out = fit(m, x, y, np.ones(len(x), dtype=bool), inside, device, steps)
        if m == "median":
            model = {"prior": model.tolist()}
        path = tag / (m + ".json")
        path.write_text(pack(model) + "\n")
        info["models"][m] = hash_of(path)
    (tag / "summary.json").write_text(pack(info) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    p.add_argument("--steps", type=int, default=245)
    a = p.parse_args()
    torch.set_num_threads(1)
    run(torch.device(a.device), a.steps)
