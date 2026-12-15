"""One fixed law for all the letters in a job. Resolve optical constraints
on the proposed glyph alone. No complete source for a missing letter.
"""

from dataclasses import dataclass

import numpy as np

from cut_export import Design
from cut_geometry import prepare
from cut_motion import positive_links
from cut_space import protect
from family_balance import Constraint
from family_optics import Style
from family_port import Laws

METHODS = (
    "linear",
    "free",
    "four",
    "mass",
    "moment",
    "stroke",
    "full",
    "light",
    "firm",
    "tangent",
    "guard",
    "broad",
)
SUBSET = "一三日機"


@dataclass
class Painter:
    net: Laws
    cuts: dict
    tone: Style | None

    def draw(self, paths, methods, item=None, basis=None):
        if not set(methods) <= set(METHODS):
            raise ValueError("unknown drawing methods")
        if item is None:
            item = prepare(paths)
        if basis is None:
            basis = self.net.modes(item)
        steps = {}
        x = item["x"].astype(float)
        for key in ("linear", "free", "four"):
            if key in methods:
                modes = basis[:, :6] if key == "linear" else basis
                raw = self.cuts[key].motion(modes)
                steps[key] = positive_links(x, item["adj"][:, 1], raw)
        if set(methods) - set(steps):
            if self.tone is None:
                raise ValueError("missing optical prior")
            aim = self.tone.predict(item["img"][None])[0]
            model = Constraint(item, basis)
            for m in ("mass", "moment", "stroke", "full", "light", "firm"):
                if m not in methods and not (
                    m == "full" and set(methods) & {"tangent", "guard", "broad"}
                ):
                    continue
                strength = {"light": 1.15, "firm": 0.075}.get(m, 0.32)
                mode = m if m in ("mass", "moment", "stroke") else "full"
                fitted = model.apply(self.cuts["free"], aim, mode, strength)
                if m in methods:
                    steps[m] = fitted
                if m == "full":
                    for tag, name in (
                        ("tangent", "tangent"),
                        ("guard", "spaced"),
                        ("broad", "broad"),
                    ):
                        if tag in methods:
                            steps[tag] = protect(item, fitted, name)
        return Design(paths, steps, item)


class References:
    def __init__(self, base, key, letters, paths, source):
        self.base = base
        self.net = Laws(base)
        self.letters = letters
        self.key = key
        self.source = np.asarray(source)
        self.full = self.net.reference(paths, source)
        self.linear = self.net.reference(paths, source, True)

    def read(self, target, optical=None):
        cuts = dict(linear=self.linear.solve(target), free=self.full.solve(target))
        if set(SUBSET) <= set(self.letters):
            cuts["four"] = self.full.solve(target, visible=[c in SUBSET for c in self.letters])
        prior = (optical or self.base) / "optics.npz"
        tone = Style(prior, self.key, self.source, target) if prior.is_file() else None
        return Painter(self.net, cuts, tone)
