"""Transfer local style contrasts while keeping the chosen connections."""

from argparse import ArgumentParser
from pathlib import Path


from joined_book import Edition
from kana_compare import generate, score, audit
from kana_planfit import Planner
from panel_context import PLATES
from sources import ROOT
from term_motion import Motion

RECIPES = {
    "separate": ("separate", 0.0, 0.0),
    "tip": ("separate", 0.0, 1.0),
    "brush": ("separate", 0.3, 1.0),
    "solo": ("separate", 1.0, 1.0),
    "accent": ("separate", 0.4, 1.55),
    "openings": ("openings", 0.0, 0.0),
    "dash": ("openings", 0.3, 1.0),
    "open": ("openings", 1.0, 1.0),
}


class Writer(Edition):
    label = "terminal"

    def __init__(self, root):
        super().__init__(root)
        self.motion = Motion(root, self.library, self.rule)

    def stamp(self, keys):
        return {
            **super().stamp(keys),
            "motion": self.motion.stamp,
            "settings_term": {k: RECIPES[k] for k in keys},
        }

    def design(self, c, goal, contrast, w, plan, position, detail, choice=None, steps=4):
        prob = self.rank(w, plan)[c]
        k = int(prob.argmax()) if choice is None else choice
        item = self.library.forms[c][k]
        mixture = w["morph"]
        hook, size = self.motion.transfer(c, item, mixture, goal, position, detail)
        shape, note = Planner.fit(self, c, goal, contrast, mixture, "cord", k, steps, hook)
        note.update(
            candidates=prob.tolist(), amount=size, mass=float(mixture[item["sources"]].sum())
        )
        return shape, note

    def fit(self, c, goal, contrast, w, mode, choice=None, steps=4):
        return self.design(c, goal, contrast, w, *RECIPES[mode], choice, steps)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=["four"])
    p.add_argument("--methods", choices=list(RECIPES), nargs="+", default=list(RECIPES))
    a = p.parse_args()
    study = Writer(a.root)
    for split in a.split:
        for ref in a.refs:
            folder = a.root / ("panel-" + split) / (ref + "-terminal")
            generate(a.root, split, ref, folder, a.methods, 4, study)
            score(a.root, split, ref, folder)
            audit(a.root, split, ref, folder)
