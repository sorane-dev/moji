"""Freeze multiple treatments of the same native outlines before scoring any.

The fixed-space comparison uses the same rules on the two-part layouts,
without consulting the learned displacement or any target outline.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import numpy as np

from counterform_edit import valid
from part_clearance import clear
from pieces_data import STYLES
from portions import fetch
from role_notice import notices
from score_loops import freeze, save, scores, predictions
from sources import ROOT

FIXED = {"narrow": 0.45, "separate": 1.35, "open": 2.25}


def layouts(doc, data):
    return [(p, m, f, valid(m, f)) for (p, m), f in zip(data, doc["ids"], strict=True)]


def make(a, out):
    t = monotonic()
    out.mkdir(exist_ok=True, parents=True)
    data, doc, rev = fetch(a.root, a.split, a.style)
    rows = layouts(doc, data)
    job = dict(
        style=a.style,
        split=a.split,
        chars=doc["chars"],
        ids=doc["ids"],
        guide=doc["guide"],
        source=rev,
        fonts={},
        policies={},
        eligible=[ok for *_, ok in rows],
        notes=doc["notes"],
    )
    credit = notices(a.root, out)
    learned = [name for name in a.methods if name not in FIXED and name != "optical"]
    if learned:
        from counterform_edit import propose

        _, guides, _, recipe = predictions(a.root, a.split, a.style)
        assert recipe["sha"] == doc["guide"]
        drafts, configuration = propose(a.root, a.style, rows, guides, learned, a.model)
        job["correction"] = configuration
    print(a.style, "rows", len(rows), sum(job["eligible"]), round(monotonic() - t, 2), flush=True)
    for name in a.methods:
        paper = {}
        actions = []
        for i, (ch, (layers, tags, f, ok)) in enumerate(zip(doc["chars"], rows, strict=True)):
            if not ok or name == "optical":
                parts, notes = layers, {}
            elif name in FIXED:
                parts, amount = clear(layers, f[0] == "⿱", FIXED[name])
                notes = dict(clearance=amount) if amount else {}
            else:
                parts, notes = drafts[name][i]
            assert len(layers) == len(parts)
            for before, after in zip(layers, parts, strict=True):
                assert len(before) == len(after)
                for (ops, x), (spec, y) in zip(before, after, strict=True):
                    assert spec == ops and x.shape == y.shape and np.isfinite(y).all()
            paper[ord(ch)] = [p for layer in parts for p in layer]
            actions.append(notes)
        job["policies"][name] = actions
        record = job["fonts"][name] = freeze(out, a.style, name, paper, job, credit)
        if name == "optical":
            assert record == doc["fonts"]["optical"]
        print(
            name,
            record["sha"],
            sum(bool(x) for x in actions),
            round(monotonic() - t, 2),
            flush=True,
        )
    save(out, job)


def run(a):
    out = (a.out or a.root / ("interactions-" + a.split)) / a.style
    if not a.reuse:
        make(a, out)
    scores(a, out)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--style", choices=STYLES, required=True)
    p.add_argument("--split", choices=["val", "test"], default="val")
    p.add_argument("--model", type=Path)
    p.add_argument("--methods", nargs="+", default=["optical", *FIXED])
    p.add_argument("--reuse", action="store_true")
    run(p.parse_args())
