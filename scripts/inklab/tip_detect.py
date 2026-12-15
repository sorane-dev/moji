"""Learn which of the many feasible cuts are actually terminals.

The only observations at inference are the candidate and the input
outlines. The controls suppress either the existing terminal samples
or visual context. Targets are weak correspondences, not judgments.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from torch import nn

from blocks import seed_all, save_weights, load_weights
from cool import pace
from sources import ROOT, hash_of
from tip_harvest import FAMILIES, STYLE
from tip_dev import DEV

NAMES = FAMILIES + DEV
ROLE = 4
GOOD = 6


def records(root, which):
    folder = root / "nibs" / "spots"
    manifest = json.loads((folder / "features.json").read_text())
    data = []
    for j, name in enumerate(NAMES):
        if j == 9:
            continue
        if which == "eval":
            if j >= len(STYLE) or not STYLE[j]:
                continue
        elif j < len(STYLE) and STYLE[j]:
            continue
        f = folder / (name + ".f32")
        if hash_of(f) != manifest["data"][name]:
            raise ValueError(name)
        table = np.fromfile(f, np.float32).reshape(-1, 600)
        assert np.all(table[:, 2] == j)
        table = table[np.isin(table[:, 1], [2] if which == "eval" else [0, 1])]
        data.append(table)
    return np.concatenate(data)


def columns(mode):
    # Four one-hot features, location, shoulders and search depth.
    # Only the curve of this candidate is withheld by the no_arc control.
    keep = np.ones(592, bool)
    if mode == "no_arc":
        keep[16:82] = False
    if mode == "shape":
        keep[82:] = False
    if mode == "no_bitmap":
        keep[144:] = False
    if mode == "seam":
        keep[16:] = False
    return np.flatnonzero(keep)


class Judge(nn.Module):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode
        n = len(columns(mode))
        self.register_buffer("offset", torch.zeros(n))
        self.register_buffer("scale", torch.ones(n))
        self.layers = nn.Sequential(
            nn.Linear(n, 144),
            nn.SiLU(),
            nn.Linear(144, 112),
            nn.SiLU(),
            nn.Linear(112, 72),
            nn.SiLU(),
            nn.Linear(72, 32),
            nn.SiLU(),
            nn.Linear(32, 1),
        )

    def transform(self, x):
        return ((x - self.offset) * self.scale).clamp(-5, 5)

    def forward(self, x):
        return self.layers(self.transform(x)).squeeze(1)


def assess(y, pred):
    y = y.astype(bool)
    guess = pred.astype(bool)
    right = int((guess & y).sum())
    proposed = int(guess.sum())
    count = int(y.sum())
    precision = right / max(1, proposed)
    recall = right / max(1, count)
    f1 = 2 * right / max(1, proposed + count)
    fhalf = 1.25 * right / max(1, proposed + count * 0.25)
    return dict(
        n=len(y),
        selected=proposed,
        positive=count,
        tp=right,
        precision=round(precision, 6),
        recall=round(recall, 6),
        f1=round(f1, 6),
        fhalf=round(fhalf, 6),
    )


def select(tags, prob, threshold=None):
    rows = []
    for k in range(4):
        active = tags[:, ROLE] == k
        y = tags[active, GOOD]
        p = prob[active]
        if threshold is None:
            bins = np.arange(0.15, 0.982, 0.005)
            # Precision receives more weight as this is automatic drawing.
            choices = [assess(y, p >= v) for v in bins]
            i = np.argmax([r["fhalf"] for r in choices])
            chosen = float(bins[i].round(4))
        else:
            chosen = float(threshold[k])
        rows.append(dict(cutoff=chosen, **assess(y, p >= chosen)))
    thr = np.array([r["cutoff"] for r in rows])
    yes = prob >= thr[tags[:, ROLE]]
    return dict(
        overall=assess(tags[:, GOOD], yes),
        roles=rows,
        macroF1=float(np.round(np.mean([r["f1"] for r in rows]), 6)),
        macroFhalf=float(np.round(np.mean([r["fhalf"] for r in rows]), 6)),
    )


@torch.no_grad()
def predict(net, x):
    net.eval()
    out = []
    for j in range(0, len(x), 4096):
        scores = net(x[j : j + 4096]).sigmoid()
        out.append(scores)
        pace(x.device)
    return torch.cat(out).cpu().numpy()


def prep(table, mode):
    tags = table[:, :8].astype(np.int32)
    inputs = np.ascontiguousarray(table[:, 8 + columns(mode)], dtype=np.float32)
    return tags, inputs


def train(o):
    start = monotonic()
    seed_all(o.seed)
    folder = o.root / "nibs" / "spots" / o.mode
    folder.mkdir(exist_ok=True)
    tags, x = prep(records(o.root, "train"), o.mode)
    net = Judge(o.mode)
    ids = np.flatnonzero(tags[:, 1] == 0)
    dev = np.flatnonzero(tags[:, 1] == 1)
    other = tags[dev, 2] >= len(FAMILIES)
    assert not (tags[ids, 2] >= len(FAMILIES)).any()
    assert not np.isin(tags[ids, 0], tags[dev, 0]).any()
    device = o.device
    a = torch.as_tensor(x[ids], device=device)
    b = torch.as_tensor(tags[ids, GOOD], device=device, dtype=torch.float32)
    test = torch.as_tensor(x[dev], device=device)
    del x
    net = net.to(device)
    sd, mean = torch.std_mean(a, dim=0)
    net.offset.copy_(mean)
    net.scale.copy_(1 / sd.clamp_min(0.015))
    pace(device)
    print(
        o.mode,
        len(ids),
        len(dev),
        int(other.sum()),
        sum(p.numel() for p in net.parameters()),
        flush=True,
    )
    optim = torch.optim.AdamW(net.parameters(), lr=o.lr, weight_decay=0.055)
    schedule = torch.optim.lr_scheduler.OneCycleLR(
        optim, o.lr, total_steps=o.steps, pct_start=0.10, div_factor=10, final_div_factor=12
    )
    loss_fn = nn.BCEWithLogitsLoss()
    best = -1
    for step in range(1, o.steps + 1):
        net.train()
        q = torch.randint(len(a), (o.batch,), device=device)
        inp = net.transform(a[q])
        inp = nn.functional.dropout(inp, p=0.045, training=True)
        score = net.layers(inp).squeeze(1)
        loss = loss_fn(score, b[q])
        optim.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(net.parameters(), 2.0)
        optim.step()
        schedule.step()
        pace(device)
        if step % o.every == 0 or step == o.steps:
            prob = predict(net, test)
            if not np.isfinite(prob).all():
                raise ValueError("nonfinite probabilities")
            transfer = select(tags[dev][other], prob[other])
            th = [r["cutoff"] for r in transfer["roles"]]
            known = select(tags[dev][~other], prob[~other], th)
            rate = transfer["macroFhalf"] + 0.25 * known["macroFhalf"]
            print(
                step,
                round(loss.item(), 4),
                transfer["overall"],
                th,
                round(rate, 4),
                round(monotonic() - start, 1),
                flush=True,
            )
            if rate > best:
                save_weights(net, folder)
                cfg = dict(
                    mode=o.mode,
                    seed=o.seed,
                    step=step,
                    steps=o.steps,
                    batch=o.batch,
                    lr=o.lr,
                    train=len(ids),
                    thresholds=th,
                    development=transfer,
                    familiar=known,
                    inputs=hash_of(folder.parent / "features.json"),
                    model=hash_of(folder / "model.safetensors"),
                )
                (folder / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
                best = rate


def restore(root, mode, device="cpu"):
    folder = root / "nibs" / "spots" / mode
    cfg = json.loads((folder / "config.json").read_text())
    file = folder / "model.safetensors"
    assert cfg["model"] == hash_of(file)
    assert cfg["inputs"] == hash_of(folder.parent / "features.json")
    return load_weights(Judge(mode), file, device), cfg


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument(
        "--mode", choices=["seam", "shape", "no_arc", "no_bitmap", "full"], default="full"
    )
    p.add_argument("--steps", type=int, default=8400)
    p.add_argument("--every", type=int, default=700)
    p.add_argument("--lr", type=float, default=0.002)
    p.add_argument("--device", default="cuda")
    p.add_argument("--batch", type=int, default=1024)
    p.add_argument("--seed", type=int, default=79831)
    train(p.parse_args())
