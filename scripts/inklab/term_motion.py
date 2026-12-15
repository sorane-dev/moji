"""Lift differences of style mixtures back to cubic-control coordinates."""

import numpy as np

from kana_data import index, PANEL
from kana_joinery import align
from panel_context import read_json
from sources import hash_of
from term_data import DOMAIN


class Motion:
    def __init__(self, root, lib, rule):
        self.rule = rule
        folder = root / DOMAIN
        cfg = read_json(folder / "motion.json")
        self.stamp = hash_of(folder / "motion.json")
        labels = read_json(folder / "examples.json")
        assert cfg["features"] == hash_of(folder / "examples.json")
        assert labels["source"] == cfg["sources"] == lib.stamp
        assert labels["faces"] == PANEL["train"] and cfg["motion"] == hash_of(folder / "motion.npz")
        self.offset = labels["classes"]
        with np.load(folder / "motion.npz") as z:
            self.weights = z["weights"]
            self.basis = z["axes"] * z["unit"]
            self.handles = z["handles"]

    def delta(self, c, item, w, goal, position, detail):
        """A style command with a zero response if every cut is supported."""
        src = item["sources"]
        available = np.zeros_like(w)
        available[src] = w[src] / w[src].sum()
        gap = (w - available) @ self.weights
        a, b = self.offset[item["tag"]]
        # Positions are relative to the frame used to train the channel.
        # Relative handles are stored by join rather than by segment.
        out = np.einsum("i,nisk->nsk", gap, self.basis[a:b])
        movement = position * out[:, 0] + (detail - position) * out[:, 1]
        handle = detail * out[:, 2:] / self.handles[a:b, :, None]
        after = movement + handle[:, 0]
        before = movement + handle[:, 1]
        left = np.concatenate(
            [np.roll(v, -1, 0) for v in np.split(before, np.cumsum(item["lengths"])[:-1])]
        )
        size = np.exp(goal[3:5] - self.rule.mean[index(c)[0], 3:5])
        return np.stack([movement, after, left], 1) * size

    def transfer(self, c, item, w, goal, position, detail):
        delta = self.delta(c, item, w, goal, position, detail)
        amplitude = float(abs(delta).max())

        def apply(form, draft, fraction):
            assert item["tag"] == form["tag"]
            if fraction == 0 or amplitude < 1.0e-6:
                return draft
            return align(draft + fraction * delta, item)

        return apply, amplitude
