"""Probabilistic completion of a typeface's measurements from any subset.

A design is the sum of a correlated deviation in the span of training faces
and smaller independent corrections shared by all letters and by one script.
The covariance, hyperparameters and reference lists are learned on TRAIN only.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from kana_data import (
    CORE,
    HIRA,
    KATA,
    KREF,
    OFFER,
    PANEL,
    QUERY,
    REF,
    SEQUENCE,
    family,
    index,
    positions,
)
from sources import ROOT, hash_of


def weights(names):
    fam = [family(x) for x in names]
    w = np.array([1 / fam.count(k) for k in fam])
    return w / w.sum()


def groups(names):
    fam = np.array(list(map(family, names)))
    return [np.flatnonzero(fam == k) for k in np.unique(fam)]


def script(c):
    return 1 if c in HIRA else 2 if c in KATA else 0


# Each observation is a vector. Keep the many overlapping chord measurements
# from overwhelming blackness and mass distribution by sheer feature count.
WEIGHTS = np.array([2.0, 0.7, 0.7, 0.78, 0.78, 0.34, 0.85, 1.0, 0.4, 0.45] + [0.17] * 16)
DISPLAY = len(CORE)


def zscore(v, w):
    mu = np.einsum("n,nij->ij", w, v)
    delta = v - mu
    variance = np.einsum("n,nij->ij", w, delta * delta)
    pooled = np.median(variance, axis=0, keepdims=True)
    scale = np.sqrt(0.44 * variance + 0.56 * pooled + 1.0e-12)
    return mu, scale


class TypeRules:
    def __init__(self, mean, scale, basis, noise):
        self.mean = mean
        self.scale = scale
        self.basis = basis
        self.noise = noise

    @classmethod
    def fit(cls, x, families, noise, share=0.0, separate=0.0):
        w = weights(families)
        mu, s = zscore(x, w)
        # Last dimension indexes latent degrees of freedom.
        span = (((x - mu) / s) * np.sqrt(w)[:, None, None]).transpose(1, 2, 0)
        components = [span]
        j = np.arange(x.shape[-1])
        if share > 0.0:
            components.append(np.broadcast_to(share * np.eye(len(j)), (*mu.shape, len(j))))
        if separate > 0.0:
            scripts = np.array([script(c) for c in SEQUENCE])
            components.append(np.eye(len(j) * 3)[len(j) * scripts[:, None] + j] * separate)
        return cls(mu, s, np.concatenate(components, -1), noise / WEIGHTS)

    @classmethod
    def load(cls, root):
        with np.load(root / "kana/rules.npz") as z:
            return cls(*(z[k] for k in ("mean", "scale", "basis", "noise")))

    def whiten(self, measures, seen):
        return (measures - self.mean[seen]) / self.scale[seen]

    def solve(self, seen, unknown):
        """Gain matrix in observed units, posterior uncertainty before residual."""
        d = self.mean.shape[1]
        size = self.basis.shape[-1]
        response = self.basis[seen].reshape(-1, size)
        emit = self.basis[unknown].reshape(-1, size)
        precision = np.repeat((1 / self.noise)[None], len(seen), axis=0).reshape(-1)
        weighted = precision[:, None] * response
        covariance = np.linalg.inv(np.eye(size) + response.T @ weighted)
        gain = emit @ covariance
        variance = (gain * emit).sum(1).reshape(len(unknown), d)
        return gain @ weighted.T, variance

    def estimate(self, measures, letters, target=QUERY):
        ids = index(letters)
        goal = index(target)
        if len(set(letters)) != len(letters):
            raise ValueError("各見本は一回ずつ指定してください")
        if measures.shape[-2:] != self.mean[ids].shape:
            raise ValueError("手本の数が一致しません")
        k, v = self.solve(ids, goal)
        z = self.whiten(measures, ids).reshape(*measures.shape[:-2], -1)
        f = (z @ k.T).reshape(*measures.shape[:-2], len(goal), -1)
        return self.mean[goal] + self.scale[goal] * f, self.scale[goal] * np.sqrt(np.maximum(v, 0))

    def acquire(self, options=OFFER, targets=QUERY, seen="", n=16, criterion="joint"):
        """Minimize posterior variance over specified query attributes.

        Acquisition as implemented here depends on the set, not on the
        observed values. This restriction is testable and intentional.
        """
        if not n or not targets:
            return "", []
        candidates = [c for c in options if c not in seen + targets]
        if len(set(candidates)) != len(candidates):
            raise ValueError("duplicate candidate")
        z = self.basis[index(targets), :DISPLAY].copy()
        if criterion == "black":
            z[:, 1:] = 0
        elif criterion == "placement":
            z[:, [0, 6, 7, 8, 9]] = 0
        elif criterion != "joint":
            raise ValueError(criterion)
        z = z.reshape(-1, z.shape[-1])
        cost = z.T @ z / len(z)
        cov = np.eye(z.shape[-1])
        sensor = self.basis / self.noise[:, None] ** 0.5
        result = ""
        profile = []

        def update(c):
            h = sensor[SEQUENCE.index(c)]
            v = h @ cov
            return v.T @ np.linalg.solve(np.eye(h.shape[0]) + v @ h.T, v)

        for k in seen:
            cov -= update(k)
        for _ in range(min(len(candidates), n)):
            w = cost @ cov
            trial = sensor[index(candidates)]
            v = trial @ cov
            T = v @ trial.transpose(0, 2, 1) + np.eye(trial.shape[1])[None]
            U = (v @ cost) @ v.transpose(0, 2, 1)
            risk = np.trace(w)
            score = np.trace(np.linalg.solve(T, U), axis1=1, axis2=2)
            top = int(np.argmax(score))
            k = candidates.pop(top)
            result += k
            cov -= update(k)
            cov = (cov + cov.T) * 0.5
            profile.append(dict(char=k, before=float(risk), after=float(np.trace(cost @ cov))))
        return result, profile


def select(root):
    folder = root / "kana"
    x = np.load(folder / "properties.npy")[positions("train")]
    names = PANEL["train"]
    # Select the shared vs script-specific priors on leave-one-family-out
    # folds. Never inspect the evaluation faces, even for the reference order.
    sets = ["あ", "日", "シ", REF, KREF, "あいうえお", "ムテきの", "川口ねア", KREF[:8], KREF[8:]]
    rng = np.random.default_rng(183001)
    for count in [1, 2, 4, 8, 16]:
        for _ in range(4):
            sets.append("".join(rng.choice(list(OFFER), count, replace=False)))
    data = []
    for test in groups(names):
        train = [i for i in range(len(names)) if i not in test]
        data.append((train, test))
    q = index(QUERY)
    trials = []
    for share, separate in [
        (0.0, 0.0),
        (0.35, 0.0),
        (0.25, 0.25),
        (0.4, 0.5),
        (0.65, 0.35),
        (0.65, 0.65),
        (0.9, 0.25),
        (1.15, 0.45),
        (1.4, 0.25),
        (1.8, 0.35),
    ]:
        for noise in (0.025, 0.1, 0.2, 0.4, 0.7, 1.0, 2.0, 4.0):
            spans = []
            for train, test in data:
                net = TypeRules.fit(x[train], [names[i] for i in train], noise, share, separate)
                scores = []
                for case in sets:
                    estimated, _ = net.estimate(x[test][:, index(case)], case)
                    residual = (estimated - x[test][:, q]) / net.scale[q]
                    scores.append(np.mean(np.abs(residual[..., :DISPLAY])))
                spans.append(float(np.mean(scores)))
            trials.append(
                dict(mae=float(np.mean(spans)), noise=noise, share=share, separate=separate)
            )
        print("training cross-validation", min(trials, key=lambda a: a["mae"]), flush=True)
    chosen = min(trials, key=lambda v: v["mae"])
    net = TypeRules.fit(x, names, **{k: chosen[k] for k in ("noise", "share", "separate")})
    orders = {}
    profiles = {}
    for case, pool, goal, loss in [
        ("all", OFFER, QUERY, "joint"),
        ("kana", OFFER[16:], QUERY, "joint"),
        ("black", OFFER, QUERY, "black"),
        ("position", OFFER, QUERY, "placement"),
        ("hira", OFFER, QUERY[:19], "joint"),
        ("kata", OFFER, QUERY[19:], "joint"),
        ("kanji", REF, QUERY, "joint"),
    ]:
        orders[case], profiles[case] = net.acquire(pool, goal, criterion=loss)
    np.savez(folder / "rules.npz", mean=net.mean, scale=net.scale, basis=net.basis, noise=net.noise)
    result = dict(
        names=names,
        training_scores=trials,
        best=chosen,
        sets=sets,
        sha=hash_of(folder / "rules.npz"),
        orders=orders,
        profiles=profiles,
        goal=QUERY,
        pool=OFFER,
    )
    (folder / "design.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    print(orders)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    select(**vars(ap.parse_args()))
