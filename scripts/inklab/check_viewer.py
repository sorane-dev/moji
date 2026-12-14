"""Offline proofreader for every held-out design, with a private review queue."""

import argparse
import json
from pathlib import Path

import numpy as np

from pieces_data import STYLES, Pieces
from print_data import ORDER
from proof_data import load
from proof_model import point_map
from score_advice import SELECTED
from sources import ROOT
from type_proposals import folder, stored
from viewer import write_page, gray64


def group(root, split, corpus):
    path = root / ("check-" + split)
    record = json.loads((path / "summary.json").read_text())
    with np.load(path / "decisions.npz") as f:
        decide = dict(f)
    d = load(root, split)
    items = []
    counter = 0
    for k, style in enumerate(STYLES):
        base = folder(root, split, style)
        source = (base / "fonts").relative_to(root)
        ofl = sorted((base / "fonts").glob("*-OFL.txt"))[0].relative_to(root).as_posix()
        target = json.loads((base / "study-sites.json").read_text())
        cases = []
        for row, bag in stored(base):
            for (c, q), info in zip(row, bag, strict=True):
                j = counter
                assert d["char"][j] == c and d["ids"][j] == q and d["style"][j] == k
                counter += 1
                images = [corpus.get(k, c)[..., 0]]
                printed = {}
                modes = dict(real=dict(index=0))
                proposals = info["candidates"]
                for key in SELECTED:
                    ix = decide[key][j]
                    pick = int(ix - d["begin"][j])
                    prop = proposals[pick]
                    if pick not in printed:
                        printed[pick] = len(images)
                        images.append(prop["ink"])
                    m = dict(
                        index=printed[pick],
                        no=pick + 1,
                        risk=round(float(decide["prob"][ix]), 5),
                        sources=[s["letter"] for s in prop["sources"]],
                        treatment=prop["mode"],
                        ink=d["observed"][ix, 1].astype(int).tolist(),
                        points=point_map(decide["heat"][ix]),
                        sites=target[len(cases)][pick],
                        iou=round(float(d["iou"][ix]), 5),
                        identity=ORDER[decide[key + "_label"][j]],
                        margin=round(float(decide[key + "_margin"][j]), 5),
                    )
                    modes[key] = m
                cases.append(
                    dict(
                        letter=c,
                        formula=q,
                        kind=split,
                        style=style,
                        methods=modes,
                        images=gray64(255 - np.hstack(images)),
                        total=len(images),
                        candidates=len(proposals),
                        formulaCounts=info["count"],
                        estimate=np.round(d["expected"][j, 1].astype(float), 2).tolist(),
                    )
                )
        items.append(dict(style=style, source=source.as_posix(), license=ofl, rows=cases))
        print("packed", split, style, len(cases), flush=True)
    assert counter == len(d["char"])
    return dict(summary=record, data=items)


def main(root):
    corpus = Pieces(root)
    all_data = {name: group(root, name, corpus) for name in ["test", "gallery"]}
    write_page(root, "check", dict(experiments=all_data, policies=SELECTED))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    main(**vars(p.parse_args()))
