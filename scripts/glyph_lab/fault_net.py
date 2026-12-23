"""Learn where a Mincho glyph was edited without trying to redraw the character.

Each clean negative is scored with its own guide registration. The positive
examples have a mask obtained from the difference between two compiled fonts.
Only the candidate, and optionally its independent guide, enter the network.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
import torch
from comparison import read
from damage_data import dataset, register, storage
from metrics import save_json
from phase import record
from prepare import digest
from sklearn.metrics import roc_auc_score
from torch import nn
from torch.nn import functional as F

MODELS = ("blind", "paired")
PARTS = ("train", "validation", "test")
CELL = 8
SIDE = 128 // CELL
VISIBILITY = 128
AREA = 5


def stage(a, b, down=False):
    return nn.Sequential(
        nn.Conv2d(a, b, 3, 2 if down else 1, 1, bias=False),
        nn.BatchNorm2d(b),
        nn.SiLU(),
    )


class Locator(nn.Module):
    def __init__(self, kind):
        super().__init__()
        if kind not in MODELS:
            raise ValueError("unknown source protocol")
        self.guided = kind == "paired"
        self.body = nn.Sequential(
            stage(20 if self.guided else 4, 20),
            stage(20, 24, True),
            stage(24, 32),
            stage(32, 40, True),
            stage(40, 48),
            stage(48, 48),
            stage(48, 32),
            nn.Conv2d(32, 2, 1),
        )

    def forward(self, x):
        # Fold 2x2 cells. Two strided layers leave one output per 8px tile.
        a = x[:, 0:1]
        planes = torch.cat((x - 0.5, x[:, 1:] - a), 1) if self.guided else a - 0.5
        return self.body(
            F.pixel_unshuffle(planes, 2).contiguous(memory_format=torch.channels_last)
        )


def labels(clean, altered):
    """Count large signed changes, never the absolute intensity of the guide."""
    if (
        clean.shape != altered.shape
        or clean.shape[1:] != (128, 128)
        or clean.dtype != np.uint8
        or altered.dtype != np.uint8
    ):
        raise ValueError("mismatched rendered pairs")
    result = np.empty((len(clean), 2, SIDE, SIDE), np.uint8)
    for i in range(0, len(clean), 64):
        sl = slice(i, i + 64)
        delta = clean[sl].astype(np.int16) - altered[sl]
        for k, s in enumerate((1, -1)):
            flags = (s * delta) >= VISIBILITY
            result[sl, k] = flags.reshape(len(delta), SIDE, CELL, SIDE, CELL).sum(
                axis=(2, 4)
            )
    return result


def pairs(root, part):
    """Return parallel clean and damaged inputs, plus *separate* supervision."""
    import cv2 as cv

    if part not in PARTS:
        raise ValueError("the GJ collection has no labelled native master")
    rows, data, meta = dataset(root, part)
    if cv.__version__ != meta["cv"]:
        raise ValueError("changed guide alignment backend")
    cv.setNumThreads(1)
    guide = data["ref"]
    intact = data["clean"]
    altered = data["edited"]
    true_guide = data["aligned"] if part == "train" else register(intact, guide)
    same = np.flatnonzero(np.array(meta["categories"]) == "intact")
    if not np.array_equal(altered[same], intact[same]) or not np.array_equal(
        true_guide[same], data["warped"][same]
    ):
        raise ValueError("different registration for identical input")
    a = (intact, guide, true_guide)
    b = (altered, guide, data["warped"])
    return rows, a, b, labels(intact, altered), np.asarray(meta["categories"])


def draw(clean, edited, target, index, rng):
    # Add exact negatives for every corruption category. No training pair
    # can cross to either validation or the held-out test.
    keep = rng.random(len(index)) < 0.25
    x = np.stack([z[index] for z in edited], axis=1)
    x[keep] = np.stack([z[index[keep]] for z in clean], axis=1)
    y = target[index].copy()
    y[keep] = 0
    return torch.from_numpy(x).float() / 255.0, torch.from_numpy(y).float()


def objective(pred, target):
    positive = (target > 0).float()
    local = F.binary_cross_entropy_with_logits(pred, positive, reduction="none")
    focus = (torch.sigmoid(pred) - positive).abs()
    extent = 1.0 + 3.0 * torch.sqrt(target)
    dense = (focus * extent * local).mean()
    total = target.flatten(1).sum(dim=1)
    exists = (total / AREA).clamp(max=1.0)
    peak = pred.flatten(1).amax(dim=1)
    global_loss = F.binary_cross_entropy_with_logits(peak, exists)
    return dense + 0.18 * global_loss


@torch.inference_mode()
def predict(net, inputs):
    outputs = []
    for i in range(0, len(inputs[0]), 32):
        batch = np.stack([x[i : i + 32] for x in inputs], axis=1)
        value = net(torch.from_numpy(batch).float() / 255.0).numpy()
        outputs.append(value)
    result = np.concatenate(outputs)
    if not np.isfinite(result).all():
        raise ValueError("nonfinite review scores")
    return result


def peak(heat):
    if heat.ndim != 4 or heat.shape[1:] != (2, SIDE, SIDE):
        raise ValueError("expected a local missing and added ink score")
    return heat.max(axis=(1, 2, 3))


def threshold(negative, rate=0.01):
    """With a strict greater-than comparison ties stay on the safe side."""
    if (
        not 0 <= rate < 1
        or negative.ndim != 1
        or not np.isfinite(negative).all()
        or not len(negative)
    ):
        raise ValueError("invalid false-alarm budget")
    return float(np.sort(negative)[-1 - int(rate * len(negative))])


def rates(negative, positive, target, names, cut=None):
    mask = target.sum(axis=(1, 2, 3)) >= AREA
    clean, damaged = peak(negative), peak(positive)
    if cut is None:
        cut = threshold(clean)
    # A correct localization points to a cell containing an actual difference
    # of the predicted polarity. No dilation or neighbourhood tolerance.
    idx = np.unravel_index(
        positive.reshape(len(positive), -1).argmax(axis=1), positive.shape[1:]
    )
    matched = target[(np.arange(len(positive)), *idx)] > 0
    cases = {}
    for kind in ["all", "loss", "extra", "shift", "end", "rough"]:
        group = mask.copy()
        if kind != "all":
            group &= names == kind
        cases[kind] = {
            "n": int(group.sum()),
            "paired_gain": int(((damaged > clean) & group).sum()),
            "flagged": int(((damaged > cut) & group).sum()),
            "localized": int((matched & group).sum()),
            "flagged_local": int((matched & (damaged > cut) & group).sum()),
        }
    truth = np.r_[np.zeros(len(clean)), np.ones(mask.sum())]
    value = np.r_[clean, damaged[mask]]
    return {
        "threshold": cut,
        "negative": len(clean),
        "false_positive": int((clean > cut).sum()),
        "cases": cases,
        "auc": float(roc_auc_score(truth, value)),
        "partial_auc": float(roc_auc_score(truth, value, max_fpr=0.10)),
        "below_area": int((~mask).sum()),
    }


def path_for(root, kind):
    return root / f"fault/{kind}.npz"


def load(root, kind):
    path = path_for(root, kind)
    cfg = read(path.with_suffix(".json"))
    if (
        cfg["model"] != digest(path)
        or cfg["kind"] != kind
        or cfg["area"] != AREA
        or cfg["threshold"] != VISIBILITY
    ):
        raise ValueError("unknown localization network")
    model = Locator(kind)
    with np.load(path, allow_pickle=False) as a:
        model.load_state_dict({k: torch.from_numpy(v) for k, v in a.items()})
    return model.to(memory_format=torch.channels_last).eval()


def train(root, kind, epochs, threads):
    torch.set_num_threads(threads)
    torch.manual_seed(55173)
    rng = np.random.default_rng(5045)
    path = path_for(root, kind)
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    t = monotonic()
    _, clean, edited, labels, _ = pairs(root, "train")
    _, intact, changed, traces, names = pairs(root, "validation")
    net = Locator(kind).to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(net.parameters(), lr=0.0024)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs, eta_min=0.0001)
    history = []
    best = -np.inf
    for epoch in range(1, epochs + 1):
        net.train()
        for idx in np.array_split(rng.permutation(len(labels)), len(labels) // 32):
            x, y = draw(clean, edited, labels, idx, rng)
            value = objective(net(x), y)
            opt.zero_grad(set_to_none=True)
            value.backward()
            torch.nn.utils.clip_grad_norm_(
                net.parameters(), 1.0, error_if_nonfinite=True
            )
            opt.step()
        schedule.step()
        net.eval()
        a, b = predict(net, intact), predict(net, changed)
        scores = rates(a, b, traces, names)
        entry = {"epoch": epoch, "seconds": round(monotonic() - t, 1), **scores}
        history.append(entry)
        print(
            kind,
            epoch,
            entry["seconds"],
            round(scores["partial_auc"], 4),
            scores["cases"]["all"],
            scores["cases"]["loss"],
            flush=True,
        )
        if scores["partial_auc"] > best:
            record(path, net)
            chosen = epoch
            best = scores["partial_auc"]
    save_json(
        path.with_suffix(".json"),
        {
            "model": digest(path),
            "kind": kind,
            "area": AREA,
            "threshold": VISIBILITY,
            "history": history,
            "chosen": chosen,
            "cut": history[chosen - 1]["threshold"],
            "threads": threads,
            "torch": str(torch.__version__),
            "sources": {
                p: digest(storage(root, p) / "dataset.json") for p in PARTS[:2]
            },
        },
    )
    restored = load(root, kind)
    check = rates(predict(restored, intact), predict(restored, changed), traces, names)
    if check["partial_auc"] != best:
        raise ValueError("review scores could not be replayed")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("kind", choices=MODELS)
    p.add_argument("--epochs", type=int, default=16)
    p.add_argument("--threads", type=int, default=2)
    a = p.parse_args()
    train(a.root, a.kind, a.epochs, a.threads)
