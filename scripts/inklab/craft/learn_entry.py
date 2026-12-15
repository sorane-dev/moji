"""Fit and check the neural brush on real shaft openings."""

import json
from argparse import ArgumentParser
from time import monotonic

import numpy as np
import torch

import cool
from blocks import save_weights, seed_all
from sources import ROOT, hash_of

from .entry_model import Brush, cost, distances, unpack


def choose(group):
    if len(group) < 5:
        return None
    h = np.bincount(group[:, 9].astype(np.int32))
    i = int(h.argmax())
    subset = group[group[:, 9] == i]
    if len(subset) < 5 or len(subset) < 0.57 * len(group) or len(set(subset[:, 0])) < 3:
        return None
    return subset


def records(root, scope):
    folder = root / "nibs/craft/entry" / scope
    log = json.loads((folder / "read.json").read_text())
    for i, name, total, n, digest, src in log["plates"]:
        f = folder / (name + ".read")
        assert hash_of(f) == digest
        rows = np.fromfile(f, dtype="<f4").reshape(-1, 84)
        assert len(rows) == n
        for k in range(4):
            selected = rows[rows[:, 2] == k]
            panel = choose(selected[selected[:, 3] == 1])
            if panel is None:
                continue
            query = selected[(selected[:, 3] == 0) & (selected[:, 9] == panel[0, 9])]
            if len(query):
                assert not set(panel[:, 0]).intersection(query[:, 0])
                yield i, name, k, panel, query


class Native:
    def __init__(self, root, device, check=False):
        self.device = device
        inputs = []
        self.ids = [[], [], []]
        self.names = []
        start = 0
        for scope in ["test"] if check else ["train", "validation"]:
            for i, name, k, panel, rows in records(root, scope):
                split = 0 if scope == "train" else 2 if i >= 18 else 1
                self.ids[split].append(np.arange(start, start + len(rows)))
                start += len(rows)
                raw, m = unpack(rows)
                cards, marks = unpack(panel)
                assert (m == marks[0]).all()
                inputs.append((raw, m, np.full(len(rows), len(inputs)), cards))
                self.names.append((scope, name, k))
        xx, mm, tags, banks = zip(*inputs, strict=True)
        self.count = [sum(map(len, j)) for j in self.ids]
        cap = max(map(len, banks))
        self.batchsize = cap
        pool = np.stack([np.pad(b, ((0, cap - len(b)), (0, 0))) for b in banks])
        self.length = np.array(list(map(len, banks)))
        self.groups = np.arange(len(self.length))
        self.x = torch.tensor(np.concatenate(xx), device=device)
        self.m = torch.tensor(np.concatenate(mm), device=device)
        self.keys = np.concatenate(tags)
        self.bank = torch.tensor(pool, device=device)
        if check:
            return
        self.size = np.array(list(map(len, self.ids[0])))
        self.pool = np.stack(
            [np.pad(v, (0, self.size.max() - len(v))) for v in self.ids[0]]
        )

    def pick(self, rng, n):
        group = rng.integers(len(self.pool), size=n)
        return self.pool[group, (rng.random(n) * self.size[group]).astype(int)]

    def batch(self, ids, rng=None):
        labels = self.keys[ids]
        i = torch.as_tensor(ids, device=self.device)
        j = torch.as_tensor(labels, device=self.device)
        if rng is None:
            bank = self.bank[j]
        else:
            sample = (rng.random((len(ids), 16)) * self.length[labels, None]).astype(
                int
            )
            bank = self.bank[j[:, None], torch.as_tensor(sample, device=self.device)]
        return self.x[i], self.m[i], bank


@torch.inference_mode()
def verify(model, tab, prior=False, check=False):
    model.eval()
    report = []
    for split in [1] if check else [1, 2]:
        parts = []
        for ids in np.array_split(
            np.concatenate(tab.ids[split]), 1 + tab.count[split] // 512
        ):
            x, k, b = tab.batch(ids)
            out = model(x[:, :4], k, b, prior)
            parts.append(distances(out, x, k))
            cool.pace(tab.device)
        result = torch.cat(parts).cpu().numpy()
        metrics = [
            g.mean(0)
            for g in np.split(result, np.cumsum(list(map(len, tab.ids[split])))[:-1])
        ]
        report.append(np.mean(metrics, axis=0))
        if check:
            print(np.reshape(cost(np.array(metrics)), (-1, 4)).round(3))
    return np.stack(report)


def run(o):
    seed_all(o.seed)
    rng = np.random.default_rng(o.seed)
    t = monotonic()
    dest = ROOT / "nibs/craft/entry" / o.name
    dest.mkdir(exist_ok=True)
    model = Brush(o.width).to(o.device)
    table = Native(ROOT, o.device, o.check)
    previous = verify(model, table, True, o.check)
    print(
        table.count,
        "weights",
        sum(v.numel() for v in model.parameters()),
        "setup",
        round(monotonic() - t, 2),
    )
    print("before", previous.round(3), cost(previous), flush=True)
    if o.check:
        from safetensors.torch import load_file

        model.load_state_dict(load_file(dest / "model.safetensors"))
        print("after", verify(model, table, check=True))
        return
    log = {
        "steps": o.steps,
        "batch": o.batch,
        "every": o.every,
        "width": o.width,
        "seed": o.seed,
        "inputs": {
            s: hash_of(dest.parent / s / "read.json") for s in ("train", "validation")
        },
        "previous": previous.tolist(),
        "count": table.count,
        "evaluation": [],
    }
    best = np.inf
    opt = torch.optim.AdamW(model.parameters(), lr=0.002, weight_decay=0.06)
    rate = torch.optim.lr_scheduler.OneCycleLR(
        opt, max_lr=0.002, total_steps=o.steps, pct_start=0.10, cycle_momentum=False
    )
    for step in range(1, o.steps + 1):
        model.train()
        opt.zero_grad(set_to_none=True)
        x, k, b = table.batch(table.pick(rng, o.batch), rng)
        pred = model(x[:, :4], k, b)
        error = cost(distances(pred, x, k))
        loss = (torch.log1p(0.22 * error) * 4.55).mean()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 0.7, error_if_nonfinite=True)
        opt.step()
        rate.step()
        cool.pace(o.device)
        if step % o.every != 0 and step != o.steps:
            continue
        q = verify(model, table)
        score = float(np.array([0.67, 0.33]) @ (cost(q) / cost(previous)))
        duration = round(monotonic() - t, 2)
        log["evaluation"].append(
            {
                "step": step,
                "seconds": duration,
                "loss": float(loss.detach()),
                "score": score,
                "valid": q.tolist(),
            }
        )
        if score < best:
            best = score
            log["selected"] = step
            save_weights(model, dest)
        print(
            step,
            duration,
            round(score, 4),
            cost(q).round(3),
            log["selected"],
            flush=True,
        )
        log["sha"] = hash_of(dest / "model.safetensors")
        (dest / "report.json").write_text(
            json.dumps(log, indent=1, allow_nan=False) + "\n"
        )


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--name", default="narrow")
    p.add_argument("--width", type=int, default=56)
    p.add_argument("--steps", type=int, default=4000)
    p.add_argument("--batch", type=int, default=512)
    p.add_argument("--every", type=int, default=400)
    p.add_argument("--seed", type=int, default=43569)
    p.add_argument("--device", default="cuda")
    p.add_argument("--check", action="store_true")
    run(p.parse_args())
