"""Compare width and counter constraints on the validation families only."""

from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
import json
from pathlib import Path
from time import monotonic
import numpy as np
import torch

from cut_design import SETS, family
from cut_infer import load_panel, options, Panel
from cut_model import read_model
from cut_motion import outline_info
from cut_space import protect
from gap_model import restore
from ids_tree import Lexis
from print_data import indices, matrix
from score_sections import models
from select_cut import render_one
from sources import ROOT, fonts, hash_of
from shore_force import Graph, adapt
from shore_model import restore as shore
from stroke_fit import direction, rules
from stroke_force import Edit, TRIALS

# Prespecified comparisons with exactly the same motion field, apart
# from the named change. Kept out of model selection.
CONTRAST = {
    "bridge0": replace(TRIALS["bridge"], width=0.0),
    "bridgeflat": replace(TRIALS["bridge"], rule="body"),
    "bridgelinear": replace(TRIALS["bridge"], rule="linear"),
    "bridgehidden": replace(TRIALS["bridge"], rule="blind"),
    "bridgebrush": replace(TRIALS["bridge"], contact="brush"),
    "bridgetie": replace(TRIALS["bridge"], join=0.0),
    "bridgekeep": replace(TRIALS["bridge"], contact="kept"),
    "bridgebase": replace(TRIALS["bridge"], contact="full"),
}
START = ["freetype", "checked", "safe", "blind", "adapt"]
METRICS = [
    "iou",
    "area_pp",
    "gap_error",
    "merged",
    "lost_counter",
    "extra_counter",
    "turned",
    "joints",
    "broken",
    "rough",
]


def reduced(panel):
    take = np.flatnonzero(~panel.script)
    return Panel(
        panel.family,
        "".join(panel.chars[i] for i in take),
        [panel.items[i] for i in take],
        panel.script[take],
        panel.supports,
        panel.source,
        panel.root,
    )


class Workshop:
    def __init__(self, root):
        self.gap = restore(root / "gap-model")
        self.contacts = {"full": shore(root / "shore-model"), "plain": shore(root / "shore-blind")}
        self.rules = models(root)
        self.net = read_model(root / "cut-model")
        self.alt = read_model(root / "cut-plain")
        self.ids = Lexis(root / "sources/IDS.TXT")
        self.files = fonts(root)

    def complete(self, panel, key, methods, check=False, record=None):
        src = family(panel.family)[0]
        s = panel.supports[key]["kanji"]
        controls = rules(self.files[src], self.files[key], self.ids, s, self.rules)
        beta = adapt(self.contacts, self.files[src], self.files[key], s)
        all_seeds = dict(options(panel, self.net, key, START, self.alt))
        for i, (c, it) in enumerate(zip(panel.chars, panel.items, strict=True)):
            seed = {k: v[i] for k, v in all_seeds.items()}
            seed["blend"] = 0.5 * (seed["blind"] + seed["adapt"])
            energy = Edit(it, direction(self.ids, c), controls, self.gap)

            graph = Graph(it, self.contacts, s, beta)

            def generate(m):
                if m in seed:
                    return seed[m]
                return energy.run(seed, (TRIALS if m in TRIALS else CONTRAST)[m], graph)

            result = {m: generate(m) for m in methods}
            if record is not None:
                record(graph)
            if check and i < 3:
                for tag in ("airref", "broad"):
                    orig = protect(it, seed["adapt"], tag, self.gap, s, False)
                    np.testing.assert_allclose(orig, generate(tag), rtol=0.0, atol=1.0e-9)
            yield result


def run(job):
    a, grp, key = job
    t = monotonic()
    torch.set_num_threads(1)
    p = reduced(load_panel(a.root, grp, a.limit))
    trainer = Workshop(a.root)
    draft = list(trainer.complete(p, key, a.methods, check=True))
    targets = matrix(a.root, key)[indices(p.chars), :, :, 0]
    data = {}
    for k in a.methods:
        rows = np.array(
            [
                render_one(row, step[k], outline_info(row), goal)
                for row, step, goal in zip(p.items, draft, targets, strict=True)
            ],
            float,
        )
        data[k] = rows.mean(0).tolist()
    print(key, len(draft), round(monotonic() - t, 1), flush=True)
    return key, dict(n=len(draft), characters=p.chars, results=data)


def choose(table):
    # Compare equally weighted cuts. Keep the image quality and area
    # of airref, require zero reversals and few broken tangent joins.
    base = table["airref"]
    feasible = [
        m
        for m, z in table.items()
        if z[0] >= base[0] - 0.001 and z[1] <= base[1] and z[6] == 0.0 and z[8] <= 0.52
    ]
    floor = min(table[m][2] for m in feasible)
    near = [m for m in feasible if table[m][2] <= floor + 0.005]
    return max(near, key=lambda m: table[m][0])


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--methods", nargs="+", default=START + list(TRIALS))
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.limit and not a.out:
        p.error("pass --out for a reduced panel")
    jobs = [(a, g, k) for g in SETS["val"] for k in family(g)[1:]]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        records = dict(pool.map(run, jobs))
    aggregate = {}
    for m in a.methods:
        z = np.stack([r["results"][m] for r in records.values()]).mean(0)
        print(m, *[f"{q:.5f}" for q in z], flush=True)
        aggregate[m] = z.tolist()
    names = [
        "gap-model",
        "cut-model",
        "cut-plain",
        "stroke-model",
        "stroke-blind",
        "shore-model",
        "shore-blind",
    ]
    hashes = {k: hash_of(a.root / k / "model.safetensors") for k in names}
    summary = dict(
        networks=hashes,
        metrics=METRICS,
        limit=a.limit,
        choices={k: asdict(TRIALS[k]) for k in a.methods if k in TRIALS},
        selected=choose(aggregate) if "airref" in aggregate else None,
        scores=aggregate,
        families=records,
    )
    (a.out or a.root / "stroke-model/validation.json").write_text(
        json.dumps(summary, indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
