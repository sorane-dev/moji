"""Infer families of joined and detached designs from a few impressions.

Fit a discrete forest to outline data. Inference accepts noisy evidence from
printed letters or explicit choices in an editor. An observation at 'き'
can influence 'さ' without ever opening an example of the target typeface's
'さ'. No locations, letter pairs or taxonomies of joins are hard-coded.
"""

from collections import Counter
from itertools import combinations

import numpy as np

from kana_data import PANEL
from kana_fit import KANA
from kana_rules import weights
from metrics import topology
from scipy.special import softmax


def panel(letters, images):
    return {c: topology(x >= 128) for c, x in zip(letters, images, strict=True) if c in KANA}


def encode(shape, mode):
    n, m = shape
    return int(n if mode == "islands" else m if mode == "counters" else 256 * n + m)


def variable(values, w, rare):
    hits = Counter(values)
    categories = sorted(k for k, v in hits.items() if v >= rare)
    if len(categories) < len(hits):
        categories.append(-1)
    allowed = set(categories)
    g = [categories.index(k if k in allowed else -1) for k in values]
    indicators = np.eye(len(categories))[g]
    return indicators, dict(
        levels=categories, mass=(w @ indicators).tolist(), smaller=sorted(set(hits) - allowed)
    )


def train(shapes, w, mode, shrink=0.12, rare=2):
    """Weighted Chow-Liu approximation, with shrinkage towards independence."""
    assert len(shapes) == len(w) and np.all(w > 0.0) and abs(np.sum(w) - 1.0) < 1.0e-9
    if mode not in ("joint", "islands", "counters") or not 0 < shrink <= 1:
        raise ValueError(mode)
    active = {}
    nodes = {}
    for c, row in zip(KANA, shapes.transpose(1, 0, 2), strict=True):
        q, node = variable([encode(v, mode) for v in row], w, rare)
        if q.shape[1] > 1:
            active[c] = q
            nodes[c] = node
    edges = []
    for a, b in combinations(nodes, 2):
        outer = np.outer(nodes[a]["mass"], nodes[b]["mass"])
        table = (1 - shrink) * ((active[a].T * w) @ active[b]) + shrink * outer
        factor = table / outer
        information = float(np.sum(table * np.log(factor)))
        if information > 1.0e-9:
            edges.append(dict(a=a, b=b, mi=information, factor=factor.tolist()))
    group = {c: c for c in nodes}
    accepted = []
    for edge in sorted(edges, key=lambda e: -e["mi"]):
        x, y = (group[edge[c]] for c in ("a", "b"))
        if x == y:
            continue
        accepted.append(edge)
        for c in nodes:
            if group[c] == y:
                group[c] = x
    return dict(mode=mode, nodes=nodes, edges=accepted, rare=rare, shrink=shrink)


def level(node, v):
    # An unseen class is not the same thing as a rare but known design.
    key = -1 if v in node["smaller"] else v
    return node["levels"].index(key) if key in node["levels"] else None


class Tree:
    def __init__(self, data):
        self.mode = data["mode"]
        self.nodes = data["nodes"]
        self.adj = {c: {} for c in self.nodes}
        for edge in data["edges"]:
            u, v = edge["a"], edge["b"]
            self.adj[u][v] = np.array(edge["factor"])
            self.adj[v][u] = self.adj[u][v].T

    def predict(self, observation, hard=(), noise=0.08):
        local = {}
        for c, node in self.nodes.items():
            p = np.array(node["mass"])
            k = level(node, encode(observation[c], self.mode)) if c in observation else None
            if k is not None:
                rate = 0.0 if c in hard else noise
                p *= rate
                p[k] += 1 - rate
            local[c] = p
        message = {}

        def visit(c, skip=None):
            if (c, skip) not in message:
                p = local[c].copy()
                for d, a in self.adj[c].items():
                    if d != skip:
                        p *= a @ visit(d, c)
                message[c, skip] = p / p.sum()
            return message[c, skip]

        return {c: visit(c) / self.nodes[c]["mass"] for c in self.nodes}

    def lift(self, c, item, evidence):
        if c in self.nodes:
            k = level(self.nodes[c], encode(item, self.mode))
            if k is not None:
                return float(evidence[c][k])
        return 1.0


MODES = ("joint", "islands", "counters")


class Links:
    def __init__(self, tables):
        self.trees = {name: Tree(tables[name]) for name in MODES}
        self.data = tables

    @classmethod
    def learn(cls, root, bank=None, **settings):
        bank = np.arange(len(PANEL["train"])) if bank is None else np.array(bank)
        w = weights([PANEL["train"][k] for k in bank])
        with np.load(root / "kana-atlas/rings.npz") as z:
            outlines = z["shape"][bank]
        return cls({name: train(outlines, w, name, **settings) for name in MODES})

    def evidence(self, obs, manual=None):
        manual = manual or {}
        return {name: t.predict({**obs, **manual}, manual) for name, t in self.trees.items()}

    def suggest(self, c, shapes, evidence):
        return np.array(
            [
                [t.lift(c, shape, evidence[name]) for name, t in self.trees.items()]
                for shape in shapes
            ]
        )


FEATURES = ("prior", "old", "morph", *MODES)


def factors(rows, style, lifts):
    mass = np.array([[w[r["sources"]].sum() for w in style] for r in rows])
    base, old, morph = (mass / mass.sum(0)).T
    return np.log(np.column_stack([base, old / base, morph / base, lifts]).clip(1.0e-9))


def scores(series, mixture, links, observation, manual, coeff):
    """Return one (normalized) distribution per letter, before hard choice."""
    evidence = links.evidence(observation, manual)
    prior = weights(PANEL["train"])
    style = [prior, mixture["old"], mixture["morph"]]
    result = {}
    for c, rows in series.items():
        shapes = [r["signature"] for r in rows]
        features = factors(rows, style, links.suggest(c, shapes, evidence))
        result[c] = softmax(features @ coeff)
    return result
