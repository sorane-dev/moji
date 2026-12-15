"""Fit all reference-predicted attributes subject to a common spline grammar."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from elastic_ink import scales
from kana_atlas import compatible
from kana_compare import generate, score, audit
from kana_data import index
from kana_fit import Composer, FOLDER, cubic
from kana_lens import Lens, stamps
from kana_master import paths
from panel_context import PLATES
from sources import ROOT

# Values are chosen on development fonts only. First use a common target
# from the reference panel. Then decide what constitutes a plausible edit.
#                         start  local  normal learned tolerance ink_ratio
OPTIONS = {
    "posefit": (0, 0.0, 1.0, 0.0, 1.0, 1.0),
    "smooth": (0, 1.4, 1.0, 0.0, 1.0, 1.0),
    "series": (0, 1.4, 1.0, 0.42, 1.0, 1.0),
    "tapered": (4, 1.4, 0.64, 0.0, 1.0, 1.0),
    "tuned": (4, 1.4, 0.64, 0.0, 1.0, 0.35),
    "related": (4, 1.4, 0.64, 0.42, 1.0, 0.35),
    "strict": (4, 1.4, 0.64, 0.42, 0.48, 0.35),
}

OPTIONS.update(
    {
        "sheet": (4, 1.4, 0.64, 0.42, 1.0, 0.35, 0.3),
        "cord": (4, 1.4, 0.64, 0.42, 1.0, 0.35, 1.0),
        "line": (4, 1.4, 0.64, 0.42, 1.0, 0.35, 3.0),
        "mixed": (4, 1.4, 0.64, 0.42, 0.57, 0.35, 3.0),
        "steady": (4, 1.4, 0.64, 0.0, 0.68, 0.35, 3.0),
    }
)


class Planner(Composer):
    label = "optics"

    def __init__(self, root):
        super().__init__(root)
        self.lens = Lens(root / FOLDER)

    def stamp(self, keys):
        return dict(differential=stamps(), settings={k: OPTIONS[k] for k in keys})

    def fit(self, c, goal, contrast, w, mode, choice=None, steps=4, change=None):
        start, local, ink, strength, prior, mass, *guard = OPTIONS[mode]
        outline, note = super().fit(c, goal, contrast, w, start, choice, 6, change)
        form = self.library.forms[c][note["mode"] - 1]
        x, rings = cubic(outline)
        assert rings == form["lengths"]
        tag = form["tag"]
        variations = self.library.controls[tag][1:]
        coeff = self.library.codes[tag]
        rms = np.sqrt(np.mean(coeff**2, axis=0))
        axes = ()
        if strength:
            axes = variations * (strength * rms)[:, None, None, None] * np.exp(goal[3:5]) * 128
        tol = scales(self.rule, index(c))[0] * prior
        tol[0] *= mass
        tol[9] *= 1.8
        inked, metrics, features = self.lens.solve(
            x, rings, form["signature"][0], goal, tol, local, ink, axes, steps, *guard
        )
        proposal = paths(inked, rings)
        result = self.press.apply(inked, rings)
        note.update(
            objective=float(metrics[0]),
            fitted=int(metrics[1]),
            clean=bool(metrics[2]),
            movement=metrics[3],
            valid=compatible(proposal, form["signature"]),
            result=result.tolist(),
            print=features.tolist(),
            target=goal.tolist(),
        )
        return proposal, note


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "extra", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=["four"])
    p.add_argument("--methods", choices=list(OPTIONS), nargs="+", default=list(OPTIONS))
    p.add_argument("--steps", type=int, default=4)
    p.add_argument("--dest", default="optics")
    p.add_argument("--generate", action="store_true")
    p.add_argument("--score", action="store_true")
    p.add_argument("--audit", action="store_true")
    a = p.parse_args()
    if not (a.generate or a.score or a.audit):
        p.error("need --generate, --score or --audit")
    s = Planner(a.root)
    for split in a.split:
        for ref in a.refs:
            folder = a.root / ("panel-" + split) / (ref + "-" + a.dest)
            if a.generate:
                generate(a.root, split, ref, folder, a.methods, a.steps, s)
            if a.score:
                score(a.root, split, ref, folder)
            if a.audit:
                audit(a.root, split, ref, folder)
