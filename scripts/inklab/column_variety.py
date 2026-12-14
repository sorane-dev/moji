"""Separate a preference for legibility from imitation of manuscript diversity."""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from column_clarity import CHOICES, table
from column_plan import platform
from columns import open_split
from metrics import interval
from score_kuzu import nearest
from sources import ROOT


@torch.inference_mode()
def likelihood(net, bias, y, tags, method):
    # Conditional on the character text, the actual sampled preceding
    # variables and this glyph's *requested* outgoing connection. No
    # future variables or images are supplied to the predictor.
    weight, temp, _ = CHOICES.get(method, (0.0, 1.0, False))
    z = torch.as_tensor(y, dtype=torch.long)
    t = torch.as_tensor(tags, dtype=torch.long)
    b = torch.zeros(len(z), dtype=torch.long)
    logit = net(z, b, t)[1]
    p = ((logit + weight * bias[z]) / temp).softmax(-1)
    prob = logit.softmax(-1)
    entropy = -(p * torch.log2(p.clamp_min(1.0e-9))).sum(-1)
    kl = (p * torch.log2(p.clamp_min(1.0e-9) / prob.clamp_min(1.0e-9))).sum(-1)
    alternate = 1.0 - (p * p).sum(-1)
    clarity = bias[z, t[:, :, 1]]
    return {
        k: v.numpy()
        for k, v in dict(bits=entropy, divergence=kl, alternate=alternate, clarity=clarity).items()
    }


def neighbors(y, all_ink, train):
    # A separate memorization check on *printed* regions. Search all
    # 179,084 training cells, including cells omitted from planning fits.
    answers = {k: np.zeros(y.size, np.float32) for k in all_ink}
    for label in np.unique(y):
        ids = np.flatnonzero(y.ravel() == label)
        base = train["x"][train["y"] == label]
        if not len(base):
            raise ValueError("unobserved label")
        for k, x in all_ink.items():
            v = x.reshape(-1, 64, 64)[ids]
            for j in range(0, len(ids), 48):
                section = slice(j, j + 48)
                answers[k][ids[section]] = nearest(v[section], base)[0]
    return {k: t.reshape(y.shape) for k, t in answers.items()}


def run(root, methods, folder, split, lengths, skip_ink):
    d = folder or root / ("column-" + split)
    net = platform(root)
    bias, _ = table(root)
    if not skip_ink:
        training = open_split(root, "train")
        valid = open_split(root, split)
    out = {}
    for n in lengths:
        with np.load(d / f"{n}-input.npz") as f:
            y = f["y"]
            pos = f["pos"]
            page = f["id"][:, 0, 0]
        raw = {}
        ink = {}

        def report(v):
            _, ix = np.unique(page, return_inverse=True)
            per_page = np.bincount(ix.ravel(), weights=v.mean(1)) / np.bincount(ix.ravel())
            return dict(
                mean=float(v.mean()), per_page=float(per_page.mean()), ci_pages=interval(per_page)
            )

        for key in methods:
            tags = np.load(d / f"{n}-{key}-tags.npy")
            stats = likelihood(net, bias, y, tags, key)
            raw[key] = dict(
                **{k: report(x) for k, x in stats.items()},
                effective=2.0 ** float(stats["bits"].mean()),
                used=len(set(zip(y.ravel(), tags[:, :, 1].ravel()))),
                requested=float(tags[:, :-1, 0].mean()),
            )
            print(
                n,
                key,
                "effective",
                round(raw[key]["effective"], 3),
                "alternatives",
                round(stats["alternate"].mean(), 3),
                "form codes",
                raw[key]["used"],
                flush=True,
            )
            if not skip_ink:
                with np.load(d / f"{n}-{key}.npz") as f:
                    ink[key] = f["ink"]
        if not skip_ink:
            ink["real"] = valid["x"][pos]
            raw["real"] = {}
            check = neighbors(y, ink, training)
            for k, v in check.items():
                dup = int((v == 1).sum())
                raw[k].update(neighbor=report(v), identical=dup)
                print(n, k, "training neighbors", round(float(v.mean()), 4), dup, flush=True)
        out[n] = raw
    file = d / ("variety-plan.json" if skip_ink else "variety.json")
    file.write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--folder", type=Path)
    p.add_argument(
        "--methods", nargs="+", default=["strong", "common", "clear", "distinct", "lucid"]
    )
    p.add_argument("--lengths", type=int, nargs="+", default=[4, 8])
    p.add_argument("--split", choices=["test", "val"], default="test")
    p.add_argument("--skip-ink", action="store_true")
    run(**vars(p.parse_args()))
