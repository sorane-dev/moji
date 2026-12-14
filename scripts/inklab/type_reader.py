"""Independent, local-feature check on Mincho and Gothic letter appearance.

Separate training families, no support glyphs, no kana, no examples from
the evaluation faces. The 16x16-ish receptive field and average pooling
let a script-level result be audited on many letters, not a font name.
"""

import argparse
import json
from pathlib import Path
import time
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from blocks import seed_all, load_weights, save_weights
from print_data import CHARS, indices, matrix
from sources import ROOT, FACES

POS = ("NotoSerifCJK", "ShipporiMincho", "ZenOldMincho", "KaiseiHarunoUmi")
NEG = ("NotoSansCJK", "MPLUS1p", "ZenKakuGothicNew", "ZenMaruGothic", "KiwiMaru")
TEST = [
    "BIZUDGothic-Regular",
    "BIZUDGothic-Bold",
    "BIZUDMincho-Regular",
    "BIZUDMincho-Bold",
    "ipaexg",
    "ipaexm",
]
EXPECTED = [0, 0, 1, 1, 0, 1]


def training(root):
    characters = indices(CHARS["train"])
    groups = []
    names = {}
    for choice, label in [(NEG, "sans"), (POS, "serif")]:
        used = [k for k in FACES["content"] + FACES["train"] if k.startswith(choice)]
        assert not set(used) & set(TEST)
        print(label, used, flush=True)
        names[label] = used
        items = []
        for name in used:
            target = matrix(root, name)
            for j in range(0, len(characters), 128):
                v = target[characters[j : j + 128], ..., 0]
                v = (
                    v.reshape(-1, 64, 2, 64, 2)
                    .mean((2, 4), dtype="float32")
                    .round()
                    .astype("uint8")
                )
                items.append(v[v.any((1, 2))])
        combined = np.concatenate(items)
        amount = np.round(combined.mean((1, 2)) / 255.0 * 33).astype(int).clip(2, 21)
        groups.append((torch.from_numpy(combined), amount))
    # Draw matched amounts of ink with each class so that black coverage
    # alone gives no class information within a batch.
    selected = []
    weights = []
    for h in range(2, 22):
        a, b = [np.flatnonzero(g[1] == h) for g in groups]
        size = min(len(a), len(b))
        if size < 45:
            continue
        selected.append((a, b))
        weights.append(size)
    return [a[0] for a in groups], selected, np.array(weights) / sum(weights), names


class LocalReader(nn.Module):
    def __init__(self):
        super().__init__()
        layers = []
        inp = 1
        for out, s in [(16, 1), (24, 2), (32, 1), (40, 2), (48, 1)]:
            layers.extend(
                [nn.Conv2d(inp, out, 3, s, 1, bias=False), nn.BatchNorm2d(out), nn.SiLU()]
            )
            inp = out
        self.net = nn.Sequential(*layers, nn.Conv2d(inp, 1, 1))

    def forward(self, image):
        return self.net(image).mean((1, 2, 3))


def open_reader(root, stress=False):
    return load_weights(
        LocalReader(),
        root / ("terminals-stress" if stress else "terminals") / "model.safetensors",
        "cpu",
    )


@torch.inference_mode()
def measure(net, im):
    results = []
    for j in range(0, len(im), 48):
        x = torch.tensor(im[j : j + 48], dtype=torch.float32)[:, None] / 255.0
        if x.shape[-1] != 64:
            x = F.interpolate(x, size=64, mode="area")
        results.append(net(x).sigmoid().cpu().numpy())
    return np.concatenate(results)


def conventional(root, net):
    result = {}
    for name, label in zip(TEST, EXPECTED, strict=True):
        v = matrix(root, name)[indices(CHARS["test"]), ..., 0]
        values = measure(net, v)
        result[name] = dict(
            positive=float(values.mean()),
            accuracy=float(((values >= 0.5) == bool(label)).mean()),
            n=len(v),
        )
        print(name, result[name], flush=True)
    return result


def fit(a):
    seed_all(a.seed)
    rng = np.random.default_rng(a.seed)
    folder = a.root / ("terminals-stress" if a.stress else "terminals")
    folder.mkdir(exist_ok=True)
    steps = a.steps
    net = LocalReader().to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0022, weight_decay=0.03)
    tic = time.monotonic()
    data, bands, coefficients, names = training(a.root)
    initial = 0
    if a.resume and (folder / "state.pt").exists():
        ckpt = torch.load(folder / "state.pt", map_location="cpu", weights_only=False)
        initial = ckpt["k"]
        net.load_state_dict(ckpt["model"])
        opt.load_state_dict(ckpt["opt"])
        torch.random.set_rng_state(ckpt["rng"])
        rng.bit_generator.state = ckpt["draws"]
    scores = []
    for k in range(initial + 1, steps + 1):
        opt.param_groups[0]["lr"] = 0.0022 * (0.16 + 0.42 * (1.0 + np.cos(np.pi * k / steps)))
        levels = rng.choice(len(bands), size=a.batch // 2, p=coefficients)
        items = []
        for j, all_images in enumerate(data):
            selected = [rows[j][rng.integers(len(rows[j]))] for rows in (bands[t] for t in levels)]
            items.append(all_images[selected])
        x = torch.cat(items, 0).float()[:, None] / 255.0
        n = len(x)
        # Random mild erosion / dilation and rotations by mirroring both axes.
        shift = torch.rand(n, 1, 1, 1) * 0.44 - 0.22
        wide = F.max_pool2d(x, 3, 1, 1)
        fine = -F.max_pool2d(-x, 3, 1, 1)
        x = x + (wide - x) * shift.relu() + (fine - x) * (-shift).relu()
        if a.stress:
            # Intervene on stem contrast for both groups, independently from labels.
            # A dilation along y widens horizontals and vice versa. Retain
            # unmodified examples so clean sources are still in-distribution.
            u = torch.rand(n, 1, 1, 1)
            effect = torch.rand(n, 1, 1, 1) * 1.5
            for axis, pad, active in [
                ((3, 1), (1, 0), u < 0.48),
                ((1, 3), (0, 1), (u >= 0.48) & (u < 0.76)),
            ]:
                for j in (0, 1):
                    x = x + (F.max_pool2d(x, axis, 1, pad) - x) * active * (effect - j).clip(
                        0.0, 1.0
                    )
        x = torch.where(torch.rand(n, 1, 1, 1) < 0.5, x.flip(3), x)
        x = torch.where(torch.rand(n, 1, 1, 1) < 0.5, x.flip(2), x)
        y = torch.arange(n) >= n // 2
        pred = net(x.contiguous(memory_format=torch.channels_last))
        loss = F.binary_cross_entropy_with_logits(pred, 0.025 + 0.95 * y.float())
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        scores.append(float(((pred > 0) == y).float().mean()))
        if k % 100 == 0:
            print(k, round(float(np.mean(scores)), 4), round(time.monotonic() - tic, 1), flush=True)
            scores = []
        if k % 400 == 0:
            torch.save(
                dict(
                    model=net.state_dict(),
                    k=k,
                    opt=opt.state_dict(),
                    rng=torch.random.get_rng_state(),
                    draws=rng.bit_generator.state,
                ),
                folder / "writing.pt",
            )
            (folder / "writing.pt").replace(folder / "state.pt")
    save_weights(net, folder)
    results = conventional(a.root, net.eval())
    (folder / "reader.json").write_text(
        json.dumps(
            dict(
                families=names,
                steps=steps,
                seed=a.seed,
                batch=a.batch,
                true_faces=results,
                stress=a.stress,
                params=sum(p.numel() for p in net.parameters()),
            ),
            indent=1,
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--seed", type=int, default=1414)
    p.add_argument("--steps", type=int, default=2000)
    p.add_argument("--batch", type=int, default=40)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--stress", action="store_true")
    fit(p.parse_args())
