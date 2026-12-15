"""Withhold each family in turn and learn to combine recurring mark responses."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from blocks import seed_all
from cool import pace
from panel_context import write
from ribbon_eye import FOLDER
from ribbon_traits import Marks, POOL, DEVREF, VALID, TRAITS
from ribbon_links import Lessons, Link
from sources import ROOT, hash_of


def train(root, device, model, name, width, steps, batch, seed):
    dev = torch.device(device)
    seed_all(seed)
    rng = np.random.default_rng(seed)
    start = monotonic()
    marks = Marks(root, model)
    bank = Lessons(marks, dev)
    net = Link(bank.features, width).to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=0.001, weight_decay=0.006, foreach=False)
    history = []
    best = np.inf
    loss = 0.0
    path = root / FOLDER / (name + ".npz")
    print("bank", len(bank.families), bank.features, round(monotonic() - start, 3), flush=True)
    for i in range(steps + 1):
        if i:
            opt.param_groups[0]["lr"] = (
                0.0017 * (0.55 + 0.45 * np.cos(np.pi * i / steps)) * min(1.0, (i + 30) / 140)
            )
            v = net.cost(*bank.batch(rng, batch))
            opt.zero_grad(set_to_none=True)
            v.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 0.5)
            opt.step()
            pace(dev)
            loss += float(v.detach())
        if i in (0, 50, 100, 200, steps) or i % 250 == 0:
            metrics = bank.check(net)
            score = float(0.75 * metrics.mean() + 0.25 * metrics[:2].mean())
            avg = loss / max(1, i - (history[-1]["step"] if history else 0))
            row = dict(
                step=i,
                loss=avg,
                seconds=round(monotonic() - start, 2),
                score=score,
                validation=metrics.tolist(),
            )
            history.append(row)
            print(
                i,
                row["seconds"],
                round(avg, 5),
                round(score, 6),
                " ".join(f"{v:.3f}" for v in metrics),
                flush=True,
            )
            if score < best:
                best = score
                np.savez_compressed(
                    path, **{k: w.detach().cpu().numpy() for k, w in net.state_dict().items()}
                )
            loss = 0.0
    write(
        path.with_suffix(".json"),
        dict(
            model=model,
            name=name,
            width=width,
            features=bank.features,
            seed=seed,
            steps=steps,
            batch=batch,
            history=history,
            sha=hash_of(path),
            picked=min(history, key=lambda r: r["score"])["step"],
            traits=TRAITS,
            scope=POOL,
            references=DEVREF,
            validation=VALID,
            registry=hash_of(root / FOLDER / (model + "-marks.json")),
        ),
    )


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--model", default="mixture")
    ap.add_argument("--name", default="shared")
    ap.add_argument("--width", type=int, default=64)
    ap.add_argument("--steps", type=int, default=12000)
    ap.add_argument("--batch", type=int, default=320)
    ap.add_argument("--seed", type=int, default=7170)
    train(**vars(ap.parse_args()))
