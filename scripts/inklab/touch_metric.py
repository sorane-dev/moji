"""Estimate which trained form to borrow without making weight the label.

Mixtures are fitted over series left out together by maker. The profile used
for the amount of ink and placement remains the same in every condition.
"""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.spatial.distance import cdist
from scipy.special import softmax

from atlas_style import BLOCKS, Style, describe, distances
from kana_data import PANEL, SEQUENCE, QUERY, positions, properties, index, HIRA, KATA
from kana_rules import groups, weights
from panel_context import PLATES, read_json, write
from sources import hash_of, ROOT
from touch_infer import Model

NETWORKS = ("series", "cut", "zoom")
KEYS = (*BLOCKS, "pooled", "slant", *NETWORKS)
FOLDER = "touch-metric"
SETTINGS = {
    "series": ["series"],
    "cut": ["cut"],
    "zoom": ["zoom"],
    "hist": ["pooled"],
    "morph": list(KEYS[:8]),
    "hybrid": list(KEYS),
}


def pooled(v):
    # Each histogram is a square root of normalized arc-direction mass.
    # Pool in probability units before computing Hellinger distance.
    return np.sqrt(np.mean(v**2, axis=-2))


def angular(d):
    return d[..., 1:].mean(-2)


def gram(x):
    return np.sqrt(np.maximum(0.0, 2.0 - 2.0 * np.einsum("ikd,jkd->ijk", x, x)))


def by_ref(filenames, raw, rows, ids):
    hist = pooled(rows["endings"][:, ids])
    angle = angular(rows["direction"][:, ids])
    return np.concatenate(
        [
            raw[:, :, ids].mean(2),
            cdist(hist, hist)[..., None],
            cdist(angle, angle)[..., None],
            *[x[:, :, ids].mean(2)[..., None] for x in filenames],
        ],
        axis=2,
    )


def cost(x):
    return x / max(x.mean(), 1.0e-7)


def forecast(root, data, measure):
    # No absolute boldness in this target. Placement and blackness are
    # already specified by a separate regression on the reference panel.
    f = len(PANEL["train"])
    ids = index(QUERY)
    with np.load(root / "kana-atlas/rings.npz") as z:
        h = z["shape"][:, [(HIRA + KATA).index(c) for c in QUERY]]
    topology = (h[:, None] != h[None, :]).any(-1).mean(-1)
    hist = pooled(data["endings"][:, ids])
    angle = angular(data["direction"][:, ids])
    drawing = measure[:, :, ids, BLOCKS.index("drawing")].mean(2)
    assert hist.shape[0] == f
    sources = [cost(cdist(hist, hist)), cost(cdist(angle, angle)), cost(topology), cost(drawing)]
    return np.stack(sources, -1) @ np.array([0.38, 0.16, 0.26, 0.20])


def select(x, loss):
    n = x.shape[-1]
    prior = weights(PANEL["train"])
    logs = np.broadcast_to(np.log(prior), loss.shape).copy()
    for g in groups(PANEL["train"]):
        logs[np.ix_(g, g)] = -1.0e4
    kernel = np.exp(-3.2 * loss)
    prob = prior[None, :, None] / len(x)

    def evaluate(p, check=False):
        w = softmax(logs - np.matmul(x, p), axis=2)
        mass = (w * kernel).sum(-1, keepdims=True) + 1.0e-6
        log = float(-np.sum(prob * np.log(mass)))
        if check:
            return [
                log,
                float((w * loss * prob).sum()),
                float((prob / (w * w).sum(-1, keepdims=True)).sum()),
            ]
        e = kernel / mass
        direction = w * (e - (e * w).sum(-1, keepdims=True))
        pen = 0.0027
        gradient = np.einsum("nijd,nij->d", x, direction * prob)
        return log + pen * (p @ p), gradient + 2.0 * pen * p

    fit = minimize(evaluate, np.ones(n), bounds=[(0.0, 14.0)] * n, jac=True, method="L-BFGS-B")
    if not fit.success:
        raise RuntimeError(fit.message)
    return fit.x, evaluate(fit.x, True)


def learn(root):
    style = Style(root)
    bank = style.data
    features = []
    settings = {}
    for key in NETWORKS:
        file = root / ("touch-" + key)
        info = read_json(file / "switch.json")
        assert info["features"] == hash_of(file / "features.npy") and info["labels"] == SEQUENCE
        assert info["net"] == hash_of(file / "model.safetensors")
        # Only the 40 training cuts are read by the calibration below.
        z = np.load(file / "features.npy")[positions("train")].astype(float)
        features.append(gram(z))
        settings[key] = info["net"]
    raw = np.stack(
        [distances(bank, {k: bank[k][i] for k in BLOCKS}) for i in range(len(PANEL["train"]))]
    ) / bank["scale"].clip(1.0e-5)
    target = forecast(root, bank, raw)
    panels = list(dict.fromkeys([*PLATES.values(), *style.cfg["panels"]]))
    m = np.stack([by_ref(features, raw, bank, index(r)) for r in panels])
    x = m / m.mean((1, 2), keepdims=True).clip(1.0e-6)
    models = {}
    for key, bases in SETTINGS.items():
        active = [KEYS.index(b) for b in bases]
        v, values = select(x[..., active], target)
        coeff = np.zeros(len(KEYS))
        coeff[active] = v
        models[key] = dict(metric=coeff.tolist(), training=values)
        print(key, np.round(coeff, 3), np.round(values, 4), flush=True)
    dest = root / FOLDER
    dest.mkdir(parents=True, exist_ok=True)
    write(
        dest / "weights.json",
        dict(
            keys=KEYS,
            functions=SETTINGS,
            models=models,
            refs=panels,
            models_sha=settings,
            training=PANEL["train"],
            metric=hash_of(root / "kana-atlas/style.json"),
            rings=hash_of(root / "kana-atlas/rings.npz"),
        ),
    )


class Choice:
    def __init__(self, root, style):
        self.meta = read_json(root / FOLDER / "weights.json")
        self.sha = hash_of(root / FOLDER / "weights.json")
        self.style = style
        self.prior = weights(PANEL["train"])
        a = style.data
        self.train = {
            k: np.load(root / ("touch-" + k) / "features.npy")[positions("train")].astype(float)
            for k in NETWORKS
        }
        self.network = {k: Model(root, k) for k in NETWORKS}
        assert self.meta["models_sha"] == {k: v.sha for k, v in self.network.items()}
        self.raw = np.stack(
            [distances(a, {k: a[k][i] for k in BLOCKS}) for i in range(len(self.prior))]
        ) / a["scale"].clip(1.0e-5)
        self.neural = [gram(self.train[k]) for k in NETWORKS]
        self.scales = {}

    def analyze(self, refs, x):
        if not refs or len(set(refs)) != len(refs):
            raise ValueError("use distinct observations")
        ids = index(refs)
        v = self.style.data
        q = describe(x, properties(x), self.style.rules, ids)
        d = distances({k: v[k][:, ids] for k in BLOCKS}, q) / v["scale"][ids].clip(1.0e-5)
        hist = np.linalg.norm(pooled(v["endings"][:, ids]) - pooled(q["endings"]), axis=1)
        ang = np.linalg.norm(angular(v["direction"][:, ids]) - angular(q["direction"]), axis=1)
        features = [d.mean(1), hist[:, None], ang[:, None]]
        for key in NETWORKS:
            observation = self.network[key].predict(x)
            corr = (self.train[key][:, ids] * observation).sum(2)
            features.append(np.sqrt(np.maximum(0.0, 2.0 - 2.0 * corr)).mean(1, keepdims=True))
        if refs not in self.scales:
            self.scales[refs] = by_ref(self.neural, self.raw, v, ids).mean((0, 1)).clip(1.0e-6)
        measured = np.concatenate(features, 1) / self.scales[refs]
        logit = {"old": -d.mean(1) @ v["strength"]}
        for name, config in self.meta["models"].items():
            logit[name] = -measured @ np.array(config["metric"])
        return {k: softmax(np.log(self.prior) + v) for k, v in logit.items()}


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    learn(p.parse_args().root)
