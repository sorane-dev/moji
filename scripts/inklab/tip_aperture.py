"""Hold context and hand fixed; intervene on the horizontal stem width.

Widths from evaluated contours are diagnostics, never used in production.
See tip_practice_inputs for panel selection. Only the panel median is
available when drawing an unseen letter. None of these interventions
moves the rest of the glyph, so they cannot be pasted onto the stem.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np
import torch

from sources import ROOT
from tip_compare import match, Cast
from tip_matrix import format_query
from tip_practice_inputs import Pens, printed
from tip_practice import guide, apply, registered
from tip_practice_eval import new_targets
from tip_serif import decode, rise
from tip_serif_path import wing
from tip_wide import FONTS


def metrics(p, f, goal, g):
    a, b = rise(p, f[:, 3]), rise(goal, g[:, 3])
    err = np.linalg.norm(p - goal, axis=2)
    mass = wing(p, f[:, 3]) - wing(goal, g[:, 3])
    return np.column_stack([err.mean(1), abs(a - b), abs(mass), a, b])


def summary(v):
    return dict(zip(["arc", "height", "area", "rise", "target"], v.mean(0).round(5).tolist()))


def diagnose(root, source, pen, name, sans):
    folder = root / "nibs/practice"
    ids = source.select(6, sans)
    label, g, goal, _, _ = new_targets(root, name)
    i, j, _ = match(source.tags[ids], source.feat[ids], label, g)
    cut = label[j, 2] == 0
    ids, j = ids[i[cut]], j[cut]
    f = source.feat[ids]
    g, goal = g[j], goal[j]
    k = np.zeros(len(f), np.int32)
    hand = printed(root, pen.m, name)
    pen.supply(hand)
    sheet = (hand["letter"] < 16) & (hand["kind"] == 0)
    median = np.median(hand["f"][sheet, 3])
    blank = "gothic" if sans else "mincho"
    with np.load(folder / (blank + ".npz")) as samples:
        s = guide(pen.m, pen.packet(dict(samples), hand), 0)
    baseline = np.abs(f[:, 3] - g[:, 3])
    log = dict(
        n=len(f),
        source=float(f[:, 3].mean()),
        target=float(g[:, 3].mean()),
        demo=float(median),
        meanGap=float(baseline.mean()),
        sameDepth=int((f[:, 2] == g[:, 2]).sum()),
        cases={},
    )
    inputs = {
        "fixed": f[:, 3],
        "panel": median,
        "answer": g[:, 3],
    }
    observed = {}
    for setting, width in inputs.items():
        use = f.copy()
        use[:, 3] = width
        q = np.column_stack([format_query(use, k), source.photo[ids]])
        z, w = pen.draw(dict(x=q, f=use))
        a = apply(z, w, s)
        for tag, code in [("P", z), ("corrected", a)]:
            key = setting + "-" + tag
            v = metrics(decode(pen.m, code, use), use, goal, g).astype(float)
            observed[key] = v
            log["cases"][key] = summary(v)
            if setting != "fixed":
                arc = decode(pen.m, code, use)
                back = decode(pen.m, registered(pen.m, arc, f, use), f)
                back_vals = metrics(back, f, goal, g).astype(float)
                observed[key + "-back"] = back_vals
                log["cases"][key + "-back"] = summary(back_vals)
    log["widthBins"] = {}
    for lo, hi in [(0, 5), (5, 15), (15, 30), (30, 999)]:
        active = (baseline >= lo) & (baseline < hi)
        if active.any():
            log["widthBins"][str(lo)] = dict(
                n=int(active.sum()), cases={key: summary(v[active]) for key, v in observed.items()}
            )
    print(name, len(f), round(log["source"], 1), round(log["target"], 1), round(median, 1))
    for key, v in log["cases"].items():
        print(key, *[round(v[k], 2) for k in ["arc", "height", "area"]], flush=True)
    return log


def run(root, out):
    torch.set_num_threads(1)
    book = Cast(root / "nibs/wide")
    pen = Pens(root)
    cases = {name: diagnose(root, book, pen, name, sans) for name, sans in FONTS}
    out.write_text(json.dumps(cases, allow_nan=False, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, default=ROOT / "nibs/practice/width.json")
    run(**vars(p.parse_args()))
