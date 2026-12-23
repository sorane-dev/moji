"""Rebuild a single-input font using an image-only analysis-by-synthesis readout."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from fusion_study import store
from large_input import SIDE
from large_input_study import verify
from metrics import save_json
from precision import SIZE
from qa_data import load
from quality import SIZES
from rescan_data import GROUP, WIDTH, proposal
from rescan_net import LABEL, Reader
from scale_data import teach
from single_precision import frozen, readout


def project(root, high, workers=2, *, verbose=False, reader_class=Reader, label=LABEL):
    if high.shape[1:] != (SIDE, SIDE) or high.dtype != np.uint8 or not len(high):
        raise ValueError("expected a set of 512px images")
    reader = reader_class(root)
    method = frozen(root, "mj")
    answer = {"side": SIZE, "paths": []}
    codes = []
    costs = []
    start = monotonic()
    for i in range(0, len(high), WIDTH):
        a = high[i : i + WIDTH]
        batch = proposal(root, a, workers, method=method)
        goals = reader.outputs(a, batch)
        output, steps, risk = readout(batch, goals, "mj", method)
        answer["paths"].extend(output["paths"])
        codes.extend(steps.tolist())
        costs.extend(risk.tolist())
        if verbose and (not i % (WIDTH * 10) or len(answer["paths"]) == len(high)):
            print(
                label, i + len(a), len(high), round(monotonic() - start, 1), flush=True
            )
    return answer, np.asarray(codes), np.asarray(costs), reader.token


def study(root, part, *, reader_class=Reader, group=GROUP, label=LABEL):
    start = monotonic()
    rows, teacher, order = load(root, part)
    dest = root / group / part
    dest.mkdir(exist_ok=False)
    batch, moves, cost, token = project(
        root,
        teach(teacher, SIDE),
        workers=1,
        verbose=True,
        reader_class=reader_class,
        label=label,
    )
    store(dest, label, batch)
    targets = {s: teacher.images(s) for s in SIZES}
    out = verify(
        root,
        part,
        label,
        teacher,
        order,
        token,
        batch,
        moves.tolist(),
        cost.tolist(),
        targets,
        group=group,
        measured_sizes=(SIDE,),
        render_domain="mj",
    )
    save_json(
        dest / "summary.json",
        {"ordering": order, "selection": token, "results": {label: out}},
    )
    print(part, label, len(rows), out, round(monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "parts", nargs="+", choices=("gj", "cal_test", "view_gj", "ivs", "scale_gj")
    )
    args = parser.parse_args()
    torch.set_num_threads(1)
    for part in args.parts:
        study(args.root, part)
