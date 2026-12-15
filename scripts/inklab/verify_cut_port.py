"""Measure drift from the training implementation on the held-out families."""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np
import torch

from cut_design import family
from cut_geometry import prepare
from elastic_curves import Contours
from sources import fonts
from cut_export import kana
from cut_infer import load_panel, options
from cut_model import read_model
from cut_profiles import KIT, load_kit, load_rules
from cut_space import pairs
from gap_model import restore, predict
from sources import ROOT, hash_of

TEST = {"ud-mincho": "BIZUDMincho", "ud-gothic": "BIZUDGothic", "klee": "KleeOne"}
VARIANTS = {
    "checked": "body",
    "safe": "safe",
    "adapt": "adapt",
    "fitted": "fitted",
    "airref": "airref",
    "meetref": "meetref",
}


def compare(root, limit=0):
    torch.set_num_threads(1)
    nn, doc = load_kit()
    ref = read_model(root / "cut-model")
    gap = restore(root / "gap-model")
    report = {}
    for name, key in TEST.items():
        pane = load_panel(root, key, limit)
        rules = load_rules(doc["profiles"][name])
        goal = family(key)[1]
        trial = report[name] = dict(n=len(pane.chars), width=0.0, open=0.0, pairs=0, results={})
        face = Contours(fonts(root)[family(key)[0]])
        predicted = []
        for c, it in zip(pane.chars, pane.items, strict=True):
            rule = rules["kana" if kana(c) else "kanji"]
            assert c not in rule.letters
            incoming = prepare(face.get(c))
            np.testing.assert_array_equal(incoming["x"], it["x"])
            np.testing.assert_array_equal(incoming["geo"].astype(np.float16), it["geo"])
            predicted.append(nn.apply(incoming, rule))
            _, _, white, info = pairs(it, detail=True)
            if white.any():
                a, b = predict(gap, info, white, rule.condition, rule.kana)
                g, h = nn.gaps.predict(info, white, rule.condition, rule.kana)
                trial["pairs"] += len(a)
                trial["width"] = float(max(trial["width"], np.max(abs(g - a))))
                trial["open"] = float(max(trial["open"], np.max(abs(h - b))))
        face.close()
        for method, native in options(pane, ref, goal, list(VARIANTS)):
            edits = trial["results"][method] = dict(count=0, peak=0.0, mismatches=0, mae=0.0)
            for item, step, other in zip(pane.items, native, predicted, strict=True):
                x = item["x"].astype(float)
                z = other[VARIANTS[method]]
                edits["count"] += z.size
                edits["peak"] = float(max(edits["peak"], np.max(abs(z - step))))
                edits["mae"] += float(abs(z - step).sum())
                edits["mismatches"] += int(
                    (np.rint((x + z) / 0.128) != np.rint((x + step) / 0.128)).sum()
                )
            edits["mae"] /= edits["count"]
            if edits["mae"] > 1.0e-4:
                raise ValueError((name, method, edits))
            print(name, method, edits, flush=True)
    return dict(families=report, limit=limit, catalog=hash_of(KIT / "catalog.json"))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.limit and not a.out:
        p.error("provide --out for a partial test")
    doc = compare(a.root, a.limit)
    path = a.out or a.root / "cut-port.json"
    path.write_text(json.dumps(doc, indent=1, allow_nan=False) + "\n")
