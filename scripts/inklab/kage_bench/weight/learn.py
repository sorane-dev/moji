"""Fit stroke-conditional changes, including a global control with the same loss.

The Jacobian maps a signed pressure change to visible changes in local ink
coverage after recomposition. Targets encode the *difference across weights*
of a printed family relative to its own regular. No distance from a target
glyph is minimized. A single static head is a stronger baseline than scaling
all line widths by an arbitrary constant.
"""

from argparse import ArgumentParser
import json
import numpy as np
import torch
from torch import nn
from safetensors.torch import save_file, load_file

from sources import hash_of
from blocks import seed_all
import cool
from .teacher import TEXT, CHARS, HOME

# Signed relative deviations for L / M. Limit each head independently.
LO = np.array([[-0.32, -0.22, -0.17, -0.14, -0.34], [0.02, 0.006, -0.07, -0.14, -0.25]], np.float32)
HI = np.array([[-0.02, -0.006, 0.07, 0.14, 0.25], [0.39, 0.27, 0.21, 0.14, 0.38]], np.float32)
PRIOR = np.array([[-0.18, -0.065, -0.045, 0.0, -0.015], [0.23, 0.094, 0.06, 0.0, 0.02]], np.float32)


def load():
    meta = json.loads((HOME / "influence.json").read_text())
    info = json.loads((HOME / "letters.json").read_text())
    assert info["text"] == TEXT and (meta["channels"], meta["features"], meta["grid"]) == (
        5,
        54,
        12,
    )
    raw = np.memmap(HOME / "influence.f32", dtype="<f4", mode="r")
    teacher = np.load(HOME / "teacher.npy").reshape(-1, 3, 144)
    cursor = 0
    for ch, n, triplet in zip(TEXT, meta["counts"], teacher, strict=True):
        if not n:
            continue

        def take(k):
            nonlocal cursor
            cursor += k
            return raw[cursor - k : cursor]

        x = take(n * 54).reshape(n, 54)
        ink = take(144)
        influence = take(144 * 5 * n).reshape(n * 5, 144)
        yield ch, x, ink, influence, triplet
    assert cursor == raw.size


def pools():
    x = np.arange(12)
    kernels = []
    for size, width in ((1, None), (3, 2.2), (6, 1.25)):
        for j in range(size):
            for i in range(size):
                if not width:
                    kernel = np.ones((12, 12))
                else:

                    def smooth(k):
                        return np.exp(-0.5 * ((x + 0.5 - (k + 0.5) * 12 / size) / width) ** 2)

                    kernel = np.outer(smooth(j), smooth(i))
                kernels.append((kernel / kernel.sum()).ravel())
    return np.stack(kernels).T.astype(np.float32)


def prepare():
    k = pools()
    a = []
    b = []
    for ch, x, ink, j, r in load():
        if ch not in CHARS["train"] and ch not in CHARS["val"]:
            continue
        q = r @ k
        z = ink @ k
        f = np.full(46, 0.09, np.float32)
        f[0] = 0.0
        target = (q[[0, 2]] - q[1:2]) / (q[1:2] + f)
        sens = (j @ k) / (z + f)[None, :]
        (a if ch in CHARS["train"] else b).append((x, target, sens))
    inputs = np.concatenate([t[0] for t in a])
    mean = inputs.mean(0, dtype=np.float64).astype(np.float32)
    scale = inputs.std(0, dtype=np.float64).clip(0.12).astype(np.float32)
    count = max(len(t[0]) for t in a + b)

    def pad(rows):
        x = np.zeros((len(rows), count, 54), np.float32)
        j = np.zeros((len(rows), count * 5, 46), np.float32)
        for i, (f, _, s) in enumerate(rows):
            x[i, : len(f)] = (f - mean) / scale
            j[i, : len(s)] = s
        return x, np.stack([t[1] for t in rows]), j

    return pad(a), pad(b), mean, scale


class Model(nn.Module):
    def __init__(self, constant=False):
        super().__init__()
        self.constant = constant
        self.register_buffer("lo", torch.from_numpy(LO))
        self.register_buffer("span", torch.from_numpy(HI - LO))
        bias = np.log((PRIOR - LO) / (HI - PRIOR))
        self.bias = nn.Parameter(torch.from_numpy(bias))
        if not constant:
            self.net = nn.Sequential(
                nn.Linear(54, 40), nn.SiLU(), nn.Linear(40, 24), nn.SiLU(), nn.Linear(24, 10)
            )
            nn.init.zeros_(self.net[-1].bias)
            nn.init.uniform_(self.net[-1].weight, -0.005, 0.005)

    def predict(self, x):
        if self.constant:
            logit = self.bias.expand(*x.shape[:-1], 2, 5)
        else:
            logit = self.bias + self.net(x).unflatten(-1, (2, 5))
        return self.lo + self.span * torch.sigmoid(logit)

    def forward(self, x, y, j):
        out = self.predict(x)
        movement = out.transpose(1, 2).flatten(-2)
        diff = 100 * (movement @ j - y)
        absd = diff.abs()
        return (
            out,
            diff,
            torch.stack([absd[:, :, 0].mean(), absd[:, :, 1:10].mean(), absd[:, :, 10:].mean()]),
        )


def score(diff):
    d = torch.sqrt(diff**2 + 1.0) - 1.0
    parts = [d[:, :, 0].mean(), d[:, :, 1:10].mean(), d[:, :, 10:].mean()]
    return parts[0] + 0.65 * parts[1] + 0.35 * parts[2]


def train(a, b, name, device, steps, check=False):
    static = name == "global"
    seed_all(220216)
    net = Model(static).to(device)
    path = HOME / (name + ".safetensors")
    if check:
        net.load_state_dict(load_file(path))
    opt = torch.optim.AdamW(net.parameters(), lr=0.05 if static else 0.002, weight_decay=0.006)
    target = torch.as_tensor(PRIOR, device=device)
    best = 1e9
    log = []

    def validation():
        net.eval()
        with torch.no_grad():
            diffs = []
            for start in range(0, len(b[0]), 96):
                _, diff, _ = net(*(v[start : start + 96] for v in b))
                diffs.append(diff)
                cool.pace(device)
            diff = torch.cat(diffs)
            q = float(score(diff))
            m = diff.abs().mean((0, 1))
            err = [float(m[0]), float(m[1:10].mean()), float(m[10:].mean())]
            cool.pace(device)
            return q, err

    if not check:
        rng = np.random.default_rng(3194)
        for step in range(1, steps + 1):
            net.train()
            keys = torch.from_numpy(rng.integers(0, len(a[0]), size=96, dtype=np.int64)).to(device)
            opt.zero_grad(set_to_none=True)
            pred, diff, _ = net(*(v.index_select(0, keys) for v in a))
            loss = score(diff) + 1.7 * ((pred - target) ** 2).mean()
            loss.backward()
            opt.step()
            cool.pace(device)
            if step % 100 == 0 or step == steps:
                q, err = validation()
                log.append(dict(step=step, validation=q, err=err))
                if q < best:
                    best = q
                    save_file({k: v.cpu().contiguous() for k, v in net.state_dict().items()}, path)
                if step % 400 == 0 or step == steps:
                    print(name, step, q, err, flush=True)
            if step == round(0.75 * steps):
                for block in opt.param_groups:
                    block["lr"] *= 0.25
        (HOME / (name + "-log.json")).write_text(json.dumps(log, indent=1) + "\n")
        net.load_state_dict(load_file(path))
    q, err = validation()
    ref = min(json.loads((HOME / (name + "-log.json")).read_text()), key=lambda v: v["validation"])
    assert abs(q - ref["validation"]) < 0.0001, (q, ref)
    print(name, "best", ref)
    return {k: v.detach().cpu().numpy().tolist() for k, v in net.state_dict().items()}


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--device", default="cuda")
    p.add_argument("--check", action="store_true")
    o = p.parse_args()
    a, b, mean, scale = prepare()
    print("prepared", a[0].shape, b[0].shape, flush=True)
    model = {
        "format": 1,
        "mean": mean.tolist(),
        "scale": scale.tolist(),
        "teacher": json.loads((HOME / "letters.json").read_text())["sha"],
        "train": len(a[0]),
        "val": len(b[0]),
        "influence": hash_of(HOME / "influence.f32"),
    }
    args = [[torch.from_numpy(q).to(o.device) for q in z] for z in (a, b)]
    for name, it in [("global", 800), ("stroke", 2800)]:
        data = train(*args, name, o.device, it, o.check)
        model[name] = {
            "low": data["lo"],
            "span": data["span"],
            "bias": data["bias"],
            "layers": [
                dict(weight=data[f"net.{i}.weight"], bias=data[f"net.{i}.bias"])
                for i in ([0, 2, 4] if name == "stroke" else [])
            ],
        }
    path = HOME / "model.json"
    if o.check:
        assert json.loads(path.read_text()) == model
    else:
        path.write_text(json.dumps(model, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
