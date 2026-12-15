"""Separate the choice of discrete forms from their continuous design."""

from argparse import ArgumentParser
from pathlib import Path

from kana_compare import audit, generate, score
from kana_elect import FILE
from kana_fit import FOLDER
from kana_links import Links, panel, scores
from kana_planfit import Planner, OPTIONS
from kana_lens import stamps
from panel_context import PLATES, read_json
from sources import ROOT, hash_of
from touch_book import Trial

# Keep the morph mixture and all constraints for the actual drawing.
# Change only which forms are drawn.
METHODS = ("morph", "prior", "separate", "openings", "add")


class Edition(Trial):
    label = "joined"

    def __init__(self, root):
        super().__init__(root)
        path = root / FOLDER / FILE
        self.token = hash_of(path)
        meta = read_json(path)
        assert self.choice.sha == meta["metric"] and self.library.stamp == meta["curves"]
        self.graph = Links(meta["trees"])
        self.coef = meta["models"]

    def stamp(self, keys):
        return dict(
            differential=stamps(),
            settings=dict(cord=OPTIONS["cord"]),
            metric=self.choice.sha,
            alternates=self.token,
        )

    def plan(self, letters, images):
        g, b, w = super().plan(letters, images)
        w["observed"] = panel(letters, images)
        w["cached"] = {}
        return g, b, w

    def rank(self, w, mode):
        cache = w["cached"]
        if mode not in cache:
            cache[mode] = scores(
                self.library.forms, w, self.graph, w["observed"], {}, self.coef[mode]
            )
        return cache[mode]

    def fit(self, c, goal, contrast, w, mode, choice=None, steps=4):
        prob = self.rank(w, mode)[c]
        k = int(prob.argmax()) if choice is None else choice
        shape, note = Planner.fit(self, c, goal, contrast, w["morph"], "cord", k, steps)
        note.update(mix=w["morph"].tolist(), candidates=prob.tolist())
        return shape, note


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=["four"])
    p.add_argument("--methods", choices=METHODS, nargs="+", default=METHODS)
    a = p.parse_args()
    study = Edition(a.root)
    for split in a.split:
        for ref in a.refs:
            folder = a.root / ("panel-" + split) / (ref + "-joined")
            generate(a.root, split, ref, folder, a.methods, 4, study)
            score(a.root, split, ref, folder)
            audit(a.root, split, ref, folder)
