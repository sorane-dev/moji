"""Distil a small offline reader from labelled overprints and real examples."""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
import torch

from blocks import seed_all
from cool import pace
from kana_data import read, positions, index
from panel_context import PLATES, write
from ribbon_eye import Guide, network, FOLDER
from ribbon_data import sample_background
from ribbon_refine import crosses
from ribbon_model import Section, teach
from train_ribbons import sample, evaluate
from sources import ROOT, hash_of

LAYERS = [1, 2, 4, 8, 12, 5, 1]


def impressions(root, indices):
    guide = Guide(root)
    byface = read(root)
    values = []
    for i in indices:
        for x in byface[i, index(PLATES["both"])]:
            values.extend(t.align().crop(x) for t in guide(x))
    return np.stack(values)


@torch.no_grad()
def targets(net, images, dev):
    items = []
    for i in range(0, len(images), 96):
        a = torch.as_tensor(images[i : i + 96], device=dev)
        p, q = net(a)
        items.append(torch.stack([a, p.sigmoid(), q.sigmoid()], dim=1))
        pace(dev)
    return torch.cat(items)


def run(root, device, base, name, width, steps, seed):
    netdir = root / FOLDER
    path = netdir / (name + ".npz")
    cv2.setNumThreads(1)
    dev = torch.device(device)
    seed_all(seed)
    rng = np.random.default_rng(seed)
    start = monotonic()
    teacher = network(root, base, device=device)
    pupil = Section(width, LAYERS).to(dev)
    pool = sample_background(root, dev)
    mixed = crosses(root, positions("train"), rng, 12)
    separate = crosses(root, positions("val"), rng, 9)
    fragments = torch.as_tensor(mixed, dtype=torch.float, device=dev) / 255.0
    val = torch.as_tensor(separate, dtype=torch.float, device=dev) / 255.0
    train = targets(teacher, impressions(root, positions("train")), dev)
    check = targets(teacher, impressions(root, positions("val")), dev)
    del teacher
    novel = [sample(96, dev, pool) for _ in range(6)]
    known = [x.unbind(1) for x in val.split(84)]
    held = [x.unbind(1) for x in check.split(84)]
    params = sum(p.numel() for p in pupil.parameters())
    print(len(train), len(check), params, round(monotonic() - start, 2), flush=True)

    def choose(x, count):
        ids = torch.randint(0, len(x), (count,), device=dev)
        return x.index_select(0, ids).unbind(1)

    opt = torch.optim.AdamW(pupil.parameters(), lr=0.0021, weight_decay=0.003, foreach=False)
    history = []
    best = -1.0
    loss = 0.0
    for i in range(1, steps + 1):
        rate = 0.00235 * min(1.0, (i + 15) / 185.0) * (0.54 + 0.46 * np.cos(np.pi * i / steps))
        opt.param_groups[0]["lr"] = rate
        count = 12 if i < 0.4 * steps else 24
        set1 = sample(96 - count - 28, dev, pool)
        set2 = choose(fragments, 28)
        set3 = choose(train, count)
        x, y, b = [torch.cat(v) for v in zip(set1, set2, set3, strict=True)]
        v = teach(pupil(x), y, b)
        opt.zero_grad(set_to_none=True)
        v.backward()
        torch.nn.utils.clip_grad_norm_(pupil.parameters(), 1.25)
        opt.step()
        pace(dev)
        loss += float(v.detach())
        if i in (1, 100, steps) or i % 500 == 0:
            a = evaluate(pupil, novel)
            b = evaluate(pupil, known)
            c = evaluate(pupil, held)
            score = 0.25 * a["iou"] + 0.20 * b["hidden"] + 0.35 * c["iou"] + 0.20 * b["iou"]
            before = history[-1]["step"] if history else 0
            row = dict(
                step=i,
                time=round(monotonic() - start, 2),
                loss=loss / (i - before),
                synthetic=a,
                mixed=b,
                impressions=c,
                score=score,
            )
            history.append(row)
            print(
                i,
                row["time"],
                round(score, 5),
                a["iou"],
                b["iou"],
                b["hidden"],
                c["iou"],
                flush=True,
            )
            loss = 0.0
            if score > best:
                best = score
                np.savez_compressed(
                    path, **{k: w.detach().cpu().numpy() for k, w in pupil.state_dict().items()}
                )
    write(
        path.with_suffix(".json"),
        dict(
            model=name,
            base=hash_of(netdir / (base + ".npz")),
            width=width,
            dilation=LAYERS,
            layers=params,
            steps=steps,
            seed=seed,
            history=history,
            picked=max(history, key=lambda r: r["score"])["step"],
            sha=hash_of(path),
            reference=PLATES["both"],
            plates=hash_of(root / "kana/ink.npy"),
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--device", default="cuda")
    p.add_argument("--base", default="mixture")
    p.add_argument("--name", default="student")
    p.add_argument("--width", type=int, default=32)
    p.add_argument("--steps", type=int, default=18000)
    p.add_argument("--seed", type=int, default=43815)
    run(**vars(p.parse_args()))
