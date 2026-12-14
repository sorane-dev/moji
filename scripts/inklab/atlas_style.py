"""Choose a distribution over shapes from disjoint style specimens.

Train leave-family-out on the 40 training faces alone. The learned metric
balances ink, posture, width, local turns, and normalized drawing. It must
predict the topology and design of letters *other than* those observed.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax

from atlas_data import CHARS
from kana_data import PANEL, OFFER, REF, KREF, properties, index, read, positions
from kana_rules import TypeRules, groups, weights
from sources import ROOT, hash_of

BLOCKS = ["color", "pose", "direction", "chords", "endings", "drawing"]


def markers(x, props):
    # Signed variation of the tangent in neighborhoods at two scales.
    # A convex tip and a re-entrant corner have opposite signs. Accumulate
    # by orientation to distinguish, for example, the ends of horizontals.
    a = x.astype(np.float32) / 255.0
    b = cv2.GaussianBlur(a, (7, 7), 0.94)
    dx = cv2.Sobel(b, -1, 1, 0, scale=0.125)
    dy = cv2.Sobel(b, -1, 0, 1, scale=0.125)
    mass = np.hypot(dx, dy)
    ids = mass > 0.14
    vx = dx[ids]
    vy = dy[ids]
    w = mass[ids]
    if len(w) < 8:
        raise ValueError("手本に方向を判定できる線がありません")
    theta = np.arctan2(vy, vx) * 4.0 / np.pi + 0.5
    bucket = np.floor(theta).astype(int) % 8
    x0, y0 = [v.astype(np.float32) for v in np.nonzero(ids)[::-1]]

    def angle(t):
        q = t[:, None] * np.arange(1, 4, dtype=np.float32)
        step = (
            np.column_stack((x0, y0))[:, None]
            + q[:, :, None] * np.column_stack((-vy / w, vx / w))[:, None]
        )
        proj = cv2.remap(np.stack([dx, dy], -1), step.astype("float32"), None, cv2.INTER_LINEAR)
        norm = np.maximum(0.01, np.linalg.norm(proj, axis=-1))
        return (vx[:, None] * proj[..., 1] - vy[:, None] * proj[..., 0]) / (w[:, None] * norm)

    unit = np.ones_like(w)
    tangent = (angle(unit) - angle(-unit)) * 0.5
    z = []
    for k in [0, 2]:
        value = np.clip(tangent[:, k] * 4.0 + 2.5, 0, 4).astype(int)
        block = np.bincount(5 * bucket + value, weights=w, minlength=40)
        z.extend(np.sqrt(block / w.sum()))
    # A blurred silhouette in moment-normalized coordinates. Only this
    # small feature, not a full-resolution specimen, is kept at inference.
    scale = 128 * np.exp(props[3:5]) / 4.15
    shift = 128 * props[1:3] - scale * 11.5 - 0.5
    table = np.column_stack([np.diag(scale), shift])
    y = cv2.warpAffine(
        cv2.GaussianBlur(a, (15, 15), 2.3),
        table,
        (24, 24),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
    )
    return np.asarray(z), y.ravel() / max(0.001, float(np.linalg.norm(y)))


def describe(images, props, rule, ids):
    arr = rule.whiten(props, ids)
    marks, coarse = map(
        np.stack, zip(*(markers(x, y) for x, y in zip(images, props, strict=True)), strict=True)
    )
    return dict(
        color=arr[:, :1],
        pose=arr[:, 1:6],
        direction=arr[:, 6:10],
        chords=arr[:, 10:],
        endings=marks,
        drawing=coarse,
    )


def distances(x, y):
    return np.stack([np.mean(np.abs(x[name] - y[name]), axis=-1) for name in BLOCKS], axis=-1)


def problem(x, y, topologies, group, regularity):
    # Studentized expected error plus the log probability of observing
    # the held-out number of islands and counters. A small background avoids
    # divergence for topology signatures with no surviving example.
    f = x.shape[1]
    face = weights(PANEL["train"])
    prior = np.broadcast_to(np.log(face), (f, f)).copy()
    for cols in group:
        prior[np.ix_(cols, cols)] = -1.0e4
    coef = face[None, :, None] / len(x)

    def objective(p, trace=False):
        w = softmax(prior[None] - x @ p, axis=2)
        diff = (w @ y) - y[None]
        err = np.mean(diff**2, axis=-1, keepdims=True)
        p1 = (w * topologies).sum(2, keepdims=True)
        loss = 0.55 * err - 0.45 * np.log(0.025 + p1)
        actual = float((loss * coef).sum())
        if trace:
            return actual, float(np.sum(err * coef)), float(np.sum(p1 * coef))
        grad = 1.1 / len(y.T) * (diff @ y.T) - 0.45 * topologies / (0.025 + p1)
        direction = w * (grad - (grad * w).sum(2, keepdims=True))
        dp = -np.einsum("okj,okjd->d", direction * coef, x)
        return actual + regularity * float(p @ p), dp + 2.0 * regularity * p

    return objective


def train(root, seed):
    out = root / "kana-atlas"
    rule = TypeRules.load(root)
    data = read(root)[positions("train")]
    table = np.load(root / "kana/measured.npy")[0]
    desc = [describe(x, y, rule, np.arange(len(y))) for x, y in zip(data, table, strict=True)]
    saved = {k: np.stack([z[k] for z in desc]).astype(np.float32) for k in BLOCKS}
    dist = np.stack([distances(saved, d) for d in desc])
    scale = dist.mean((0, 1))
    cost = dist / scale.clip(min=0.00001)
    with np.load(out / "rings.npz") as z:
        signature = z["shape"]
    # Cross-family prediction, evaluation on all 38 kana held out of the
    # reference inventory *within training faces*. Test fonts are absent.
    query = "".join(c for c in CHARS if c not in OFFER)
    match = np.stack(
        [
            (signature[:, None, j] == signature[None, :, j]).all(-1)
            for j, c in enumerate(CHARS)
            if c in query
        ],
        2,
    )
    overlap = match.mean(2)
    ids = index(query)
    features = rule.whiten(table[:, ids], ids)[:, :, :10].reshape(len(table), -1)
    rng = np.random.default_rng(seed)
    panels = [REF, KREF, REF + KREF]
    for n in [1, 2, 4, 8, 16]:
        panels += ["".join(rng.choice(list(OFFER), size=n, replace=False)) for _ in range(14)]
    observed = np.stack([cost[:, :, index(s)].mean(2) for s in panels])
    test = problem(observed, features, overlap, groups(PANEL["train"]), 0.0025)
    result = minimize(
        test, np.ones(len(BLOCKS)), jac=True, bounds=[(0.0, 15.0)] * len(BLOCKS), method="L-BFGS-B"
    )
    p = result.x
    print(result.message, p, flush=True)
    print("zero", test(p * 0, True), "empirical", test(p, True), flush=True)
    np.savez_compressed(out / "style.npz", **saved, scale=scale, strength=p, properties=table)
    cfg = dict(
        faces=PANEL["train"],
        panels=panels,
        seed=seed,
        prior=weights(PANEL["train"]).tolist(),
        names=BLOCKS,
        metric=p.tolist(),
        baseline=test(p * 0, True),
        score=test(p, True),
        rules=hash_of(root / "kana/rules.npz"),
        table=hash_of(out / "style.npz"),
    )
    (out / "style.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1) + "\n")


class Style:
    def __init__(self, root):
        self.rules = TypeRules.load(root)
        folder = root / "kana-atlas"
        self.cfg = json.loads((folder / "style.json").read_text())
        if self.cfg["rules"] != hash_of(root / "kana/rules.npz") or self.cfg["table"] != hash_of(
            folder / "style.npz"
        ):
            raise ValueError("書風の尺度が一致しません")
        with np.load(folder / "style.npz") as f:
            self.data = dict(f)

    def likelihood(self, letters, imgs):
        if not letters:
            return np.zeros(len(PANEL["train"]))
        seen = index(letters)
        given = describe(imgs, properties(imgs), self.rules, seen)
        y = {name: self.data[name][:, seen] for name in BLOCKS}
        g = distances(y, given) / self.data["scale"][seen].clip(min=0.00001)
        return -g.mean(1) @ self.data["strength"]

    def estimate(self, text, letters, images):
        if set(text) & set(letters):
            raise ValueError("手本と作る字の重複があります")
        if not letters:
            return self.rules.mean[index(text)], self.rules.scale[index(text)]
        return self.rules.estimate(properties(images), letters, text)

    def select(self, letters, imgs, temperature=1.0):
        if not 0.0 < temperature <= 10:
            raise ValueError("書風の分散を確認してください")
        return softmax(np.log(self.cfg["prior"]) + self.likelihood(letters, imgs) / temperature)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--seed", type=int, default=388201)
    train(**vars(p.parse_args()))
