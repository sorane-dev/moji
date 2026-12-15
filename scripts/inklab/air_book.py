"""Can a change to the white, at fixed ink, improve an actual print?"""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np

from counter_rules import Counters
from joined_book import Edition
from kana_atlas import compatible
from kana_compare import audit, generate, score
from kana_fit import FOLDER, cubic
from kana_master import paths
from kana_space import Space, version
from panel_context import PLATES
from sources import ROOT

# Discrete design rule, normalized counter target, gain, log limit.
RECIPES = {
    "separate": ("separate", None, 0.0, 0.0),
    "inertia": ("separate", "predict", 1.0, 0.48),
    "rooms": ("separate", "joint", 1.0, 0.48),
    "partial": ("separate", "joint", 0.55, 0.48),
    "openings": ("openings", None, 0.0, 0.0),
    "soft": ("openings", "joint", 1.0, 0.48),
    "morph": ("morph", None, 0.0, 0.0),
    "lakes": ("morph", "joint", 1.0, 0.48),
}


class Layout(Edition):
    label = "air"

    def __init__(self, root):
        super().__init__(root)
        self.counter = Counters(root)
        self.space = Space(root / FOLDER)

    def stamp(self, keys):
        return {
            **super().stamp(keys),
            "counter": self.counter.token,
            "widen": version(),
            "recipes": {k: RECIPES[k] for k in keys},
        }

    def plan(self, letters, images):
        g, b, w = super().plan(letters, images)
        w["counter"] = self.counter.forecast(letters, images)
        w["ready"] = {}
        return g, b, w

    def refine(self, note, shape, estimate, gain, cap):
        b, n = note["topology"]
        if not n or not note["clean"]:
            return shape, note
        x, sizes = cubic(shape)
        a, _ = self.space.area(x, sizes, b)
        init = np.log(a / 128**2) - sum(note["print"][3:5])
        dest = init + gain * np.clip(estimate - init, -cap, cap)
        out, metrics, film = self.space.apply(x, sizes, b, dest)
        drawing = paths(out, sizes)
        ok = compatible(drawing, note["topology"])
        if note["valid"] and not ok:
            return shape, dict(note, backoff=True)
        record = dict(
            note,
            clean=bool(metrics[4]),
            valid=ok,
            result=self.press.apply(out, sizes).tolist(),
            print=film[:26].tolist(),
            room=dict(
                start=init, goal=estimate, request=dest, final=film[26], action=metrics.tolist()
            ),
        )
        return drawing, record

    def fit(self, c, goal, contrast, w, mode, choice=None, steps=4):
        plan, rule, gain, cap = RECIPES[mode]
        key = (c, plan, choice, steps, goal.tobytes(), float(contrast))
        if key not in w["ready"]:
            w["ready"][key] = super().fit(c, goal, contrast, w, plan, choice, steps)
        shape, note = w["ready"][key]
        if rule and c in self.counter.letters:
            return self.refine(note, shape, w["counter"][rule][c], gain, cap)
        return shape, note


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=["four"])
    p.add_argument("--methods", choices=list(RECIPES), nargs="+", default=list(RECIPES))
    a = p.parse_args()
    study = Layout(a.root)
    for split in a.split:
        for ref in a.refs:
            folder = a.root / ("panel-" + split) / (ref + "-air")
            generate(a.root, split, ref, folder, a.methods, 4, study)
            score(a.root, split, ref, folder)
            audit(a.root, split, ref, folder)
