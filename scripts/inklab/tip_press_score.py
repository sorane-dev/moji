"""Score a drafted alphabet on fixed, automatically paired wide stumps.

Keep the previous position match throughout. A fallback is charged to
its method even when it would otherwise disappear from the evaluation.
"""

from argparse import ArgumentParser
from pathlib import Path
import json

import numpy as np

from sources import ROOT
from tip_compare import Cast, match
from tip_editor_score import samples
from tip_practice_eval import measurements, new_targets
from tip_wide import FONTS

NAMES = ["base", "fixed", "shift", "preserve", "project", "guard"]


def sealed(row):
    return {(t[-1], t[1]): t for t in row["cuts"]}


def assess(source, root, j, options):
    name, sans = FONTS[j]
    label, g, goal, _, _ = new_targets(root, name)
    ids = source.select(6, sans)
    ids = ids[np.isin(source.tags[ids, 0], [ord(c) for c in options])]
    src, ref, _ = match(source.tags[ids], source.feat[ids], label, g)
    ids = ids[src]
    modes = [k[6:] for k in next(iter(options.values())) if k.startswith("stock-")]
    tiers = ["original", *modes, *["engine-" + k for k in modes if k != "base"]]
    group = {c: {m: sealed(e["stock-" + m]) for m in modes} for c, e in options.items()}
    data = {k: [] for k in tiers}
    tags = []
    missing = 0
    for pos, i in enumerate(ids):
        cp, _, _, _, stroke, k = source.tags[i]
        variants = group[chr(cp)]
        key = (stroke, k)
        base = variants["base"].get(key)
        if base is None:
            missing += 1
            continue
        assert np.linalg.norm(np.array(base[2][:4]) - source.feat[i, :4]) < 0.001
        tags.append((cp, j, k, stroke, i, ref[pos]))
        for mode, t in variants.items():
            v = t.get(key)
            found = v is not None
            _, role, f, alt, _, raw, index = v or base
            assert index == stroke and role == k
            org = samples(raw, f[:2], k)[1]
            end = samples(alt, f[:2], k)[1] if alt else org
            control = "original" if mode == "base" else "engine-" + mode
            data[mode].append((f, end, found))
            data[control].append((f, org, found))
    assert missing == 0
    tags = np.stack(tags)
    r = tags[:, 5]
    scores = {}
    for mode, rows in data.items():
        f, p, found = map(np.stack, zip(*rows))
        metric = measurements(p, f, goal[r], g[r], tags[:, 2])
        w = np.linalg.norm(f[:, :2] - g[r, :2], axis=1)
        width = abs(f[:, 3] - g[r, 3])
        scores[mode] = np.c_[metric, found, f[:, 2] == source.feat[ids, 2], width, w]
    return tags, scores


def tabulate(tags, scores):
    roles = tags[:, 2]
    report = {}
    for mode, values in scores.items():
        a = np.stack([values[roles == k].mean(0) for k in range(4)])
        report[mode] = dict(
            n=len(values),
            kept=int(values[:, 8].sum()),
            depth=int(values[:, 9].sum()),
            mean=float(a[:, 0].mean()),
            arc=a[:, 0].round(6).tolist(),
            height=round(float(a[0, 1]), 5),
            area=round(float(a[0, 2]), 5),
            angle=a[:, 3].round(6).tolist(),
            join=a[:, 4].round(6).tolist(),
            weight=a[:, 10].round(6).tolist(),
            anchor=a[:, 11].round(6).tolist(),
        )
    return report


def display(tags, scores):
    report = tabulate(tags, scores)
    print("events", len(tags), np.bincount(tags[:, 2]), "glyphs", len(np.unique(tags[:, 0])))
    for mode, a in report.items():
        print(
            f"{mode:16}",
            a["kept"],
            a["depth"],
            round(a["mean"], 2),
            np.round(a["arc"], 2),
            round(a["height"], 2),
            round(a["area"]),
            np.round(a["weight"], 2),
            flush=True,
        )
    return report


def run(o):
    base = o.root / "nibs/press" / o.dest
    cast = Cast(o.root / "nibs/wide")
    all_tags = []
    all_scores = []
    for i in o.which:
        name = FONTS[i][0]
        print(name)
        path = base / (name + "-ends.json")
        tags, scores = assess(cast, o.root, i, json.loads(path.read_text()))
        display(tags, scores)
        all_tags.append(tags)
        all_scores.append(scores)
    if len(all_tags) > 1:
        print("BIZ")
        t = np.concatenate(all_tags)
        q = {k: np.concatenate([s[k] for s in all_scores]) for k in all_scores[0]}
        display(t, q)
        np.savez(base / "press.npz", tags=t, **q)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--which", type=int, nargs="+", default=[0, 1, 2, 3])
    p.add_argument("--dest", default="first")
    run(p.parse_args())
