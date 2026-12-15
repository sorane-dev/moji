"""New cubic terminals conditioned on a panel of different kana."""

from argparse import ArgumentParser
from pathlib import Path

from cap_infer import Artist, examples
from cap_data import FOLDER
from cap_revise import Splice
from joined_book import Edition
from kana_compare import generate, score, audit
from panel_context import PLATES
from sources import ROOT, hash_of


RECIPES = {
    "separate": ("separate", None, 0.0, "soft"),
    "equal": ("separate", "equal", 1.0, "soft"),
    "near": ("separate", "nearest", 1.0, "soft"),
    "plain": ("separate", "plain", 1.0, "soft"),
    "one": ("separate", "single", 1.0, "hard"),
    "sharp": ("separate", "sharp", 1.0, "soft"),
    "form": ("separate", "synth", 1.0, "soft"),
    "mix": ("separate", "synth", 0.55, "soft"),
    "openings": ("openings", None, 0.0, "soft"),
    "graft": ("openings", "synth", 1.0, "soft"),
}


class Painting(Edition):
    label = "caps"

    def __init__(self, root):
        super().__init__(root)
        self.artists = {k: Artist(root, k) for _, k, _, _ in RECIPES.values() if k}
        self.test = hash_of(root / FOLDER / "evaluation.json")

    def stamp(self, keys):
        return {
            **super().stamp(keys),
            "net": {k: v.sha for k, v in self.artists.items()},
            "bank": self.test,
            "designs": {k: RECIPES[k] for k in keys},
        }

    def plan(self, letters, images):
        g, r, w = super().plan(letters, images)
        w["patches"] = examples(letters, images)
        w["stored"] = {}
        return g, r, w

    def fit(self, c, goal, contrast, w, mode, choice=None, steps=4):
        base, artist, degree, policy = RECIPES[mode]
        key = c, base, choice, steps, goal.tobytes(), float(contrast)
        if key not in w["stored"]:
            shape, note = super().fit(c, goal, contrast, w, base, choice, steps)
            patch = Splice(c, shape) if w["patches"][0] and note["clean"] else None
            w["stored"][key] = shape, note, patch
        shape, note, patch = w["stored"][key]
        if not artist or patch is None or not len(patch.slices):
            return shape, note
        v, trace = patch.predict(self.artists[artist], w["patches"], policy)
        out, active, _ = patch.apply(v, trace, degree, *note["topology"], self.press)
        if not active:
            return shape, note
        note = note.copy()
        note["pre_splice"] = note.pop("print")
        return out, dict(
            note,
            accepted=active,
            observed=len(trace),
            valid=True,
            clean=True,
            result=self.press.measure(out).tolist(),
            contacts=[[s["location"], s["strength"], s["sources"][0][0]] for s in trace],
        )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--split", choices=["val", "test", "final"], nargs="+", default=["val"])
    p.add_argument("--refs", choices=list(PLATES), nargs="+", default=["four"])
    p.add_argument("--methods", choices=list(RECIPES), nargs="+", default=list(RECIPES))
    a = p.parse_args()
    study = Painting(a.root)
    for split in a.split:
        for ref in a.refs:
            folder = a.root / ("panel-" + split) / (ref + "-caps")
            generate(a.root, split, ref, folder, a.methods, 4, study)
            score(a.root, split, ref, folder)
            audit(a.root, split, ref, folder)
