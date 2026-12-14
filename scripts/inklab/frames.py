"""Compose an enclosing CFF part around a separate, editable interior."""

import json
from functools import lru_cache

import cv2
import numpy as np
from scipy.optimize import minimize

from cubic import Contours, map_box, samples, svg
from frame_data import mask
from frame_fit import describe, extent, load_frames, read_frame, assemble, predict
from pieces_data import STYLES
from sources import ROOT, FACES, fonts
from swelling import place

MODES = ("slot", "learned", "ink", "clear", "pressure", "adaptive", "spaced")


def distances(shell):
    a = (mask(samples(shell), 256) > 127).astype("uint8")
    return (
        cv2.distanceTransform(1 - a, cv2.DIST_L2, 5) - cv2.distanceTransform(a, cv2.DIST_L2, 5)
    ) * 0.5


def avoid(dist, inside, gap=1.5):
    """Find the smallest translation and shrinkage that leave requested white.

    A box penalty permits the learned placement to prevail in tight fits.
    The inner part moves coherently, preserving straight lines and counters.
    """
    points = np.vstack(samples(inside)).astype(float)
    pivot = (points.min(0) + points.max(0)) * 0.5
    offsets = points - pivot
    plane = dist.ravel()

    def score(z, gradient=True):
        dx, dy, sx, sy = z
        xx = points + z[None, :2] + offsets * z[None, 2:] / 50.0
        p = (xx * 2 - 0.5).clip(0.0, 254.999)
        ids = p.astype("int32")
        u, v = (p - ids).T
        j = ids[:, 1] * 256 + ids[:, 0]
        a = plane[j]
        b = plane[j + 1]
        c = plane[j + 256]
        d = plane[j + 257]
        val = (a + (b - a) * u) * (1 - v) + (c + (d - c) * u) * v
        e = np.minimum(0.0, val - gap)
        if not gradient:
            return float(np.min(val))
        k = 0.55
        norm = np.array([1.0, 1.0, 1.45, 1.45])
        dc = np.column_stack(((b - a) * (1 - v) + (d - c) * v, (c - a) * (1 - u) + (d - b) * u)) * 2
        grad = np.column_stack((dc, dc * offsets / 50.0))
        return float((norm * z) @ z + k * e @ e), 2 * (norm * z + k * e @ grad)

    z = np.zeros(4)
    before = score(z, False)
    if before < gap:
        fit = minimize(
            score,
            z,
            jac=True,
            method="L-BFGS-B",
            bounds=[(-3.0, 3.0), (-3.0, 3.0), (-3.8, 0.0), (-3.8, 0.0)],
            options={"maxiter": 22, "ftol": 1.0e-7, "gtol": 2.0e-4},
        )
        if np.isfinite(fit.x).all() and fit.fun <= score(z)[0]:
            z = fit.x
    moved = [(op, (p + z[:2] + (p - pivot) * z[2:] / 50.0).astype("float32")) for op, p in inside]
    return moved, dict(offset=z.round(5).tolist(), before=before, after=score(z, False))


class Frames:
    def __init__(self, root=ROOT, style="mincho", font=None):
        self.root = root
        self.style = STYLES.index(style)
        self.archive = load_frames(root, style)
        folder = root / "frames"
        self.prior = json.loads((folder / "placement.json").read_text())["prior"][style]
        self.file = fonts(root)[FACES["content"][self.style]]
        self.font = font if font is not None else Contours(self.file)
        with np.load(folder / "regression.npz") as z:
            self.fit = dict(z)
        self.cache = {}

    def close(self):
        self.font.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def get(self, label, dots=0, exclude=None):
        if label not in self.archive:
            raise ValueError(f"この囲みの用例が足りません　{label}")
        if dots not in (0, 1, 2):
            raise ValueError("しんにゅうの点は 1、2、指定なし 0 のいずれかです")
        if label != "⿺辶":
            dots = 0
        record = self.archive[label]
        donor = record[str(dots) if dots else "frame"]
        # No borrowing complete components from an exact training formula
        # requested interactively. Benchmark expressions are never in train.
        if donor["inside"] == exclude:
            other = [
                r
                for r in record["cases"]
                if r["inside"] != exclude and (not dots or r["dots"] == dots)
            ]
            if not other:
                raise ValueError("他の手本が必要です")
            donor = max(other, key=lambda z: z["similarity"] + 0.16 * z["inner_score"])
        key = (label, donor["letter"])
        if key not in self.cache:
            shell = read_frame(self.font, donor)
            self.cache[key] = shell, distances(shell)
        return donor, *self.cache[key]

    def design(self, label, letter, dots=0, balance=0.0, source=None):
        if not -1 <= balance <= 1:
            raise ValueError("配分は -1〜1 で指定してください")
        donor, shell, dist = self.get(label, dots, letter)
        if source is None:
            if ord(letter) not in self.font.cmap:
                raise ValueError("内側の部品に対応していません　" + letter)
            source = self.font.read(letter)
        b0, g0, img = describe(source)
        slot = np.asarray(self.prior[label])
        prior, mass, x = assemble(slot, b0, g0, img, self.style, label)
        goal, desired = predict(self.fit, (prior, mass), x)
        center = (goal[:2] + goal[2:]) * 0.5
        goal += (goal - np.tile(center, 2)) * balance * 0.115
        desired *= np.exp(balance * 0.13)
        predicted = map_box(source, goal, b0)
        scale = extent(goal) / extent(b0)
        regular = place(predicted, desired, scale, self.style, strength=0.92)
        shifted, meta = avoid(dist, regular)
        from frame_pressure import adapt, load_pressure

        variable = adapt(load_pressure(self.root), predicted, shell, scale, self.style)
        paid = place(variable, desired, scale, self.style, strength=0.85)
        spaced, other = avoid(dist, paid, gap=1.03)
        shapes = dict(
            slot=map_box(source, prior, b0),
            learned=predicted,
            ink=regular,
            clear=shifted,
            pressure=variable,
            adaptive=paid,
            spaced=spaced,
        )
        report = dict(
            outer=donor["letter"],
            component=label[1],
            inside=letter,
            dots=donor["dots"] if label == "⿺辶" else 0,
            assignment=donor["similarity"],
            base=prior.round(3).tolist(),
            bounds=goal.round(3).tolist(),
            budget=round(float(desired), 2),
            balance=balance,
            white=meta,
            spaced=other,
        )
        return shell, shapes, report

    def build(self, label, letter, mode="clear", dots=0, balance=0.0, source=None):
        shell, forms, info = self.design(label, letter, dots, balance, source)
        inside = forms[mode]
        parts = [shell, inside]
        paths = [svg(p) for p in parts]
        result = dict(
            paths=parts,
            layout=mask(samples(shell + forms["slot"])),
            borrow=mask(samples(shell + forms["learned"])),
            alpha=mask(samples(shell + inside)),
            meta=dict(
                variant=mode,
                style=STYLES[self.style],
                ids=label + letter,
                paths=paths,
                sources=[
                    dict(component=label[1], from_char=info["outer"]),
                    dict(component=letter, from_char=None),
                ],
                placement=info,
            ),
        )
        return result


@lru_cache(maxsize=3)
def availability(root):
    path = root / "frames/placement.json"
    if not path.exists():
        return []
    db = json.loads(path.read_text())["prior"]
    return sorted(set.intersection(*map(set, db.values())))
