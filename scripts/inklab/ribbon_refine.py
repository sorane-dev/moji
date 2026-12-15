"""Adapt a synthetic reader to real fragments from the 32 reference letters.

Training uses a mixture of procedural strokes and fresh crossings of
unlabelled connected components. No crossing in a real print is labelled.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
import torch

from blocks import seed_all
from cool import pace
from kana_data import read, positions
from panel_context import PLATES, write, read_json
from ribbon_eye import Align, FOLDER, network
from ribbon_shape import X
from ribbon_data import sample_background
from ribbon_model import teach
from ribbon_trials import pieces
from sources import ROOT, hash_of
from train_ribbons import evaluate, sample


def crosses(root, ids, rng, repeat):
    data = read(root)
    pool = [row for i in ids for row in pieces(data[i], PLATES["both"])]
    result = []
    for c, _, w, stroke in pool:
        for j in range(repeat):
            # Stretch and skew part of the neighbouring design vocabulary.
            aij, bij = rng.uniform(0.8, 1.02), rng.uniform(-0.16, 0.16)
            cji, dji = rng.uniform(-0.19, 0.19), rng.uniform(0.69, 1.31)
            matrix = np.array([[aij, bij], [cji, dji]])
            if j % 5 == 0:
                matrix = np.eye(2)
            mat = np.column_stack([matrix, 64 - matrix.sum(1) * 64])
            a = cv2.warpAffine(stroke, mat, (128, 128))
            if rng.random() < 0.25:
                a = a[:, ::-1]
            mass = a.sum(0)
            y = (X @ a) / mass.clip(0.1)
            ix = np.flatnonzero(mass > 0.48)
            if len(ix) < 19:
                continue
            b = np.zeros_like(a)
            for _ in range(rng.choice(4, p=[0.11, 0.46, 0.33, 0.10])):
                _, _, _, item = pool[rng.integers(len(pool))]
                x = rng.choice(ix)
                y0 = y[x] + rng.normal(0, 8)
                m = np.array(
                    [
                        [rng.uniform(0.77, 1.35), rng.uniform(-0.56, 0.56)],
                        [0, rng.uniform(0.65, 1.3)],
                    ]
                )
                n = np.column_stack([m, [x, y0] - m.sum(1) * 64])
                z = cv2.warpAffine(item.T, n, (128, 128))
                b += z * (1 - b)
            # Vary prompt precision independently. Include non-intersecting
            # neighbours from the same style pool.
            if rng.random() < 0.42:
                item = pool[rng.integers(len(pool))][-1]
                dy = rng.choice([-1, 1]) * rng.uniform(15, 35)
                b += cv2.warpAffine(
                    item, np.float32([[1, 0, rng.normal(0, 16)], [0, 1, dy]]), (128, 128)
                ) * (1 - b)
            p0, p1 = ix[0], ix[-1]
            y0 = np.median(y[ix[:6]])
            y1 = np.median(y[ix[-6:]])
            jitter = rng.normal(0, rng.uniform(0.25, 2.8), (2, 2))
            fit = Align.make(np.array([[p0, y0], [p1 + 1, y1]]) + jitter)
            triplet = np.stack([fit.crop(g) for g in (a + b * (1 - a), a, b)])
            result.append(np.rint(triplet * 255).astype(np.uint8))
    return np.stack(result)


def fine(root, base, model, steps, batch, device, seed):
    cv2.setNumThreads(1)
    dev = torch.device(device)
    f = root / FOLDER
    seed_all(seed)
    path = f / (model + ".npz")
    start = monotonic()
    rng = np.random.default_rng(seed)
    z = crosses(root, positions("train"), rng, 16)
    zval = crosses(root, positions("val"), rng, 12)
    print(z.shape, zval.shape, monotonic() - start, flush=True)
    trainset = torch.as_tensor(z, dtype=torch.float32, device=dev) / 255.0
    tests = torch.as_tensor(zval, dtype=torch.float32, device=dev) / 255.0
    net = network(root, base, device=device).train()
    meta = read_json(f / (base + ".json"))
    pool = sample_background(root, dev)
    synt = [sample(96, dev, pool) for i in range(5)]
    fragments = [r.unbind(1) for r in tests.split(80)]
    opt = torch.optim.AdamW(net.parameters(), lr=0.00042, weight_decay=0.012, foreach=False)
    best = -1
    hist = []
    loss = 0.0

    def bench(i):
        nonlocal loss, best
        net.eval()
        a = evaluate(net, synt)
        b = evaluate(net, fragments)
        net.train()
        score = 0.38 * a["iou"] + 0.32 * b["iou"] + 0.30 * b["hidden"]
        row = dict(
            step=i,
            time=round(monotonic() - start, 2),
            loss=loss / max(1, i - (hist[-1]["step"] if hist else 0)),
            validation=a,
            real=b,
            score=score,
        )
        loss = 0.0
        hist.append(row)
        print(
            i,
            row["time"],
            score,
            *(a[k] for k in ("iou", "hidden")),
            *(b[k] for k in ("iou", "visible", "hidden", "drift", "weight")),
            flush=True,
        )
        if score > best:
            best = score
            np.savez_compressed(
                path, **{k: w.detach().cpu().numpy() for k, w in net.state_dict().items()}
            )

    bench(0)
    for i in range(steps):
        opt.param_groups[0]["lr"] = 0.00047 * (0.57 + 0.43 * np.cos(np.pi * i / steps))
        count = round(batch * 0.33)
        ids = torch.randint(len(z), (count,), device=dev)
        real = trainset.index_select(0, ids).unbind(1)
        x, a, b = [
            torch.cat([u, v]) for u, v in zip(sample(batch - count, dev, pool), real, strict=True)
        ]
        opt.zero_grad(set_to_none=True)
        value = teach(net(x), a, b)
        value.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.25)
        opt.step()
        pace(dev)
        loss += float(value.detach())
        if (i + 1) % 300 == 0 or i + 1 == steps:
            bench(i + 1)
    write(
        path.with_suffix(".json"),
        dict(
            model=model,
            base=meta["sha"],
            width=meta["width"],
            dilation=meta["dilation"],
            seed=seed,
            panels=PLATES["both"],
            synthetic=batch - count,
            archive=len(z),
            batch=batch,
            steps=steps,
            history=hist,
            sha=hash_of(path),
            picked=max(hist, key=lambda r: r["score"])["step"],
            plates=hash_of(root / "kana/ink.npy"),
        ),
    )


if __name__ == "__main__":
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--base", default="compact")
    ap.add_argument("--model", default="mixture")
    ap.add_argument("--steps", type=int, default=4800)
    ap.add_argument("--batch", type=int, default=96)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--seed", type=int, default=9845)
    fine(**vars(ap.parse_args()))
