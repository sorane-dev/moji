"""Transfer the low-resolution coverage predictor to three different renderers."""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from coverage_net import enhance
from critical import sensitive
from critical import windows as neighborhoods
from fidelity import Master
from highres import IPAMJ, images
from metrics import save_json
from phase import record
from pixel_net import Vote, loss, predict
from pixel_net import load as load_vote
from pixel_vote import CONTEXT, extract, windows
from prepare import digest, split
from raster_net import MODES
from torch import nn

START = 16384
COUNT = 8192
LEVELS = (24, 48)
BAND = 18


class Transferred(Vote):
    """Start identically to the single-input network. Add source and renderer channels."""

    def __init__(self, s, parent):
        width = parent.net[0].out_channels
        super().__init__(s, width)
        self.load_state_dict(parent.state_dict())
        conv = nn.Conv2d(12 + len(MODES), width, 3, bias=False)
        with torch.no_grad():
            conv.weight.zero_()
            conv.weight[:, :8].copy_(self.net[0].weight)
        self.net[0] = conv

    def forward(self, raw, phase, area, mode):
        pre = self.representation(raw[:, 0])
        delta = self.representation(raw[:, 1])[:, :4] - pre[:, :4]
        renderer = nn.functional.one_hot(mode.long(), len(MODES)).float()
        code = renderer[:, :, None, None].expand(-1, -1, *delta.shape[2:])
        return self.decode(torch.cat((pre, delta, code), dim=1), phase, area)


def features(source, restored, mode, s):
    side = 256 if mode == "editor256" else 128
    if (
        s not in LEVELS
        or mode not in MODES
        or source.dtype != np.uint8
        or source.shape != (len(restored), side, side)
    ):
        raise ValueError("unexpected source format")
    (raw, phase, area), idx, base = windows(restored, s, BAND)
    if side == 128:
        source = source.repeat(2, axis=1).repeat(2, axis=2)
    views = np.stack((raw, extract(source, s, idx)), axis=1)
    return (
        (views, phase, area, np.full(len(phase), MODES.index(mode), np.int32)),
        idx,
        base,
    )


def paths(root, s):
    return root / "raster-model" / f"low{s}.npz"


def signature(root):
    return {
        f: digest(root / f)
        for f in ["train/manifest.json", "validation/manifest.json"]
        + [f"coverage-{m}.npz" for m in MODES]
    }


def data(root, validation):
    part = "validation" if validation else "train"
    a, n = (0, 128) if validation else (START, COUNT)
    rows = read(root / part / "manifest.json")["rows"][a : a + n]
    if len(rows) != n or any(split(r["radical"]) != part for r in rows):
        raise ValueError("unexpected character partition")
    planes = {s: images(root / part, "ref", s) for s in (128, 256)}
    for j in range(0, n, 64):
        source = Master(IPAMJ, rows[j : j + 64])
        y = {s: source.images(s) for s in LEVELS}
        ids = slice(a + j, a + j + len(source.ids))
        for m in MODES:
            x = (
                source.images(128)
                if m == "ft128"
                else planes[256 if m == "editor256" else 128][ids]
            )
            base = enhance(root, m, x)
            yield m, x, base, y


def prepare(root):
    sroot = root / "raster-model"
    folder = sroot / "data"
    folder.mkdir(parents=True, exist_ok=False)
    if any(read(root / f"coverage-{m}.json")["count"] > START for m in MODES):
        raise ValueError("overlaps the restoration training set")
    rng = np.random.default_rng(2324)
    t = monotonic()
    from contextlib import ExitStack

    with ExitStack() as stack:
        files = {
            s: [
                stack.enter_context((folder / f"{s}-{what}").open("xb"))
                for what in ("patches", "labels")
            ]
            for s in LEVELS
        }
        n = {s: 0 for s in LEVELS}
        for i, (mode, src, base, labels) in enumerate(data(root, False)):
            for s in LEVELS:
                (x, phase, area, d), idx, whole = features(src, base, mode, s)
                if len(x) > len(src) * 36:
                    weight = (
                        1.0
                        + sensitive(neighborhoods(whole, idx)) * 2
                        + (np.abs(area - 127.5) < 5)
                    )
                    keep = rng.choice(
                        len(x), len(src) * 36, replace=False, p=weight / weight.sum()
                    )
                else:
                    keep = slice(None)
                np.ascontiguousarray(x[keep]).tofile(files[s][0])
                info = np.stack([phase, area, d, labels[s][idx]], axis=1).astype(
                    np.float32
                )[keep]
                info.tofile(files[s][1])
                n[s] += len(info)
            if (i + 1) % 48 == 0:
                print(i + 1, n, round(monotonic() - t, 1), flush=True)
    save_json(
        folder / "manifest.json",
        {
            "sources": signature(root),
            "start": START,
            "n": {str(k): v for k, v in n.items()},
            "count": COUNT,
            "files": {f.name: digest(f) for f in folder.iterdir()},
            "modes": list(MODES),
            "band": BAND,
        },
    )


def training(root, s):
    folder = root / "raster-model/data"
    cfg = read(folder / "manifest.json")
    if (
        cfg["sources"] != signature(root)
        or cfg["band"] != BAND
        or cfg["modes"] != list(MODES)
    ):
        raise ValueError("changed input data")
    n = cfg["n"][str(s)]
    x, y = [folder / f"{s}-{key}" for key in ("patches", "labels")]
    if not all(digest(p) == cfg["files"][p.name] for p in (x, y)):
        raise ValueError("corrupted raster patches")
    image = np.memmap(x, np.uint8, "c", shape=(n, 2, CONTEXT[s], CONTEXT[s]))
    cols = np.fromfile(y, np.float32).reshape(n, 4)
    return [torch.from_numpy(z) for z in [image, *cols.T.copy()]]


def validation(root, s):
    collected = []
    for m, x, b, t in data(root, True):
        args, idx, _ = features(x, b, m, s)
        collected.append((*args, t[s][idx]))
    return [np.concatenate(z) for z in zip(*collected, strict=True)]


def report(net, valid):
    mean, scale = predict(net, valid[:-1])
    logits = (mean - 127.5) / scale
    target = valid[-1] >= 128
    rate = np.logaddexp(0, np.where(target, -logits, logits))
    flags = (logits >= 0) != target
    return {
        "bce": float(rate.mean()),
        "flips": [int(flags[valid[-2] == i].sum()) for i in range(len(MODES))],
    }


def forecast(net, source, high, mode, s):
    records = []
    for j in range(0, len(source), 64):
        sl = slice(j, j + 64)
        x, idx, base = features(source[sl], high[sl], mode, s)
        mean, scale = predict(net, x)
        logits = (base - 127.5) / 3.0
        logits[idx] = (mean - 127.5) / scale
        records.append(logits.clip(-15, 15))
    return np.concatenate(records)


def load(root, s):
    path = paths(root, s)
    cfg = read(path.with_suffix(".json"))
    if (
        cfg["model"] != digest(path)
        or cfg["s"] != s
        or cfg["modes"] != list(MODES)
        or cfg["band"] != BAND
    ):
        raise ValueError("wrong rendering calibration")
    net = Transferred(s, load_vote(root, s))
    with np.load(path, allow_pickle=False) as a:
        net.load_state_dict({k: torch.from_numpy(x) for k, x in a.items()})
    return net.to(memory_format=torch.channels_last).eval()


def train(root, s, epochs, threads):
    torch.set_num_threads(threads)
    torch.manual_seed(4226 + s)
    path = paths(root, s)
    if path.exists():
        raise FileExistsError(path)
    start = monotonic()
    tensors = training(root, s)
    valid = validation(root, s)
    model = Transferred(s, load_vote(root, s)).to(memory_format=torch.channels_last)
    optim = torch.optim.AdamW(model.parameters(), lr=0.00058)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(optim, epochs, eta_min=0.00004)
    best = float("inf")
    history = []
    for epoch in range(epochs + 1):
        if epoch > 0:
            model.train()
            for ix in torch.randperm(len(tensors[0])).split(768):
                *x, y = [torch.index_select(v, 0, ix) for v in tensors]
                v = loss(model(*x), y)
                optim.zero_grad(set_to_none=True)
                v.backward()
                torch.nn.utils.clip_grad_norm_(
                    model.parameters(), 1.0, error_if_nonfinite=True
                )
                optim.step()
            sched.step()
        result = report(model.eval(), valid)
        history.append(
            {"epoch": epoch, "seconds": round(monotonic() - start, 2), **result}
        )
        print(s, history[-1], flush=True)
        if result["bce"] < best:
            best = result["bce"]
            chosen = epoch
            record(path, model)
    save_json(
        path.with_suffix(".json"),
        {
            "s": s,
            "modes": list(MODES),
            "band": BAND,
            "history": history,
            "chosen": chosen,
            "model": digest(path),
            "parent": digest(root / f"voting/pixel{s}.npz"),
            "data": digest(root / "raster-model/data/manifest.json"),
            "torch": str(torch.__version__),
            "threads": threads,
        },
    )
    if not np.isclose(report(load(root, s), valid)["bce"], best, rtol=1e-6):
        raise ValueError("checkpoint replay failed")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("stage", choices=["prepare", "24", "48"])
    p.add_argument("--epochs", type=int, default=10)
    p.add_argument("--threads", type=int, default=2)
    a = p.parse_args()
    torch.set_num_threads(a.threads)
    if a.stage == "prepare":
        prepare(a.root)
    else:
        train(a.root, int(a.stage), a.epochs, a.threads)
