"""Graph edges that can protect a channel or invite contact at one site."""

import numpy as np
from scipy.special import expit
from scipy.sparse import vstack

from cut_geometry import prepare
from elastic_curves import Contours
from print_data import Face, REF
from shore import Links


def shift(z, y):
    # MAP correction on a logit intercept from the 16 paired supports.
    # Neither train the classifier here nor reuse the query letters.
    ok = y >= 0
    z, y = z[ok], y[ok]
    b = 0.0
    for _ in range(5):
        p = expit(z + b)
        b += (np.sum(y - p) - 1.8 * b) / (1.8 + np.sum(p * (1.0 - p)))
    return float(b)


def adapt(nets, src, dst, style):
    from shore_model import contact

    face = Contours(src)
    goal = Face(dst)
    labels = []
    logits = {k: [] for k in nets}
    for ch in REF:
        q = Links.trace(prepare(face.get(ch)))
        if not len(q.pair):
            continue
        labels.append(q.truth(goal.draw(ch)))
        for key, net in nets.items():
            logits[key].append(contact(net, q, style)[0])
    face.close()
    if not labels:
        return {k: 0.0 for k in nets}
    return {k: shift(np.concatenate(rows), np.concatenate(labels)) for k, rows in logits.items()}


class Graph:
    def __init__(self, item, nets, style, intercept, *, contact=None):
        if contact is None:
            from shore_model import contact

        q = self.links = Links.trace(item)
        self.a = q.linearize()
        self.logits = {}
        for k, net in nets.items():
            y, b = contact(net, q, style)
            self.logits[k] = y
            self.logits[k + "ref"] = y + intercept[k]
            self.logits["brush"] = b
        self.logits["kept"] = np.full(len(q.pair), -9.0)

    def calls(self, version):
        v = self.logits
        if version == "both":
            return (v["fullref"] + v["plainref"]) * 0.5
        return v[version]

    def bounds(self, step, trial):
        q = self.links
        if not len(q.r):
            return np.empty(0), np.empty(0)
        z = self.calls(trial.contact) + trial.bias
        # A forest avoids requesting redundant contacts within one predicted
        # connected group. At most one close site per selected pair.
        label = np.arange(int(q.pair.max()) + 1)
        projected = q.r + self.a @ step
        target = np.minimum(trial.space, 0.82 * q.r + 0.45)
        weight = trial.penalty * np.clip(0.55 - 0.60 * z[q.part], 0.0, 1.0)
        score = projected + 0.09 * q.r
        for k in np.argsort(-z):
            if z[k] <= 0.35 or not trial.join:
                break
            a, b = label[q.pair[k]]
            if a == b:
                continue
            ids = np.flatnonzero(q.part == k)
            i = ids[score[ids].argmin()]
            if projected[i] > 3.25:
                continue
            label[label == b] = a
            if projected[i] > 0.05:
                target[i] = -0.12
                # The selected site gets an upper bound by negating
                # the entire row before the one-sided penalty.
                weight[i] = -trial.join * min(1.0, z[k] - 0.3)
        # If a spanning chain connects both endpoints, do not ask to
        # separate those same islands elsewhere via an indirect prediction.
        within = label[q.pair[:, 0]] == label[q.pair[:, 1]]
        weight[(weight > 0.0) & within[q.part]] = 0.0
        return target, weight

    def add(self, matrix, slack, cost, step, trial):
        q = self.links
        target, weight = self.bounds(step, trial)
        take = np.flatnonzero(weight != 0.0)
        if not len(take):
            return matrix, slack, cost
        sign = np.sign(weight[take])
        more = self.a[take].multiply(sign[:, None])
        return (
            vstack([matrix, more], format="csr"),
            np.r_[slack, (q.r[take] - target[take]) * sign],
            np.r_[cost, abs(weight[take])],
        )
