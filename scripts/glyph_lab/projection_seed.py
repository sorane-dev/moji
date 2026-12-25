"""Seed the raster residual learner on MJ rows withheld from the 512px prior."""

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import torch
from anchor_data import OFFSET
from fusion_net import TRAIN, cohort
from metrics import save_json
from rescan_data import ROWS, WIDTH, load, proposal, sources
from scale_data import teach

GROUP = "projection512"
TRAINING = "cal_train"
VALIDATION = "cal_validation"


def shards(root, part, block=0, count=1, *, create=False):
    if not 0 <= block < count or part not in ROWS:
        raise ValueError("unexpected partition")
    data = cohort(root, part)
    _, parameters = sources(root, part)
    train = part == TRAINING
    if TRAIN.start != ROWS[TRAINING] or len(data.ids) != (
        TRAIN.stop - TRAIN.start if train else ROWS[part]
    ):
        raise ValueError("calibration overlap")
    if train:
        dst = root / GROUP / part / "seed"
        dst.mkdir(parents=True, exist_ok=True)
        parameters = {**parameters, "start_at": TRAIN.start, "n": len(data.ids)}
    else:
        dst = root / "rescan" / part / "seed"
    for i in range(
        (0 if train else OFFSET) + WIDTH * block, len(data.ids), WIDTH * count
    ):
        path = dst / f"{i:05d}.gz"
        batch = type(
            "SubFace",
            (),
            {
                "face": data.face,
                "gids": data.gids[i : i + WIDTH],
                "ids": data.ids[i : i + WIDTH],
            },
        )()
        params = {**parameters, "start": i}
        if train and create and not path.exists():
            outlines = proposal(root, teach(batch, 512), method=parameters["method"])
            tmp = path.with_suffix(".tmp")
            with gzip.open(tmp, "wt", compresslevel=2) as f:
                json.dump(outlines, f)
            from prepare import digest

            save_json(path.with_suffix(".json"), {**params, "paths": digest(tmp)})
            tmp.replace(path)
        traces = load(path, params)
        if len(traces["paths"]) != len(batch.gids):
            raise ValueError("wrong seed count")
        yield i, batch, traces


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--block", type=int, default=0)
    p.add_argument("--count", type=int, default=1)
    a = p.parse_args()
    torch.set_num_threads(1)
    started = monotonic()
    for index, group, paths in shards(a.root, TRAINING, a.block, a.count, create=True):
        print(index, len(group.ids), round(monotonic() - started, 2), flush=True)
