"""Train on paired practice and letter observations from non-BIZ fonts."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json
import numpy as np
import torch
import cool
from blocks import seed_all, save_weights
from sources import ROOT, hash_of
from tip_edge_fit import split_batches
from tip_edge_loss import criterion, marks
from tip_edge_read import read
from tip_exchange import KNOWN, DEV
from tip_matrix import Matrix
from tip_joint_model import Script
from tip_joint_loss import Loss


class Table:
    def __init__(self, root, reader, device):
        self.device = device
        files = root / "nibs/edge"
        base = files / "rails" / reader
        self.ids = {k: [] for k in (0, 1, 2)}
        self.hashes = {}
        parts = []
        start = 0
        for name in KNOWN + DEV:
            data = json.loads((base / (name + ".json")).read_text())
            if "sha" not in data:
                continue
            assert data["sha"] == hash_of(base / (name + ".npz"))
            assert data["raw"] == hash_of(files / (name + ".npz"))
            self.hashes[name] = data["sha"]
            row = read(base, name)
            ids = row["ids"]
            with np.load(files / (name + ".npz")) as d:
                parts.append(
                    (
                        row["field"],
                        row["rail"],
                        d["f"][ids],
                        d["g"][ids],
                        d["goal"][ids],
                        row["target"],
                    )
                )
                assert np.array_equal(row["kind"], d["kind"][ids])
                assert np.array_equal(row["split"], d["split"][ids])
            if name in DEV:
                assert np.all(row["split"] == 1)
            for j in range(4):
                for split in [1] if name in DEV else [0, 1]:
                    take = np.flatnonzero((row["split"] == split) & (row["kind"] == j))
                    if len(take):
                        self.ids[split + int(name in DEV)].append(take + start)
            start += len(ids)
        self.data = tuple(
            torch.tensor(np.concatenate(col), device=device, dtype=torch.float32)
            for col in zip(*parts)
        )
        self.count = {k: sum(map(len, ids)) for k, ids in self.ids.items()}
        assert sum(self.count.values()) == start
        pool = self.ids[0]
        self.size = np.array(list(map(len, pool)))
        self.pool = np.array([np.pad(t, (0, self.size.max() - len(t))) for t in pool])

    def sample(self, rng, n):
        groups = rng.integers(len(self.pool), size=n)
        return self.pool[groups, (rng.random(n) * self.size[groups]).astype(np.int64)]

    def batch(self, ids):
        i = torch.as_tensor(ids, dtype=torch.long, device=self.device)
        return [v[i] for v in self.data]


@torch.inference_mode()
def assess(table, plan, model, bounds, prior=False):
    model.eval()
    result = []
    for split in plan:
        totals = []
        for idx in split:
            data = table.batch(idx)
            a = model(*data[:2])
            totals.append(bounds.metrics(*data, torch.zeros_like(a) if prior else a))
            cool.pace(table.device)
        result.append(marks(torch.stack(totals).sum(0).cpu().numpy()))
    return np.stack(result)


def run(o):
    seed_all(o.seed)
    rng = np.random.default_rng(o.seed)
    t = monotonic()
    dest = o.root / "nibs/edge" / o.name
    dest.mkdir(exist_ok=True)
    tab = Table(o.root, o.reader, o.device)
    plan = [split_batches(tab.ids[k], 768, o.seed) for k in (1, 2)]
    config = {"width": o.width}
    model = Script(**config).to(o.device)
    print(
        "Eligible",
        tab.count,
        "weights",
        sum(w.numel() for w in model.parameters()),
        "setup",
        round(monotonic() - t, 2),
        flush=True,
    )
    bounds = Loss(Matrix(o.root), o.device, o.fair, o.breadth)
    prev = assess(tab, plan, model, bounds, True)
    print("Before", prev.round(3), flush=True)
    log = {
        "seed": o.seed,
        "steps": o.steps,
        "batch": o.batch,
        "every": o.every,
        "source": o.reader,
        "sha": hash_of(dest.parent / o.reader / "model.safetensors"),
        "model": config,
        "weight": o.weight,
        "fair": o.fair,
        "breadth": o.breadth,
        "previous": prev.tolist(),
        "examples": tab.count,
        "inputs": tab.hashes,
        "evaluation": [],
    }
    opt = torch.optim.AdamW(model.parameters(), lr=0.00085, weight_decay=0.038)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=0.001, total_steps=o.steps, pct_start=0.11, cycle_momentum=False
    )
    best = np.inf
    for step in range(1, o.steps + 1):
        model.train()
        batch = tab.batch(tab.sample(rng, o.batch))
        opt.zero_grad(set_to_none=True)
        actions = model(*batch[:2])
        loss, _ = bounds.score(*batch, actions, o.weight)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
        opt.step()
        schedule.step()
        cool.pace(o.device)
        if step % o.every and step != o.steps:
            continue
        q = assess(tab, plan, model, bounds)
        score = np.array([0.65, 0.35]) @ np.array(list(map(criterion, q)))
        duration = round(monotonic() - t, 2)
        log["evaluation"].append(
            dict(step=step, time=duration, loss=float(loss.detach()), score=score, val=q.tolist())
        )
        if score < best:
            best = score
            log["selected"] = step
            save_weights(model, dest)
        print(
            step,
            duration,
            round(score, 4),
            *q[0].round(3),
            "other",
            round(q[1, 0], 3),
            log.get("selected"),
            flush=True,
        )
        file = dest / "run.json"
        file.with_suffix(".tmp").write_text(json.dumps(log, allow_nan=False, indent=1) + "\n")
        file.with_suffix(".tmp").replace(file)
    if cool._pacer:
        print("peak junction", cool._pacer.high, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--reader", default="glance")
    p.add_argument("--name", default="program")
    p.add_argument("--breadth", type=float, default=0.0)
    p.add_argument("--fair", type=float, default=0.0)
    p.add_argument("--weight", type=float, default=1.0)
    p.add_argument("--width", type=int, default=80)
    p.add_argument("--steps", type=int, default=4200)
    p.add_argument("--batch", type=int, default=384)
    p.add_argument("--every", type=int, default=250)
    p.add_argument("--seed", type=int, default=3851)
    run(p.parse_args())
