"""Train a layered stroke reader without glyph masks or online handwriting labels."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from blocks import seed_all
from cool import pace
from panel_context import write
from ribbon_data import FOLDER, paint, sample_background
from ribbon_model import Section, measure, teach
from sources import ROOT, hash_of

HERE = Path(__file__).parent
STEPS = {
    "compact": [1, 2, 4, 8, 16, 8, 4, 1],
    "deep": [1, 2, 3, 6, 12, 20, 9, 5, 3, 2, 1],
    "single": [1, 2, 4, 8, 16, 4, 1],
}


def sample(batch, dev, pool):
    ink, a, b, _, _ = paint(batch, dev, pool)
    neg = int(batch * 0.1)
    if neg:
        ink[:neg] = b[:neg]
        a[:neg] = 0.0
    return ink, a, b


@torch.no_grad()
def evaluate(net, items):
    sums = {}
    for x, y, b in items:
        pred, _ = net(x)
        stats = measure(pred.sigmoid(), y, b)
        for k, v in stats.items():
            sums[k] = sums.get(k, 0.0) + float(v) / len(items)
        pace(x.device)
    return {k: round(t, 6) for k, t in sums.items()}


def train(root, device, model, width, steps, batch, seed, print_every):
    dev = torch.device(device)
    seed_all(seed)
    folder = root / FOLDER
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / (model + ".npz")
    net = Section(width, STEPS[model]).to(dev)
    params = sum(t.numel() for t in net.parameters())
    print("model", model, width, params, torch.version.hip, flush=True)
    pool = sample_background(root, dev)
    data = [sample(96, dev, pool) for _ in range(6)]
    opt = torch.optim.AdamW(net.parameters(), lr=0.0016, weight_decay=0.003, foreach=False)
    start = monotonic()
    best = -1.0
    history = []
    loss = 0.0
    for i in range(steps):
        rate = (
            0.0016
            * min((i + 6) / 140.0, 1.0)
            * (0.09 + 0.91 * (1.0 + np.cos(np.pi * i / steps)) * 0.5)
        )
        opt.param_groups[0]["lr"] = rate
        x, y, b = sample(batch, dev, pool if model != "single" else None)
        v = teach(net(x), y, b)
        opt.zero_grad(set_to_none=True)
        v.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.25)
        opt.step()
        pace(dev)
        loss += float(v.detach())
        if i in [0, 39, 139] or (i + 1) % print_every == 0 or i == steps - 1:
            scores = evaluate(net, data)
            score = 0.44 * scores["hidden"] + 0.56 * scores["visible"]
            prior = history[-1]["step"] if history else 0
            row = dict(
                step=i + 1,
                seconds=round(monotonic() - start, 2),
                loss=loss / (i + 1 - prior),
                **scores,
            )
            loss = 0.0
            history.append(row)
            print(row, flush=True)
            if score > best:
                best = score
                np.savez_compressed(
                    path,
                    **{k: w.detach().cpu().numpy() for k, w in net.state_dict().items()},
                )
                picked = i + 1
    keys = ["train_ribbons.py", "ribbon_data.py", "ribbon_model.py"]
    write(
        folder / (model + ".json"),
        dict(
            model=model,
            width=width,
            dilation=STEPS[model],
            layers=params,
            batch=batch,
            steps=steps,
            picked=picked,
            seed=seed,
            history=history,
            sha=hash_of(path),
            source={k: hash_of(HERE / k) for k in keys},
            plates=hash_of(root / "kana/ink.npy"),
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--model", choices=list(STEPS), default="compact")
    p.add_argument("--width", type=int, default=80)
    p.add_argument("--steps", type=int, default=11000)
    p.add_argument("--batch", type=int, default=96)
    p.add_argument("--seed", type=int, default=5913)
    p.add_argument("--print-every", type=int, default=400)
    train(**vars(p.parse_args()))
