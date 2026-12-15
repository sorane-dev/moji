"""Train a family-conditioned arc generator with a robust centre and flow."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import json

import numpy as np
import torch

from blocks import seed_all, save_weights
from cool import pace
from tip_set import Examples
from tip_net import Endings
from tip_matrix import BAND
from sources import ROOT


@torch.inference_mode()
def validate(model, bank, ids, basis):
    model.eval()
    groups = []
    for j in range(0, len(ids), 640):
        a = ids[j : j + 640]
        z, y = bank.batch(a)
        h, x = model.encode(z, bank.refset)
        diff = (((x - y) * bank.norm) @ basis).reshape(len(a), -1, 2) * BAND
        groups.append(diff.norm(dim=-1).mean(1))
        pace(bank.device)
    error = torch.cat(groups).cpu().numpy()
    return [float(error[bank.tag[ids, 3] == i].mean()) for i in range(4)]


def train(opts):
    t0 = monotonic()
    seed_all(opts.seed)
    rng = np.random.default_rng(opts.seed)
    out = opts.root / "nibs" / opts.out
    out.mkdir(parents=True, exist_ok=True)
    bank = Examples(opts.root, opts.device)
    ids = bank.restrict(0)
    val = bank.restrict(1)
    if opts.unique:
        # Two Kaisei variants share their kanji. Keep the distinct kana
        # designs outside this kanji experiment.
        ids = ids[bank.tag[ids, 0] != 9]
        val = val[bank.tag[val, 0] != 9]
    basis = torch.tensor(bank.m.basis, device=opts.device)
    arch = {"visual": not opts.blind, "style": not opts.plain, "d": opts.width}
    if opts.retain:
        if opts.plain:
            raise ValueError("the reference skip requires a style sample")
        arch["retain"] = True
    model = Endings(**arch).to(opts.device)
    n = opts.batch
    opt = torch.optim.AdamW(model.parameters(), lr=opts.lr, weight_decay=0.034)
    sched = torch.optim.lr_scheduler.OneCycleLR(
        opt,
        max_lr=opts.lr,
        total_steps=opts.steps,
        pct_start=0.075,
        div_factor=7,
        final_div_factor=14,
    )
    info = {"network": arch, "basis": bank.m.stamp, "train": len(ids), "options": vars(opts).copy()}
    del info["options"]["root"]
    print(len(ids), len(val), "parameters", sum(p.numel() for p in model.parameters()))
    groups = [ids[bank.tag[ids, 3] == k] for k in range(4)]
    best = np.inf
    logs = []
    losses = []
    w = bank.norm**0.38
    w = w / w.mean()
    for step in range(1, opts.steps + 1):
        model.train()
        idx = np.concatenate([rng.choice(q, n // 4) for q in groups])
        z, y = bank.batch(idx)
        if step % 8 == 1:
            refs = bank.refs(rng)
        r = refs
        if opts.translate and step % 4:
            # Translate a family's shape coordinates for one class
            # jointly. No test outlines or extra labels are involved.
            # The objective rewards recovering a new common trait from
            # demonstrations, even when it identifies no known face.
            x, h, m = refs
            gain = (0.38 / (bank.norm**0.70)).clamp(max=1.0)
            offsets = torch.randn((len(x), 4, len(gain)), device=x.device) * gain * opts.translate
            added = x[:, :, :4] @ offsets
            r = x, h + added, m
            y = y + (offsets[z[2]] * z[0][:, :4, None]).sum(1)
        e, u = model(z, r, y)
        # Weight the low modes, but penalize high frequency jitter
        # and implausible changes in direction as well.
        disp = ((e * bank.norm) @ basis).reshape(len(e), -1, 2)
        path = (disp.square() + 0.00004).sum(-1).sqrt().mean()
        turn = torch.diff(disp, dim=1).abs().mean()
        robust = ((e.square() + 0.003**2).sqrt() * w).mean()
        flow = (u.square() + 0.05**2).sqrt().mean()
        loss = path + turn * 1.3 + robust * 0.34 + flow * 0.50
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sched.step()
        pace(bank.device)
        losses.append(torch.stack([path.detach(), turn.detach(), flow.detach()]))
        if step in (100, opts.steps) or step % opts.every == 0:
            scores = validate(model, bank, val, basis)
            avg = float(np.mean(scores))
            metrics = torch.stack(losses).mean(0).tolist()
            losses = []
            print(
                step,
                "fit",
                *(round(v, 4) for v in metrics),
                "val",
                *(round(v, 3) for v in scores),
                "mean",
                round(avg, 3),
                round(monotonic() - t0, 1),
            )
            entry = {"step": step, "validation": scores, "mean": avg, "fit": metrics}
            logs.append(entry)
            if avg < best:
                best = avg
                save_weights(model, out)
                (out / "config.json").write_text(
                    json.dumps({**info, "best": entry}, indent=1) + "\n"
                )
            (out / "log.json").write_text(json.dumps(logs, indent=1) + "\n")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--out", default="draw")
    p.add_argument("--seed", default=221216, type=int)
    p.add_argument("--steps", default=9000, type=int)
    p.add_argument("--every", default=600, type=int)
    p.add_argument("--batch", default=512, type=int)
    p.add_argument("--width", default=160, type=int)
    p.add_argument("--lr", default=0.00185, type=float)
    p.add_argument("--blind", action="store_true")
    p.add_argument("--plain", action="store_true")
    p.add_argument("--retain", action="store_true")
    p.add_argument("--translate", type=float, default=0.0)
    p.add_argument("--unique", action="store_true")
    train(p.parse_args())
