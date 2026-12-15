"""Train the corner, tangent and line decoder; hold out six cuts and 633 glyphs."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json
import numpy as np
import torch
from torch.nn import functional as F

from blocks import seed_all, save_weights
from cool import pace
from sources import ROOT, hash_of
from tip_set import Examples
from tip_harvest import FAMILIES, open_data
from tip_matrix import scaffold, BAND
from tip_net import restore
from tip_joints import Finish
from tip_priors import edge_set, signature


class Rows:
    def __init__(self, root, model, device):
        self.device = device
        net, _ = restore(root / "nibs" / model, device)
        b = Examples(root, device)
        self.order = b.tag
        self.role = torch.tensor(b.tag[:, 3], device=device, dtype=torch.long)
        self.font = b.font
        self.design = torch.tensor(b.feat, device=device)
        self.groups = []
        ok = b.tag[:, 0] != 9
        for split in [0, 1]:
            ids = b.restrict(split)
            ids = ids[ok[ids]]
            self.groups.append([ids[b.tag[ids, 3] == k] for k in range(4)])
        joints = []
        goal = []
        s = []
        for face in FAMILIES:
            d, _ = open_data(root, FAMILIES.index(face))
            labels = edge_set(root, face)
            joints.append(labels)
            goal.append(d["target"])
            take = d["row"][:, 1] == 4
            s.append(signature(d["row"][take, 2], labels[take]))
        self.joint = torch.tensor(np.concatenate(joints), device=device)
        self.truth = torch.tensor(np.concatenate(goal), device=device)
        self.signature = torch.tensor(np.stack(s), device=device)
        base = torch.tensor(scaffold(b.feat[:, 3], b.feat[:, 2]), device=device)
        basis = torch.tensor(b.m.basis, device=device)
        mean = torch.tensor(b.m.mean, device=device)
        self.reconstruction = torch.empty_like(self.truth)
        self.proposal = torch.empty_like(self.truth)
        with torch.no_grad():
            for i in range(0, len(b.tag), 768):
                ids = np.arange(i, min(len(b.tag), i + 768))
                query, actual = b.batch(ids)
                _, code = net.encode(query, b.refset)
                for z, dest in ((actual, self.reconstruction), (code, self.proposal)):
                    dest[ids] = (((z * b.norm) @ basis + mean) * BAND).reshape(-1, 97, 2) + base[
                        ids
                    ]
                pace(device)

    def draw(self, ids, mix):
        i = torch.tensor(ids, dtype=torch.long, device=self.device)
        k = self.role[i]
        path = self.proposal[i]
        if mix:
            v = torch.rand((len(ids), 1, 1), device=self.device)
            amp = (v * 1.6 - 0.18).clamp(0.0, 1.0)
            path = path * (1.0 - amp) + amp * self.reconstruction[i]
        return (
            (path, self.design[i], k, self.signature[self.font[i], k]),
            self.joint[i],
            self.truth[i],
        )


def loss_parts(x, out, step, labels, truth):
    y = labels
    heat = y[:, :, 0]
    reg = heat[:, :, None] / heat.mean().clamp(min=1.0e-3)
    bce = F.binary_cross_entropy_with_logits(out[:, :, 0], heat, reduction="none")
    local = (bce * (1.0 + heat * 2.0)).mean()
    line = F.binary_cross_entropy_with_logits(out[:, :, 8], y[:, :, 8])
    position = (y[:, :, 2:4] - x) / step[:, None, None]
    target = torch.cat([y[:, :, 1:2], position, y[:, :, 4:8]], -1)
    weight = out.new_tensor([0.45, 0.28, 0.28, 0.88, 0.88, 0.88, 0.88])
    tangent = (reg * ((out[:, :, 1:8] - target).square() + 0.001).sqrt() * weight).mean()
    move = (truth - x) / step[:, None, None]
    smooth = (((out[:, :, 9:11] - move).square() + 0.002).sqrt()).mean()
    relative = torch.diff(out[:, :, 9:11] - move, dim=1).abs().mean()
    return torch.stack([local, line, tangent, smooth, relative])


@torch.inference_mode()
def validate(model, bank, choice):
    out = []
    for ids in choice:
        parts = []
        for j in range(0, len(ids), 160):
            query, marks, y = bank.draw(ids[j : j + 160], False)
            draft, step = model(*query)
            loss = loss_parts(query[0], draft, step, marks, y)
            h = draft[:, :, 0].sigmoid()
            peaks = (h > 0.57) & (h >= h.roll(1, 1)) & (h > h.roll(-1, 1))
            shift = draft[:, :, 1].clamp(-1.6, 1.6)
            match = peaks & (marks[:, :, 0] > 0) & ((marks[:, :, 1] - shift).abs() < 1.2)
            expected = ((marks[:, :, 0] > 0) & (marks[:, :, 1].abs() <= 0.5)).float().sum()
            counts = torch.stack([match.float().sum(), peaks.float().sum(), expected])
            parts.append(torch.cat([loss, counts]))
            pace(bank.device)
        a = torch.stack(parts).cpu().numpy()
        ok, n, m = a[:, -3:].sum(0)
        out.append([*a[:, :5].mean(0), min(1.0, 2.0 * ok / max(1.0, n + m))])
    return np.array(out)


def train(a):
    t = monotonic()
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    out = a.root / "nibs" / a.out
    out.mkdir(exist_ok=True)
    b = Rows(a.root, a.model, a.device)
    z = Finish().to(a.device)
    groups = b.groups[0]
    evaluation = [rng.choice(k, min(len(k), 1024), replace=False) for k in b.groups[1]]
    print(
        len(b.order),
        sum(map(len, groups)),
        sum(p.numel() for p in z.parameters()),
        round(monotonic() - t, 1),
        flush=True,
    )
    opts = torch.optim.AdamW(z.parameters(), lr=a.lr, weight_decay=0.008)
    sched = torch.optim.lr_scheduler.OneCycleLR(opts, a.lr, total_steps=a.steps, pct_start=0.055)
    w = torch.tensor([1.0, 0.18, 0.86, 0.07, 0.30], device=a.device)
    best = np.inf
    for step in range(1, a.steps + 1):
        ids = np.concatenate([rng.choice(k, a.batch // 4) for k in groups])
        query, marks, y = b.draw(ids, True)
        draft, length = z(*query)
        parts = loss_parts(query[0], draft, length, marks, y)
        loss = (parts * w).sum()
        opts.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(z.parameters(), 1.0)
        opts.step()
        sched.step()
        pace(a.device)
        if step in (1, 100, a.steps) or step % a.every == 0:
            v = validate(z, b, evaluation)
            score = float((v[:, :5].mean(0) * w.cpu().numpy()).sum())
            print(
                step,
                round(score, 4),
                "loss",
                v[:, :5].mean(0).round(4),
                "peaks",
                v[:, -1].round(3),
                round(monotonic() - t, 1),
                flush=True,
            )
            if score < best:
                best = score
                info = {
                    "source": a.model,
                    "source_sha": hash_of(a.root / "nibs" / a.model / "model.safetensors"),
                    "seed": a.seed,
                    "epochs": a.steps,
                    "step": step,
                    "loss": score,
                    "monitor": v.tolist(),
                }
                save_weights(z, out)
                (out / "config.json").write_text(json.dumps(info, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--model", default="echo-long")
    p.add_argument("--out", default="finish")
    p.add_argument("--device", default="cuda")
    p.add_argument("--steps", type=int, default=10000)
    p.add_argument("--batch", type=int, default=144)
    p.add_argument("--every", type=int, default=500)
    p.add_argument("--lr", type=float, default=0.0036)
    p.add_argument("--seed", type=int, default=4517)
    train(p.parse_args())
