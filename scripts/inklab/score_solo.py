"""Compare the named and compositional hypotheses after writing all CFFs.

The wide-catalog search is independent of route selection, which uses no
retrieval scores. The full-alphabet comparison restores the original risk by
retaining *all* of the unmodified characters.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json

import numpy as np

from metrics import compare, interval, summarize
from pieces_data import STYLES
from score_loops import draws
from solo_route import read, Study
from sources import ROOT, hash_of
from structure import spatial
from tree_data import Corpus
from wide_score import Reader


def audit(tiles, goal, reader, labels):
    v = compare(tiles, goal, stem=True)
    t = [spatial(a >= 128, b >= 128) for a, b in zip(tiles, goal, strict=True)]
    v.update({k: np.asarray([q[k] for q in t]) for k in t[0]})
    records = reader.scan(tiles, labels, np.ones(len(tiles), bool))
    v.update(retrieve=records[:, 0] == labels, top5=records[:, 1] <= 5)
    v["right"] = v["retrieve"] & ~v["gap_error"]
    return v, records


def pair(scores, chars, base="front", key="named"):
    result = {}
    if chars.sum() < 3:
        return result
    for k in (
        "iou",
        "area_pp",
        "gap_error",
        "retrieve",
        "right",
        "merged",
        "split",
        "lost_counter",
    ):
        x, y = [scores[m][k].astype(float) for m in (base, key)]
        d = (y - x).mean(0)[chars]
        result[k] = dict(delta=round(float(d.mean()), 6), ci=interval(d))
    return result


def combine(sides):
    return {
        key: {k: np.stack([d[key][k] for d in sides]) for k in sides[0][key]} for key in sides[0]
    }


def report(values, mask):
    gathered = {}
    for tag, row in values.items():
        gathered[tag] = summarize({k: v[:, mask].ravel() for k, v in row.items()})
    return dict(chars=int(mask.sum()), scores=gathered, paired=pair(values, mask))


def main(root, reader):
    t = monotonic()
    catalog = Reader(reader)
    corpus = Corpus(root)
    folder = root / "solo-mix"
    route = read(folder / "route.json")
    digest = hash_of(folder / "route.json")
    sides = []
    eligible = []
    rows = {}
    selected = []
    for style in STYLES:
        study = Study(root, "test", style)
        out = folder / style
        spec = read(out / "manifest.json")
        assert spec["route"] == digest
        assert spec["forward"] == hash_of(study.src / "manifest.json")
        assert spec["restored"] == hash_of(study.dest / "manifest.json")
        valid, chosen = draws(out, spec, "named")
        assert valid.all()
        index = study.index
        use = np.asarray(spec["chosen"])
        assert np.array_equal(chosen[~use], study.all[~use])
        subset = study.drafts[spec["method"]]
        assert np.array_equal(chosen[index][use[index]], subset[use[index]])
        mask = np.zeros(len(use), bool)
        mask[index] = True
        assert not (use & ~mask).any()
        selected.append(use)
        known = np.array([catalog.labels[c] for c in study.chars])
        goal = corpus.ink("test")[:, study.cut, ..., 0]
        ext = {}
        whole = {}
        small = {}
        for key, tiles in dict(front=study.all, target=goal).items():
            v, r = audit(tiles, goal, catalog, known)
            whole[key] = v
            small[key] = {k: value[index] for k, value in v.items()}
            ext[key + "_scan"] = r
        for key, tiles in study.drafts.items():
            if key == "front":
                continue
            v, r = audit(tiles, goal[index], catalog, known[index])
            small[key] = v
            ext[key + "_scan"] = r
        base = route["setting"]["method"]
        # These rows are already verified to have the same coverage as
        # the corresponding printed glyph in the selector's final font.
        whole["named"] = {k: v.copy() for k, v in whole["front"].items()}
        ext["named_scan"] = ext["front_scan"].copy()
        ext["named_scan"][use] = ext[base + "_scan"][use[index]]
        for k, v in whole["named"].items():
            v[use] = small[base][k][use[index]]
        small["named"] = {k: v[index] for k, v in whole["named"].items()}
        for name, m in small.items():
            for k, v in m.items():
                ext[name + "_" + k] = v
        np.savez_compressed(
            out / "audit.npz", index=index, chosen=use, chars=list(study.chars), **ext
        )
        rows[style] = dict(
            selected=int(use.sum()),
            metrics={k: summarize(r) for k, r in whole.items()},
            examples={k: summarize(r) for k, r in small.items()},
            font=spec["fonts"]["named"]["sha"],
            audit=hash_of(out / "audit.npz"),
        )
        sides.append(whole)
        eligible.append(small)
        print(style, round(monotonic() - t, 2), int(use.sum()), flush=True)
    groups = {
        "all": np.ones(len(mask), bool),
        "available": mask,
        "selected": np.any(selected, axis=0),
        "elsewhere": ~mask,
        "ordinary": study.query["tree"],
        "overlap": study.query["operator"] == "⿻",
        "same": study.query["same"],
        "other": ~study.query["same"],
    }
    values = combine(sides)
    result = {k: report(values, g) for k, g in groups.items() if g.any()}
    hypothesis = combine(eligible)
    compare_all = report(hypothesis, np.ones(len(index), bool))
    for k, info in result.items():
        print(
            k,
            info["chars"],
            *(
                round(info["scores"][m][key], 4)
                for key in ("iou", "gap_error", "retrieve", "right")
                for m in ("front", "named")
            ),
            flush=True,
        )
    info = dict(
        route=digest,
        catalog=catalog.stamp,
        candidates=len(catalog.labels),
        selection=route["best"],
        group=result,
        detail=compare_all,
        style=rows,
    )
    (folder / "summary.json").write_text(json.dumps(info, indent=1, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--reader", type=Path, default=ROOT / "wide-judge")
    a = p.parse_args()
    main(a.root, a.reader)
