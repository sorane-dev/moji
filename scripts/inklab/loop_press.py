"""Compose native cubic outlines from a formula and a predicted ink field.

The density may guide *which* family of paths to use, and the motion
of those paths. There is no contour trace in this engine. Unknown roles
raise an explicit exception and the calling application may choose a
different engine. No font object or target letter is passed here.
"""

from itertools import product

import cv2
import numpy as np
from scipy.linalg import solve

from elastic_axes import contact, coupled, imprint
from elastic_curves import Form, render
from ids_tree import parse, write
from loop_model import limit
from polish import probe


class Unsupported(ValueError):
    pass


def measure(rings):
    return np.int32(sum(len(p) for _, p in rings))


def assignment(book, q):
    tree = parse(q)
    if not isinstance(tree, tuple):
        raise Unsupported("単体の字に輪郭の配役はありません")
    keys = [(tree[0], j, write(t)) for j, t in enumerate(tree[1])]
    ids = [book.index.get(key, 0) for key in keys]
    if not all(book.keys.get(i) for i in ids):
        raise Unsupported(
            "輪郭の用例なし　"
            + "・".join(key[2] for key, i in zip(keys, ids, strict=True) if not book.keys.get(i))
        )
    return keys, ids


def support(pattern):
    p = pattern.facts
    return (
        0.86 * np.log(max(0.0001, p["probability"]))
        + 3.5 * p["quality"]
        + 1.65 * p["complete"]
        + 1.2 * p["confidence"]
        - 2.4 * p["uncertainty"]
    )


def down(guide):
    v = np.asarray(guide, dtype="float32")
    if v.shape != (128, 128) or v.min() < 0 or v.max() > 255 or not np.isfinite(v).all():
        raise ValueError("128角の予測画像が必要です")
    return v.reshape(64, 2, 64, 2).mean((1, 3)) / 255.0


class Role:
    def __init__(self, pattern, others, small):
        self.pattern = pattern
        self.group = pattern.group
        self.context, self.field = pattern.predict(others, small)
        self.guess = limit(0.25 * self.context + 0.95 * self.field)
        self.strength = support(pattern)
        self.proof = self.mask(self.guess)
        self.optical = cv2.GaussianBlur(self.proof, (5, 5), 0.94)

    def points(self, method):
        if method == "center":
            return np.zeros_like(self.guess)
        if method == "companion":
            return self.context
        if method == "guide":
            return self.field
        return self.guess

    def design(self, z):
        return self.pattern.paths(self.pattern.coordinates(z))

    def mask(self, z):
        t = self.pattern
        return (
            render(
                t.coordinates(z), np.where(t.anchor, 1, 2).astype(np.uint8), t.ends - 1, 64
            ).astype(np.float32)
            / 255.0
        )

    def describe(self):
        t = self.pattern
        return dict(
            group=t.group,
            token=t.token,
            examples=t.examples,
            count=t.count,
            rank=t.rank,
            context=self.context.tolist(),
            field=self.field.tolist(),
            guess=self.guess.tolist(),
            **t.facts,
        )


def competition(line, small, blur):
    a = line[0].proof
    b = line[0].optical
    overlap = 0.0
    for s in line[1:]:
        overlap += np.minimum(s.proof, a).sum()
        a = a + s.proof
        b = b + s.optical
    fine = np.square(small - a.clip(max=1.0)).sum()
    broad = np.square(blur - b.clip(max=1.0)).sum()
    prior = sum(s.strength for s in line)
    return float((fine + 0.88 * broad + 0.74 * overlap) - 9.2 * prior)


def select(book, q, guide, beam=6):
    small = down(guide)
    blur = cv2.GaussianBlur(small, (5, 5), 0.94)
    keys, tokens = assignment(book, q)
    rows = []
    for j, tok in enumerate(tokens):
        others = book.partner(tokens, j)
        # Always include the most frequent program (the frequency baseline).
        wide = book.keys[tok]
        group = [wide[0]] + sorted(wide[1:], key=lambda g: -support(book.get(g)))[: beam - 1]
        rows.append([Role(book.get(g), others, small) for g in group])
    ordering = sorted(
        [
            (competition(line, small, blur), idx)
            for idx, line in (
                (ix, [row[k] for row, k in zip(rows, ix, strict=True)])
                for ix in product(*[range(len(r)) for r in rows])
            )
        ]
    )
    return keys, rows, ordering


def tune(part, surface, start=None, precision=23.0, rounds=4):
    """One Bayesian registration in coordinates of training variation."""
    z0 = part.guess if start is None else start
    if not len(z0):
        return z0
    t = part.pattern
    shape = Form(part.design(np.zeros_like(z0)))
    # Repeated end points at a cubic closure must not change ordering.
    assert np.allclose(shape.x, t.center, atol=0.0001)
    c = shape.M @ shape.x
    _, _, normal, arc = shape.geometry(shape.x)
    vx, vy = (shape.M @ t.axes[:, :, j].T for j in (0, 1))
    z = z0.astype("float64")
    penalize = np.eye(len(z)) * precision
    for _ in range(rounds):
        pos = c + np.column_stack([vx @ z, vy @ z])
        s = probe(surface, pos)
        g = s[:, 1:]
        align = -(normal * g).sum(1)
        w = arc * np.clip((align - 0.06) * 1.75, 0.0, 1.0) / (1.0 + 0.23 * s[:, 0] ** 2)
        jac = vx * g[:, 0, None] + vy * g[:, 1, None]
        a = w[:, None] * jac
        lhs = penalize + a.T @ jac
        rhs = penalize @ z0 + a.T @ (jac @ z - s[:, 0])
        new = solve(lhs, rhs, assume_a="pos", check_finite=False)
        z = 0.18 * z + 0.82 * limit(new)
    return z


class Draft:
    def __init__(self, book, q, guide, beam=6):
        self.keys, self.rows, self.ordering = select(book, q, guide, beam)
        self.choice = self.ordering[0][1]
        self.surface = contact(guide)
        self.guide = guide
        self.q = q
        self.winners = [r[j] for r, j in zip(self.rows, self.choice, strict=True)]
        self.fitted = None

    def design(self, method="registered"):
        if method in ("center", "companion", "guide", "blend"):
            return [r[0].design(r[0].points(method)) for r in self.rows]
        if method == "chosen":
            return [s.design(s.guess) for s in self.winners]
        if self.fitted is None:
            self.fitted = [tune(s, self.surface) for s in self.winners]
        forms = [s.design(z) for s, z in zip(self.winners, self.fitted, strict=True)]
        if method == "registered":
            return forms
        if method == "elastic":
            return [coupled(f, self.surface)[0] for f in forms]
        raise ValueError("未知の輪郭方針　" + str(method))

    def paths(self, method="registered"):
        return [path for fragment in self.design(method) for path in fragment]

    def describe(self):
        s = self.ordering
        return dict(
            ids=self.q,
            keys=self.keys,
            choice=self.choice,
            score=s[0][0],
            margin=s[1][0] - s[0][0] if len(s) > 1 else None,
            winners=[p.describe() for p in self.winners],
            dominant=[r[0].group for r in self.rows],
            fitted=[z.tolist() for z in self.fitted] if self.fitted is not None else None,
        )

    def press(self, method):
        return imprint(self.paths(method))


METHODS = ["center", "companion", "guide", "blend", "chosen", "registered", "elastic"]
