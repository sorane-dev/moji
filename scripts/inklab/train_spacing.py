"""Fine-tune outline generation on contact and alignment examples.

The training loss sees group-constrained coordinates. For narrow spaces
predict which side of a boundary the facing point should land on, jointly
with the ordinary point regression. Use the same teacher tangent to measure
both residuals. No target vectors, widths or contact flags at inference.
"""

import argparse
import copy
import json
import time
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F

from blocks import seed_all, ema_update, save_weights
from graph_net import OutlineGraph, tensors, load_graph
from outline_data import FAMILIES
from outline_net import SCALE, normalize
from sources import ROOT
from train_graph import raw, graph_loss

S = torch.from_numpy(SCALE)


def expand(net):
    """The first six rays retain exactly the semantics of the previous net."""
    old = net.state_dict()
    new = OutlineGraph(net.embed[0].out_features, len(net.blocks), rays=8)
    state = new.state_dict()
    for key, weight in state.items():
        if weight.shape == old[key].shape:
            weight.copy_(old[key])
        elif key == "embed.0.weight":
            weight.zero_()
            weight[:, :-22] = old[key]
        else:
            assert key.endswith("change.0.weight")
            # Two extra incoming messages just before the two group means.
            weight.zero_()
            weight[:, :-64] = old[key][:, :-32]
            weight[:, -32:] = old[key][:, -32:]
    new.load_state_dict(state)
    return new


def data(root, i, split, stats):
    f, b, idx, edges, ends, of, y = raw(root, i, split)
    name = FAMILIES[i]
    with np.load(root / "outline" / name / (split + ".npz")) as db:
        p = db["p"][:, 0].round().astype("float32")
        on = db["on"]
    with np.load(root / "spacing" / name / (split + ".npz")) as db:
        ix = np.column_stack([idx, db["idx"]])
        edge = np.concatenate([edges, db["edge"]], 1)
        tie = db["tie"]
    feat = normalize(f, i, stats["mu"], stats["sd"])
    base = b @ stats["reg"][i]
    return dict(
        x=feat,
        idx=ix,
        edge=edge,
        ends=ends,
        tie=tie,
        y=(y - base) / SCALE,
        base=base,
        p=p,
        on=on,
        of=of,
    )


def to_batch(rows):
    x, edge, idx, ends, last, y, b, p, on, tie = map(np.concatenate, zip(*rows))
    batch = tensors(x, edge, idx, ends, last)
    y, b, p, on, tie = map(torch.from_numpy, (y, b, p, on, tie.astype("int64")))
    i = tie * 2 + torch.arange(2)
    keys = i.flatten()
    counts = torch.bincount(keys, minlength=2 * len(keys) // 2).clamp_min(1).float()
    return batch, y, b, p, on, (keys, counts)


def make_slice(r, a, b, offset=0):
    sl = slice(a, b)
    last = np.zeros(b - a, bool)
    last[r["of"][(r["of"] > a) & (r["of"] <= b)] - a - 1] = True
    return (
        r["x"][sl],
        r["edge"][sl],
        r["idx"][sl] + np.int32(offset - a),
        r["ends"][sl],
        last,
        r["y"][sl],
        r["base"][sl],
        r["p"][sl],
        r["on"][sl],
        r["tie"][sl] + np.int32(offset - a),
    )


def sample(train, kinds, rng):
    rows = []
    offset = 0
    for k in kinds:
        r = train[k]
        pos = rng.integers(len(r["of"]) - 1)
        a, b = r["of"][pos : pos + 2]
        rows.append(make_slice(r, a, b, offset))
        offset += b - a
    return to_batch(rows)


def aligned(raw, base, labels):
    v = raw * S + base
    key, count = labels
    components = v.reshape(-1, 3, 2).transpose(1, 2).reshape(-1, 3)
    mean = components.new_zeros(components.shape).index_add_(0, key, components) / count[:, None]
    return (mean[key].reshape(-1, 2, 3).transpose(1, 2).reshape(-1, 6) - base) / S


def boundary(p, on, local):
    a, b = local

    def foot(idx):
        return torch.where(on[idx, None, None], p[idx], (p + p[idx]) * 0.5)

    return torch.where(on[:, None, None], p, 0.25 * (foot(a) + foot(b)) + 0.5 * p)


def spacing(pred, truth, data):
    batch, _, base, p, on, _ = data
    _, edge, local, idx, _ = batch
    # Two new neighbors and the first two normal rays.
    k = idx[:, [0, 1, 6, 7]]
    z = edge[:, [0, 1, 6, 7]]
    j = local[1][k]

    def coords(value):
        pts = p[:, None] + (value * S + base).view(-1, 3, 2)
        return boundary(pts, on, local)

    actual = coords(truth)
    approx = coords(pred)
    tr = actual[j] - actual[k]
    length = tr.norm(dim=-1)
    u = tr / length.clamp_min(1.0)[..., None]

    def contact(points):
        # Linearization in a fixed reference frame around the true segment.
        rel = points[:, None] - torch.lerp(points[k], points[j], z[..., 4:5, None])
        return rel[..., 0] * u[..., 1] - rel[..., 1] * u[..., 0]

    d = contact(actual)
    est = contact(approx)
    valid = z[..., 10:11] * (length > 3.0)
    nearby = valid * z[..., 2:3] * torch.exp(-d.abs() * 0.035)
    # Be especially sensitive to a sign flip at a thin gap. A smooth target
    # around zero tolerates rounding differences in a single font unit.
    soft = F.binary_cross_entropy_with_logits(est / 2.4, torch.sigmoid(d / 2.4), reduction="none")
    residual = F.smooth_l1_loss(est / 12, d / 12, reduction="none", beta=0.16)
    return ((soft + 0.6 * residual) * nearby).mean()


@torch.inference_mode()
def validate(net, val):
    errors = []
    gaps = []
    for r in val:
        of = r["of"]
        total = hits = 0.0
        for j in range(0, len(of) - 1, 36):
            a, b = of[j], of[min(j + 36, len(of) - 1)]
            batch = to_batch([make_slice(r, a, b)])
            inputs, y, base, p, on, constraints = batch
            v = aligned(net(*inputs), base, constraints)
            total += (v - y).abs().sum().item()
            hits += spacing(v, y, batch).item() * (b - a)
        errors.append(total / r["y"].size)
        gaps.append(hits / len(r["y"]))
    return errors, gaps


def train(a):
    start = time.time()
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    path = a.out or a.root / "spacing-model"
    path.mkdir(parents=True, exist_ok=True)
    previous, stats = load_graph(a.root / "graph-model")
    np.savez(path / "stats.npz", **stats)
    net = expand(previous)
    ema = copy.deepcopy(net).requires_grad_(False).eval()
    opt = torch.optim.AdamW(
        net.parameters(), lr=a.lr, betas=(0.9, 0.978), weight_decay=0.02, foreach=True
    )
    cfg = dict(
        width=net.embed[0].out_features,
        depth=len(net.blocks),
        rays=8,
        params=sum(p.numel() for p in net.parameters()),
        batch=a.batch,
        lr=a.lr,
        seed=a.seed,
        steps=a.steps,
        weight=a.weight,
        inputs="integer Regular and projected coordinates",
    )
    train = [data(a.root, i, "train", stats) for i in range(len(FAMILIES))]
    val = [data(a.root, i, "val", stats) for i in range(len(FAMILIES))]
    (path / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    print(cfg, "seconds", round(time.time() - start, 1), flush=True)
    first = 0
    best = 1.0e5
    if a.resume:
        state = torch.load(path / "resume.pt", weights_only=True, map_location="cpu")
        assert state["config"] == cfg
        first = state["step"]
        best = state["best"]
        net.load_state_dict(state["net"])
        ema.load_state_dict(state["ema"])
        opt.load_state_dict(state["opt"])
        rng.bit_generator.state = state["rng"]
        torch.set_rng_state(state["torch"])
    running = count = 0
    for k in range(first + 1, a.steps + 1):
        kinds = rng.choice(len(train), a.batch, p=[0.228, 0.222, 0.245, 0.08, 0.225])
        batch = sample(train, kinds, rng)
        inputs, y, base, p, on, constraints = batch
        plain = net(*inputs)
        pred = aligned(plain, base, constraints)
        loss = (
            graph_loss(pred, y, inputs)
            + a.weight * spacing(pred, y, batch)
            + 0.08 * F.smooth_l1_loss(plain, y, beta=0.12)
        )
        lr = float(
            a.lr * min(1.0, k / 450) * (0.075 + 0.925 * np.cos(k / a.steps * np.pi / 2) ** 2)
        )
        for group in opt.param_groups:
            group["lr"] = lr
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        if k % 3 == 0:
            ema_update(ema, net, min(0.986, 1.0 - 3.0 / (k + 4)))
        running += loss.item()
        count += 1
        if k in (1, 50) or k % 200 == 0:
            print(
                k,
                "loss",
                round(running / count, 6),
                "sec",
                round(time.time() - start, 2),
                flush=True,
            )
            if not np.isfinite(running):
                raise ValueError("nonfinite loss")
            running = count = 0
        if k % a.check == 0 or k == a.steps:
            errors, gaps = validate(ema, val)
            score = float(np.mean(errors) + a.weight * np.mean(gaps))
            row = dict(
                step=k, score=score, errors=errors, gaps=gaps, seconds=round(time.time() - start, 1)
            )
            with (path / "history.jsonl").open("a") as f:
                print(json.dumps(row), file=f)
            print("validation", row, flush=True)
            if score < best:
                best = score
                save_weights(ema, path)
                (path / "best.json").write_text(json.dumps(row))
            tmp = path / "resume.tmp"
            torch.save(
                dict(
                    config=cfg,
                    net=net.state_dict(),
                    ema=ema.state_dict(),
                    opt=opt.state_dict(),
                    best=best,
                    step=k,
                    rng=rng.bit_generator.state,
                    torch=torch.get_rng_state(),
                ),
                tmp,
            )
            tmp.replace(path / "resume.pt")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--seed", type=int, default=142905)
    parser.add_argument("--steps", type=int, default=24000)
    parser.add_argument("--batch", type=int, default=14)
    parser.add_argument("--check", type=int, default=800)
    parser.add_argument("--lr", type=float, default=0.00087)
    parser.add_argument("--weight", type=float, default=1.8)
    parser.add_argument("--resume", action="store_true")
    train(parser.parse_args())
