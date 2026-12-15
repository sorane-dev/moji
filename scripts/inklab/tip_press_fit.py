"""Train on anonymous layers with independent typeset print supervision."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic
import numpy as np
import torch

import cool
from blocks import save_weights, seed_all
from sources import ROOT
from tip_press_data import Table
from tip_press_model import Press, grid, impression, error


def run(o):
    seed_all(o.seed)
    start = monotonic()
    folder = o.root / "nibs/press" / o.name
    folder.mkdir(exist_ok=True)
    log = dict(seed=o.seed, batch=o.batch, steps=o.steps, evaluation=[])
    device = o.device
    pos = grid(device)
    model = Press().to(device)
    rng = np.random.default_rng(o.seed)
    table = Table(o.root, o.device)
    print("episodes", len(table.train), len(table.dev), round(monotonic() - start, 2), flush=True)
    groups = []
    for i in (8, 12, 16, 20, 32):
        ok = table.n[table.train[:, 1]]
        part = table.train[(ok > (i - 4 if i < 32 else 20)) & (ok <= i)]
        if i == 8:
            part = table.train[ok <= i]
        if len(part):
            groups.append(part)
    assert sum(map(len, groups)) == len(table.train)
    probability = np.array(list(map(len, groups))) / len(table.train)
    val = table.dev[rng.choice(len(table.dev), o.batch * o.test, replace=False)]
    val = val[np.argsort(table.n[val[:, 1]])].reshape(o.test, o.batch, 2)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.0012, weight_decay=0.01)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        optimizer,
        max_lr=0.0014,
        total_steps=o.steps,
        pct_start=0.09,
        cycle_momentum=False,
    )
    best = np.inf
    for it in range(o.steps + 1):
        if it:
            model.train()
            p = groups[rng.choice(len(groups), p=probability)]
            batch = p[rng.integers(len(p), size=o.batch)]
            x, z, y = table.batch(batch)
            optimizer.zero_grad(set_to_none=True)
            pred = model(*x)
            im = impression(pred, z, x[-1], pos)
            obj, _ = error(x, pred, im, y)
            obj.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.47, error_if_nonfinite=True)
            optimizer.step()
            schedule.step()
            cool.pace(device)
        if it % o.every and it != o.steps:
            continue
        results = []
        model.eval()
        with torch.no_grad():
            for batch in val:
                x, z, y = table.batch(batch)
                pred = model(*x)
                im = impression(pred, z, x[-1], pos)
                loss, row = error(x, pred, im, y)
                results.append(torch.cat((loss[None], row)))
                cool.pace(device)
        score = torch.stack(results).mean(0).cpu().numpy()
        seconds = round(monotonic() - start, 2)
        print(it, seconds, *score.round(5), flush=True)
        log["evaluation"].append([it, seconds, *score.tolist()])
        if score[0] < best:
            best = score[0]
            save_weights(model, folder)
            log["selected"] = it
        (folder / "run.json").write_text(json.dumps(log, allow_nan=False, indent=1))
    if cool._pacer:
        print("peak junction", cool._pacer.high)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--name", default="attention")
    p.add_argument("--seed", type=int, default=411)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--steps", type=int, default=6600)
    p.add_argument("--test", type=int, default=16)
    p.add_argument("--every", type=int, default=300)
    run(p.parse_args())
