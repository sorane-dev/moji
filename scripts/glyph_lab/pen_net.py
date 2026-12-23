"""Learn the class and control points of one absent KAGE stroke.

The class vocabulary is built from training strokes independently for every
fold. A spatial likelihood and local offset predict each endpoint and curve
control; the first and last are shared across classes. A missing/incorrect cue
can abstain. Model selection uses only predicted cues for calibration glyphs.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from metrics import save_json
from pen_data import FOLDS, GRID, SIDE, folder, read_fit
from phase import record
from prepare import digest
from torch import nn
from torch.nn import functional as F

SEED = 813147
BS = 64
STEPS = 18
STRIDE = 4
N = SIDE // STRIDE


def layer(c, d, s=1):
    return nn.Sequential(
        nn.Conv2d(c, d, 3, stride=s, padding=1, bias=False),
        nn.BatchNorm2d(d),
        nn.SiLU(),
    )


class Skip(nn.Module):
    def __init__(self, d):
        super().__init__()
        self.layers = nn.Sequential(
            layer(d, d), nn.Conv2d(d, d, 3, padding=1, bias=False), nn.BatchNorm2d(d)
        )

    def forward(self, x):
        return F.silu(x + self.layers(x))


class PenNet(nn.Module):
    def __init__(self, count):
        super().__init__()
        if count < 1:
            raise ValueError("empty pen vocabulary")
        self.stem = nn.Sequential(
            layer(7, 24, 2),
            layer(24, 24),
            layer(24, 40, 2),
            Skip(40),
            Skip(40),
            Skip(40),
        )
        self.map = nn.Sequential(layer(40, 32), nn.Conv2d(32, 12, 1))
        self.readout = nn.Sequential(
            layer(40, 64, 2),
            layer(64, 64, 2),
            nn.Flatten(),
            nn.Linear(64 * 9, 128),
            nn.SiLU(),
            nn.Dropout(0.1),
            nn.Linear(128, count + 1),
        )
        axis = (torch.arange(N) + 0.5) * 2 / N - 1
        self.register_buffer(
            "grid",
            torch.stack(torch.meshgrid(axis, axis, indexing="xy"), -1).reshape(
                1, 1, N * N, 2
            ),
        )

    def forward(self, x, side):
        ink = x[:, 3:4]
        cue = ink / ink.amax((2, 3), keepdim=True).clamp_min(0.20)
        frame = (side[:, None, None, None] / 64 - 1).expand_as(ink)
        v = torch.cat([x[:, :3] - 0.5, cue, x[:, 1:3] - x[:, 0:1], frame], 1)
        h = self.stem(v)
        cls = self.readout(h)
        maps = self.map(h).reshape(len(x), 4, 3, N * N)
        logits = maps[:, :, 0]
        q = logits.softmax(2)
        centers = self.grid + maps[:, :, 1:].transpose(2, 3).tanh() * (2 / N)
        points = (q[:, :, :, None] * centers).sum(2)
        return cls, points, logits


def normalize(coords, box):
    return 2 * (coords * (GRID / 200) - box[:, None, :2]) / box[:, None, 2:3]


def recover(points, box):
    return (points * box[:, None, 2:3] * 0.5 + box[:, None, :2]) * (200 / GRID)


def batch(data, part):
    images = torch.from_numpy(data[part + "_images"])
    boxes = torch.from_numpy(data[part + "_boxes"])
    prefix = "fit" if part == "teacher" else part
    expected = torch.from_numpy(data[prefix + "_label"]).long()
    coords = torch.from_numpy(data[prefix + "_points"])
    points = normalize(coords, boxes)
    valid = (points.abs().amax((1, 2)) < 1.08) & (boxes[:, 3] >= 0.18) & (expected >= 0)
    return images, boxes, expected, points, valid


def loss(model, items, indices):
    x, boxes, tags, points, ok = (a[indices] for a in items)
    x = x.float() / 255
    # A small frame jitter is independent of script class and endpoint codes.
    delta = torch.randint(-3, 4, (2,)).tolist()
    x = x.roll(shifts=delta, dims=(2, 3))
    for dim, amount in enumerate(delta):
        if amount:
            where = slice(0, amount) if amount > 0 else slice(amount, None)
            x.narrow(dim + 2, where.indices(SIDE)[0], abs(amount)).zero_()
    points = points + points.new_tensor(delta[::-1]) * (2 / SIDE)
    x[:, 3:4] = F.avg_pool2d(x[:, 3:4], 3, stride=1, padding=1) * 0.4 + x[:, 3:4] * 0.6
    cls, p, heat = model(x, boxes[:, 2])
    full = torch.where(ok, tags, cls.shape[1] - 1)
    category = F.cross_entropy(cls, full, label_smoothing=0.01)
    distance = ((model.grid - points[:, :, None, :]) * (N / 2)).square().sum(-1)
    expected = F.softmax(-1.8 * distance, 2)
    location = -(expected * F.log_softmax(heat, 2)).sum(2)
    raw = F.smooth_l1_loss(p, points, beta=0.06, reduction="none").sum(-1)
    weights = ok[:, None] * p.new_tensor((1.0, 0.6, 0.6, 1.0))
    geometry = ((raw * 7 + 0.46 * location) * weights).sum() / weights.sum().clamp_min(
        1
    )
    return 0.7 * category + geometry


@torch.inference_mode()
def forward(model, images, boxes):
    model.eval()
    if len(images) != len(boxes) or not len(images):
        raise ValueError("empty or unpaired pen inputs")
    results = []
    for i in range(0, len(images), BS):
        sl = slice(i, i + BS)
        x = torch.as_tensor(images[sl]).float() / 255
        bounds = torch.as_tensor(boxes[sl])
        cls, y, _ = model(x, bounds[:, 2])
        results.append((cls.softmax(1).numpy(), recover(y, bounds).numpy()))
    return tuple(np.concatenate(t) for t in zip(*results, strict=True))


def validate(net, data, valid):
    x, box, tags, _target, ok = valid
    prob, points = forward(net, x, box)
    labels = prob.argmax(1)
    err = np.linalg.norm(points - data["validation_points"], axis=2).mean(1)
    eligible = ok.numpy()
    represented = labels == tags.numpy()
    if eligible.sum() < 10:
        raise ValueError("too few calibration strokes")
    top = np.argsort(-prob, axis=1)[:, :5]
    exact = eligible & represented
    near = eligible & (err < 4)
    utility = eligible * (0.35 * represented + 0.65) * np.exp(-err / 4)
    return {
        "valid": int(eligible.sum()),
        "count": len(x),
        "top": int(exact.sum()),
        "top5": int(((top == tags.numpy()[:, None]).any(1) & eligible).sum()),
        "near": int(near.sum()),
        "both": int((exact & near).sum()),
        "median": float(np.median(err[eligible])),
        "grade": float(utility.mean()),
    }


def train(root, fold, epochs=STEPS):
    start = monotonic()
    seed = SEED + fold
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    labels, data = read_fit(root, fold)
    base = folder(root, fold)
    prior = batch(data, "teacher")
    real = batch(data, "fit")
    valid = batch(data, "validation")
    n = len(real[0])
    print(fold, n, int(prior[-1].sum()), int(real[-1].sum()), len(labels), flush=True)
    net = PenNet(len(labels)).to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0022, weight_decay=0.007)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.00012)
    history = []
    for e in range(epochs):
        net.train()
        perm = rng.permutation(n)
        total = 0.0
        seen = 0
        for i in range(0, n, BS):
            idx = perm[i : i + BS]
            opt.zero_grad(set_to_none=True)
            examples = prior if rng.random() < (0.44 if e < 4 else 0.18) else real
            value = loss(net, examples, idx)
            value.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 3.0, error_if_nonfinite=True
            )
            opt.step()
            total += float(value.detach()) * len(idx)
            seen += len(idx)
        schedule.step()
        stats = validate(net, data, valid)
        if not history or stats["grade"] > max(r["grade"] for r in history):
            record(base / "model.npz", net)
        history.append({"epoch": e + 1, "loss": total / seen, **stats})
        print(
            fold,
            e + 1,
            round(monotonic() - start, 1),
            round(total / seen, 4),
            stats,
            flush=True,
        )
    save_json(
        base / "model.json",
        {
            "data": digest(base / "data.json"),
            "seed": seed,
            "model": digest(base / "model.npz"),
            "history": history,
            "chosen": max(history, key=lambda r: r["grade"])["epoch"],
        },
    )


def load(root, fold):
    base = folder(root, fold)
    desc = read(base / "model.json")
    if (
        desc["data"] != digest(base / "data.json")
        or desc["seed"] != SEED + fold
        or desc["model"] != digest(base / "model.npz")
        or desc["chosen"] != max(desc["history"], key=lambda r: r["grade"])["epoch"]
    ):
        raise ValueError("stale pen estimator")
    labels = np.asarray(read(base / "data.json")["labels"])
    net = PenNet(len(labels))
    with np.load(base / "model.npz", allow_pickle=False) as source:
        net.load_state_dict({k: torch.from_numpy(x) for k, x in source.items()})
    return labels, net.to(memory_format=torch.channels_last).eval()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument(
        "--folds", type=int, nargs="+", choices=range(FOLDS), default=range(FOLDS)
    )
    p.add_argument("--epochs", type=int, default=STEPS)
    args = p.parse_args()
    torch.set_num_threads(1)
    for fold in args.folds:
        train(args.root, fold, args.epochs)
