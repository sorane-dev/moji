"""Fix the plan and differential solver; change the evidence for form selection."""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np

from kana_compare import audit, generate, score
from kana_planfit import Planner, OPTIONS
from kana_lens import stamps
from panel_context import PLATES
from touch_metric import Choice, SETTINGS
from sources import ROOT

METHODS = ["old", *SETTINGS]


class Trial(Planner):
    label = "touch"

    def __init__(self, root):
        super().__init__(root)
        self.choice = Choice(root, self.atlas.design)

    def stamp(self, keys):
        return dict(
            differential=stamps(), settings=dict(cord=OPTIONS["cord"]), metric=self.choice.sha
        )

    def plan(self, letters, images):
        goal, balances, baseline = super().plan(letters, images)
        profiles = self.choice.analyze(letters, images)
        assert np.max(abs(profiles["old"] - baseline)) < 1e-6
        profiles["old"] = baseline
        return goal, balances, profiles

    def fit(self, c, goal, contrast, w, mode, choice=None, steps=4):
        shape, note = super().fit(c, goal, contrast, w[mode], "cord", choice, steps)
        note.update(mix=w[mode].tolist())
        return shape, note


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=["four"])
    p.add_argument("--methods", choices=METHODS, nargs="+", default=METHODS)
    p.add_argument("--generate", action="store_true")
    p.add_argument("--score", action="store_true")
    p.add_argument("--audit", action="store_true")
    a = p.parse_args()
    if not (a.generate or a.score or a.audit):
        p.error("need --generate, --score or --audit")
    study = Trial(a.root)
    for split in a.split:
        for ref in a.refs:
            folder = a.root / ("panel-" + split) / (ref + "-touch")
            if a.generate:
                generate(a.root, split, ref, folder, a.methods, 4, study)
            if a.score:
                score(a.root, split, ref, folder)
            if a.audit:
                audit(a.root, split, ref, folder)
