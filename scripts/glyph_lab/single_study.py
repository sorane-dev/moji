"""Verify the high-resolution MJ observation model on independent mask sets."""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import torch
from comparison import read
from fusion_study import store
from large_input import SIDE
from large_input_study import GROUPS, verify
from large_input_study import frozen as prior
from metrics import save_json
from prepare import digest
from qa_data import load
from quality import SIZES
from scale_data import teach
from single_precision import frozen, infer

LABEL = "kanji1"
GROUP = "single/mj"


def run(root, part):
    started = monotonic()
    recipe = frozen(root, "mj")
    rows, teacher, order = load(root, part)
    folder = root / "large-input" / part
    old = read(folder / "raw512.json")
    if (
        old["ordering"] != order
        or old["selection"] != prior(root)
        or [v["id"] for v in old["rows"]] != teacher.ids
    ):
        raise ValueError("misaligned high-resolution trace seed")
    with gzip.open(folder / "raw512.json.gz", "rt") as f:
        initial = json.load(f)
    high = teach(teacher, SIDE)
    dest = root / GROUP / part
    dest.mkdir(exist_ok=False)
    trial, steps, cost = infer(root, high, "mj", [recipe], 1, initial=initial)[recipe]
    print(part, len(rows), "frozen", round(monotonic() - started, 1), flush=True)
    store(dest, LABEL, trial)
    primary = {s: teacher.images(s) for s in SIZES}
    token = digest(root / GROUP / "selection.json")
    out = verify(
        root,
        part,
        LABEL,
        teacher,
        order,
        token,
        trial,
        steps,
        cost,
        primary,
        group=GROUP,
        measured_sizes=(SIDE,),
        render_domain="mj",
    )
    save_json(
        dest / "summary.json",
        {"ordering": order, "selection": token, "results": {LABEL: out}},
    )
    print(part, LABEL, out, round(monotonic() - started, 1), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("parts", choices=GROUPS, nargs="+")
    a = p.parse_args()
    torch.set_num_threads(1)
    for key in a.parts:
        run(a.root, key)
