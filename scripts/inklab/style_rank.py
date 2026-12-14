"""Rank real or generated letters by style among *unseen* font prototypes.

40 supervised faces in training. Same characters across candidate faces
within a batch prevent using character identity as a cue. The retrieval
gallery uses independent real kanji. A high score is neither necessary
nor sufficient for a readable or well-designed proof.
"""

import argparse
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from blocks import save_weights, seed_all
from print_data import indices, matrix, CHARS, coverage, REF
from sources import ROOT, FACES

TRAIN = FACES["content"] + FACES["train"]
GALLERY = FACES["test"] + FACES["final"] + FACES["content"]


def common(root, faces, text):
    mask = coverage(root, faces)[:, indices(text)].all(0)
    return "".join(t for t, m in zip(text, mask, strict=True) if m)


def images(root, face, chars):
    ids = indices(chars)
    a = []
    f = matrix(root, face)
    for i in range(0, len(ids), 160):
        v = f[ids[i : i + 160], ..., 0]
        q = v.reshape(-1, 64, 2, 64, 2).mean((2, 4), dtype="float32")
        a.append(q.round().astype("uint8"))
    return np.concatenate(a)


class Reader(nn.Module):
    def __init__(self):
        super().__init__()
        blocks = []
        m = 1
        for n, s in [(20, 1), (24, 2), (40, 1), (48, 2), (64, 1), (80, 2)]:
            blocks.extend([nn.Conv2d(m, n, 3, s, 1, bias=False), nn.BatchNorm2d(n), nn.SiLU()])
            m = n
        self.trunk = nn.Sequential(*blocks)
        self.norm = nn.LayerNorm(160)
        self.head = nn.Linear(160, 96)
        self.centers = nn.Parameter(torch.randn(len(TRAIN), 96) * 0.14)

    def forward(self, x):
        h = self.trunk(x)
        c = h.mean((2, 3))
        s = (h.square().mean((2, 3)) - c.square()).clamp_min(1.0e-5).sqrt()
        q = self.head(self.norm(torch.cat([c, s], -1)))
        return F.normalize(q, dim=-1)


def cost(net, images, which, letters):
    a = (
        images[torch.as_tensor(which)[:, None], torch.as_tensor(letters)[None]]
        .flatten(0, 1)
        .float()
        .unsqueeze(1)
        / 255.0
    )
    # Do not use string metadata, weights, glyph IDs or stroke labels.
    dy, dx = torch.randint(-2, 3, (2,)).tolist()
    a = a.roll((dy, dx), (2, 3))
    delta = torch.rand(len(a), 1, 1, 1) * 0.18 - 0.09
    a = (
        a
        + (F.max_pool2d(a, 3, 1, 1) - a) * delta.relu()
        + (-F.max_pool2d(-a, 3, 1, 1) - a) * (-delta).relu()
    )
    codes = net(a.contiguous(memory_format=torch.channels_last))
    y = torch.tensor(which).repeat_interleave(len(letters))
    cls = F.cross_entropy((codes @ F.normalize(net.centers).T) * 18.0, y, label_smoothing=0.025)
    score = codes @ codes.T
    diag = torch.eye(len(a), dtype=torch.bool)
    same = y[:, None].eq(y[None]) & ~diag
    logp = F.log_softmax((score * 13.0).masked_fill(diag, -999.0), dim=1)
    return cls - 0.4 * logp[same].mean()


@torch.inference_mode()
def features(net, im):
    parts = []
    for j in range(0, len(im), 48):
        x = torch.tensor(im[j : j + 48], dtype=torch.float32).unsqueeze(1) / 255.0
        if x.shape[-1] != 64:
            x = F.avg_pool2d(x, 2).mul(255).round() / 255.0
        parts.append(net(x.contiguous(memory_format=torch.channels_last)).cpu().numpy())
    return np.concatenate(parts)


def unit(u):
    return u / np.maximum(np.linalg.norm(u, axis=-1, keepdims=True), 1.0e-7)


def prototypes(net, root, names, text):
    return unit(np.stack([features(net, images(root, f, text)).mean(0) for f in names]))


def validate(net, root):
    names = FACES["val"]
    q = common(root, names, CHARS["val"])
    letters = "".join(q[i] for i in np.linspace(0, len(q) - 1, 96, dtype=int))
    c = prototypes(net, root, names, REF)
    x = np.stack([features(net, images(root, name, letters)) for name in names])
    return float(np.mean((x @ c.T).argmax(2) == np.arange(len(names))[:, None]))


def train(root, steps, resume, seed):
    seed_all(seed)
    rng = np.random.default_rng(seed)
    folder = root / "style-rank"
    folder.mkdir(exist_ok=True)
    net = Reader().to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=0.002, weight_decay=0.035)
    text = common(root, TRAIN, CHARS["train"])
    data = torch.from_numpy(np.stack([images(root, name, text) for name in TRAIN]))
    cfg = dict(
        faces=TRAIN,
        seed=seed,
        steps=steps,
        common=len(text),
        batch=[10, 4],
        parameters=sum(v.numel() for v in net.parameters()),
    )
    state = folder / "state.pt"
    config = folder / "config.json"
    tic = time.monotonic()
    initial = 0
    best = -1.0
    if state.exists() and resume:
        assert cfg == json.loads(config.read_text())
        pack = torch.load(state, weights_only=False, map_location="cpu")
        net.load_state_dict(pack["model"])
        opt.load_state_dict(pack["optimizer"])
        rng.bit_generator.state = pack["seed"]
        torch.random.set_rng_state(pack["random"])
        initial = pack["step"]
        best = pack["best"]
    config.write_text(json.dumps(cfg, indent=1) + "\n")
    print(cfg["common"], initial, best, flush=True)
    total = []
    for step in range(initial + 1, steps + 1):
        opt.param_groups[0]["lr"] = (
            0.002 * min(1.0, step / 180) * (0.09 + 0.455 * (1.0 + np.cos(step * np.pi / steps)))
        )
        loss = cost(
            net,
            data,
            rng.choice(len(TRAIN), size=10, replace=False),
            rng.choice(len(text), size=4, replace=False),
        )
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        total.append(float(loss.detach()))
        if step % 100 == 0:
            print(
                step, round(float(np.mean(total)), 4), round(time.monotonic() - tic, 2), flush=True
            )
            total = []
        if step % 400 == 0 or step == steps:
            score = validate(net.eval(), root)
            net.train()
            print("validation", score, flush=True)
            if score > best:
                best = score
                save_weights(net, folder)
                (folder / "best.json").write_text(
                    json.dumps(dict(validation=score, step=step)) + "\n"
                )
            torch.save(
                dict(
                    step=step,
                    model=net.state_dict(),
                    optimizer=opt.state_dict(),
                    seed=rng.bit_generator.state,
                    random=torch.random.get_rng_state(),
                    best=best,
                ),
                folder / "pending.pt",
            )
            (folder / "pending.pt").replace(state)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--steps", type=int, default=4000)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--seed", type=int, default=1412)
    train(**vars(p.parse_args()))
