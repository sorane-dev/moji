"""A local contour refiner, supervised on unused training characters.

The input is a 128px Mincho raster and a frozen Gothic prediction at the
same size. The output is a 256px coverage mask. A local critic only sees
target-family training patches, to discourage blurry terminals. It is never
used for selection or inference. Checkpoints are plain NumPy arrays.
"""

import argparse
import copy
import math
import time
from pathlib import Path

import numpy as np
import torch
from comparison import read
from highres import images
from metrics import save_json
from prepare import digest, split
from torch import nn
from torch.nn import functional as F
from torch.nn.utils.parametrizations import spectral_norm

STEPS = (1500, 4000, 8000)


class Block(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers = nn.Sequential(
            nn.Conv2d(32, 32, 3, padding=1),
            nn.LeakyReLU(0.1),
            nn.Conv2d(32, 32, 3, padding=1),
        )

    def forward(self, x):
        return x + 0.25 * self.layers(x)


class Finisher(nn.Module):
    def __init__(self, native=False):
        super().__init__()
        self.net = nn.Sequential(
            nn.PixelUnshuffle(2),
            nn.Conv2d(20 if native else 8, 32, 3, padding=1),
            nn.LeakyReLU(0.1),
            *[Block() for _ in range(4)],
            nn.Conv2d(32, 16, 3, padding=1),
            nn.PixelShuffle(4),
        )

    def forward(self, x):
        base = F.interpolate(
            x[:, -1:], scale_factor=2, mode="bilinear", align_corners=False
        )
        return torch.sigmoid(self.net(x - 0.5) + 4.0 * (base - 0.5))


def critic():
    def layer(a, b, stride=1):
        return spectral_norm(nn.Conv2d(a, b, 3, stride, padding=1))

    return nn.Sequential(
        nn.AvgPool2d(2),
        nn.PixelUnshuffle(2),
        layer(4, 24),
        nn.LeakyReLU(0.2),
        layer(24, 32, 2),
        nn.LeakyReLU(0.2),
        layer(32, 48),
        nn.LeakyReLU(0.2),
        layer(48, 1),
    )


def channels(src, prior):
    n, h, w = prior.shape
    if src.shape == prior.shape:
        return np.stack((src, prior), axis=3)
    if src.shape != (n, h * 2, w * 2):
        raise ValueError("expected a native or twofold source")
    cell = src.reshape(n, h, 2, w, 2).transpose(0, 1, 3, 2, 4).reshape(n, h, w, 4)
    return np.concatenate([cell, prior[:, :, :, None]], axis=3)


def axis_profile(image, extent=10):
    # A strong response needs an edge in the same row (column) across a run.
    # Match aggregate lengths, without enforcing alignment of individual strokes.
    def measure(img):
        grad = torch.diff(img, dim=2).abs()
        runs = -F.max_pool2d(-grad, (1, extent), stride=(1, 2))
        return runs.mean(dim=(1, 2, 3))

    return torch.stack([measure(image), measure(image.transpose(2, 3))], dim=1)


def patches(arrays, indices, y, x, side):
    if side % 4 or not 16 <= side <= 128:
        raise ValueError("crop must be a multiple of four")

    def get(a):
        scale = a.shape[1] // 128
        if scale not in (1, 2) or a.shape[1] != a.shape[2]:
            raise ValueError("expected aligned 128/256 tiles")
        return np.stack(
            [
                a[
                    i,
                    top * scale : (top + side) * scale,
                    left * scale : (left + side) * scale,
                ]
                for i, top, left in zip(indices, y, x, strict=True)
            ]
        )

    src, prior, truth = map(get, arrays)
    batch = channels(src, prior)
    return (
        torch.from_numpy(batch).permute(0, 3, 1, 2).float() / 255,
        torch.from_numpy(truth[:, None]).float() / 255,
    )


def snapshot(path, net, meta):
    if path.exists():
        raise ValueError("use a new output for each experiment")
    np.savez(path, **{k: v.cpu().numpy() for k, v in net.state_dict().items()})
    save_json(path.with_suffix(".json"), {**meta, "sha256": digest(path)})


def train(
    root,
    out,
    steps,
    threads,
    amount,
    batch,
    side,
    seed,
    native=False,
    geometry=0.0,
    gradient=0.0,
    initial=None,
):
    torch.set_num_threads(threads)
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    folder = root / ("finish/native/train" if native else "finish/train")
    path = folder / "manifest.json"
    meta = read(path)
    if meta["source"] != digest(root / "train/manifest.json") or any(
        split(r["radical"]) != "train" for r in meta["rows"]
    ):
        raise ValueError("finishing targets must come from the training split")
    from study import check_spec

    check_spec(meta["base"])
    data = [
        images(folder, view, s)
        for view, s in (("src", 256 if native else 128), ("prior", 128), ("dst", 256))
    ]
    out.mkdir(exist_ok=False, parents=True)
    g = Finisher(native).to(memory_format=torch.channels_last)
    starting = None
    if initial:
        parent = read(initial.with_suffix(".json"))
        if (
            parent["training"]
            != digest(root.parent / "noto/finish/train/manifest.json")
            or parent.get("native", False) != native
        ):
            raise ValueError("incompatible Noto initialization")
        starting = parent["sha256"]
        g.load_state_dict(
            restore(
                {"path": str(initial), "sha256": starting, "native": native}
            ).state_dict()
        )
    avg = copy.deepcopy(g).eval().requires_grad_(False)
    d = critic().to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(g.parameters(), lr=0.0008, betas=(0.9, 0.99))
    judge = torch.optim.AdamW(d.parameters(), lr=0.00025, betas=(0.5, 0.99))
    start = time.monotonic()
    profile = []
    warmup = STEPS[0]
    for i in range(1, steps + 1):
        inputs, y = patches(
            data,
            rng.integers(0, len(data[0]), batch),
            *rng.integers(0, 129 - side, (2, batch)),
            side,
        )
        opt.param_groups[0]["lr"] = (0.0003 if initial else 0.0008) * (
            0.6 + 0.4 * math.cos(math.pi * (i - 1) / max(*STEPS, steps))
        )
        predicted = g(inputs)
        diff = predicted - y
        # The low-frequency term keeps relative stem widths and spacing stable.
        loss = (
            diff.square().mean()
            + 0.16 * diff.abs().mean()
            + 0.35 * F.avg_pool2d(diff, 4).square().mean()
        )
        if geometry:
            loss = loss + geometry * F.l1_loss(axis_profile(predicted), axis_profile(y))
        if gradient:
            loss = (
                loss
                + gradient
                * sum(torch.diff(diff, dim=axis).abs().mean() for axis in (2, 3))
                / 2
            )
        coeff = amount * min(1.0, max(0.0, (i - warmup) / 750.0))
        adversary = torch.tensor(0.0)
        if coeff > 0:
            d.requires_grad_(True)
            pos, neg = d(torch.cat([y, predicted.detach()]) - 0.5).chunk(2)
            adversary = F.relu(1 - pos).mean() + F.relu(1 + neg).mean()
            judge.zero_grad(set_to_none=True)
            adversary.backward()
            judge.step()
            d.requires_grad_(False)
            loss = loss - coeff * d(predicted - 0.5).mean()
        if not torch.isfinite(loss):
            raise ValueError("unstable training")
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(
            g.parameters(), max_norm=1.0, error_if_nonfinite=True
        )
        opt.step()
        with torch.no_grad():
            for p, t in zip(g.parameters(), avg.parameters(), strict=True):
                t.lerp_(p, max(0.012, 2 / (i + 1)))
        if i in (1, 10, 50) or i % 250 == 0 or i == steps:
            note = {
                "step": i,
                "seconds": round(time.monotonic() - start, 3),
                "mse": diff.detach().square().mean().item(),
                "discriminator": adversary.detach().item(),
            }
            profile.append(note)
            print(note, flush=True)
        if i in STEPS or i == steps:
            snapshot(
                out / f"stage-{i:05d}.npz",
                avg,
                {
                    "base": meta["base"],
                    "training": digest(path),
                    "source": meta["source"],
                    "steps": i,
                    "adversarial": coeff,
                    "native": native,
                    "geometry": geometry,
                    "gradient": gradient,
                    "initial": starting,
                    "warmup": warmup,
                    "batch": batch,
                    "side": side,
                    "seed": seed,
                    "history": profile,
                    "torch": str(torch.__version__),
                    "threads": threads,
                },
            )


def restore(spec):
    path = Path(spec["path"])
    if digest(path) != spec["sha256"]:
        raise ValueError("changed finishing weights")
    net = Finisher(spec.get("native", False))
    with np.load(path, allow_pickle=False) as arrays:
        net.load_state_dict({k: torch.from_numpy(v) for k, v in arrays.items()})
    return net.to(memory_format=torch.channels_last).eval()


@torch.inference_mode()
def infer(spec, src, prior):
    side = 256 if spec.get("native") else 128
    if src.shape != (len(prior), side, side) or prior.shape[1:] != (128, 128):
        raise ValueError("source resolution differs from finishing model")
    net = restore(spec)
    out = np.empty((len(src), 256, 256), np.uint8)
    for start in range(0, len(src), 16):
        j = slice(start, start + 16)
        t = channels(src[j], prior[j])
        result = net(torch.from_numpy(t).permute(0, 3, 1, 2).float() / 255.0)[:, 0]
        out[j] = torch.round(255.0 * result).byte().numpy()
    return out


def audit(root, checkpoint, label, transfer=False):
    from detail_eval import measure, reference
    from study import PRECISE, check_spec

    meta = read(checkpoint.with_suffix(".json"))
    origin = root.parent / "noto" if transfer else root
    folder = origin / ("finish/native/train" if meta.get("native") else "finish/train")
    if meta["training"] != digest(folder / "manifest.json") or meta["source"] != digest(
        origin / "train/manifest.json"
    ):
        raise ValueError("incompatible finishing dataset")
    spec = {
        **(
            read(root / "finish/train/manifest.json")["base"]
            if transfer
            else meta["base"]
        ),
        "finish": {"path": str(checkpoint.resolve()), "sha256": meta["sha256"]},
        "output_side": 256,
        "factor": 2,
        **PRECISE,
    }
    if meta.get("native"):
        spec["side"] = 256
        spec["finish"]["native"] = True
    check_spec(spec)
    name = f"{label}-{meta['steps']:05d}"
    measure(
        root,
        "validation",
        name,
        spec,
        reference(root, "validation"),
        "style",
        save_tiles=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("action", choices=["train", "audit"])
    p.add_argument("path", type=Path)
    p.add_argument("--label", default="finish")
    p.add_argument("--steps", type=int, default=max(STEPS))
    p.add_argument("--threads", type=int, default=3)
    p.add_argument("--strength", type=float, default=0.015)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--crop", type=int, default=48)
    p.add_argument("--seed", type=int, default=133)
    p.add_argument("--native", action="store_true")
    p.add_argument("--geometry", type=float, default=0.0)
    p.add_argument("--gradient", type=float, default=0.0)
    p.add_argument("--initial", type=Path)
    p.add_argument("--transfer", action="store_true")
    a = p.parse_args()
    if a.action == "train":
        train(
            a.root,
            a.path,
            a.steps,
            a.threads,
            a.strength,
            a.batch,
            a.crop,
            a.seed,
            a.native,
            a.geometry,
            a.gradient,
            a.initial,
        )
    else:
        audit(a.root, a.path, a.label, a.transfer)
