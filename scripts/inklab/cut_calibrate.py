"""Fit the residual cut to a few example letters by normal observations.

Predict a field first, then fit the same small head across *all* supporting
letters. There are no target characters in these matrices. The candidate
and support can have dissimilar curves, or the support can be raster only.
"""

import numpy as np

from cut_design import family
from cut_geometry import prepare
from cut_motion import curves, positive_links
from cut_style import REFERENCES, miter_motion, value
from elastic_curves import Contours, Form
from print_data import distance, matrix, indices, KANA
from sources import fonts

CALIBRATE = ("refit", "tune", "adapt", "adapt4", "weak", "flex", "local", "manual", "splitfit")


def mode_values(item, features, s, mode):
    x = item["x"].astype(float)
    base = item["base"].astype(float)
    eye = np.broadcast_to(np.eye(2), base.shape)
    bases = [base, eye, eye * (x[:, None, :] / 64.0 - 1.0)]
    scale = [0.004, 0.004, 0.012, 0.012, 0.017, 0.017]
    basic = miter_motion(base, x, s, "body")
    initial = basic if mode in ("refit", "manual") else features[:, :2]
    if mode in ("adapt", "adapt4", "weak", "flex", "local", "manual", "splitfit"):
        # Compare to the same ridge adaptation with hand-engineered
        # geometry, without the 64 learned hidden features.
        if mode in ("local", "manual"):
            h = np.c_[item["geo"].astype(float), item["view"] / 127.5 - 1.0]
            h = h / np.linalg.norm(h, axis=-1, keepdims=True).clip(1.0)
        else:
            h = features[:, 2:]
            h = h / np.sqrt(h.shape[1])
        k = h.shape[1]
        bases.append((h[:, :, None, None] * eye[:, None, :, :]).reshape(len(x), k * 2, 2))
        scale.extend([{"weak": 0.035, "flex": 0.0015}.get(mode, 0.006)] * (k * 2))
    return initial, np.concatenate(bases, axis=1), np.asarray(scale)


def support(root, src, key, chars):
    face = Contours(fonts(root)[src])
    forms = [Form(face.get(c)) for c in chars]
    face.close()
    items = [prepare(f.paths) for f in forms]
    imgs = matrix(root, key)[indices(chars), :, :, 0]
    return forms, items, imgs


def fit(forms, items, images, features, condition, mode, rounds=4):
    # Derivatives are with respect to the motion before inequalities
    # are imposed. Reapply those inequalities at each iteration.
    data = []
    for form, it, target, h in zip(forms, items, images, features, strict=True):
        init, modes, penalty = mode_values(it, h, condition, mode)
        pos, _, n, w = form.geometry(form.x)
        src = distance(it["img"])
        vis = (value(src, pos - 0.75 * n) - value(src, pos + 0.75 * n)).clip(0.01, 1.0)
        weights = w * vis
        delta = form.M @ modes.reshape(len(modes), -1)
        phi = delta.reshape(len(pos), len(penalty), 2)
        data.append(
            (form, it, distance(target), value(src, pos), init, modes, phi, weights / weights.sum())
        )
    beta = np.zeros_like(penalty)
    for _ in range(rounds):
        design = []
        residual = []
        norm = []
        for form, it, goal, offset, init, modes, phi, w in data:
            d = init + np.einsum("ndx,d->nx", modes, beta)
            p = positive_links(form.x, it["adj"][:, 1], d)
            r, _, n, _ = form.geometry(form.x + p)
            v = (value(goal, r) - offset).clip(-3.0, 3.0)
            design.append(np.einsum("mdx,mx->md", phi, n))
            residual.append(v)
            norm.append(w / np.sqrt(1.0 + (v / 0.72) ** 2))
        a = np.vstack(design)
        b = np.concatenate(residual)
        weight = np.concatenate(norm) / len(data)
        gram = (a.T * weight) @ a
        rhs = a.T @ (weight * b)
        step = np.linalg.solve(gram + np.diag(penalty), rhs - penalty * beta)
        beta += 0.75 * step
        if not np.isfinite(beta).all():
            raise FloatingPointError("non-finite reference adjustment")
    return beta


class Adapter:
    def __init__(self, panel, net, key):
        self.panel = panel
        self.net = net
        self.key = key
        self.context = {}
        self.model = {}
        self.queries = {}

    def learn(self, ref, mode):
        k = (ref, mode)
        if k in self.model:
            return self.model[k]
        p = self.panel
        s = p.supports[self.key][ref]
        if ref not in self.context:
            chars = REFERENCES[ref]
            assert not set(chars) & set(p.chars)
            forms, items, images = support(p.root, family(p.family)[0], self.key, chars)
            feats = curves(
                self.net, items, [s] * len(chars), [c in KANA for c in chars], features=True
            )
            self.context[ref] = (forms, items, images, feats)
        self.model[k] = fit(*self.context[ref], s, mode)
        return self.model[k]

    def run(self, method):
        reference = "four" if method == "adapt4" else "match"
        scheme = "adapt" if method == "adapt4" else method
        if method == "splitfit":
            reference, scheme = "split", "adapt"
        p = self.panel
        refs = p.refs(self.key, reference)
        if reference not in self.queries:
            self.queries[reference] = curves(self.net, p.items, refs, p.script, features=True)
        result = []
        for item, h, s, group in zip(
            p.items, self.queries[reference], refs, p.keys(reference), strict=True
        ):
            beta = self.learn(group, scheme)
            init, basis, _ = mode_values(item, h, s, scheme)
            step = init + np.einsum("ndx,d->nx", basis, beta)
            result.append(positive_links(item["x"].astype(float), item["adj"][:, 1], step))
        return result
