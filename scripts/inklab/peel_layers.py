"""Recover latent overlapping layers from flat impressions, without labels."""

import argparse
import json
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
import torch

from cool import pace
from fragments import descriptor
from joint_parts import unit
from layer_data import BOOKS
from peel import data_files, get_model
from pieces_data import STYLES
from pieces_seam import bounds
from role_data import make_index
from sources import ROOT, hash_of

cv2.setNumThreads(1)


@torch.inference_mode()
def predict(root, name, net, device="cpu", batch=36):
    source, t, check = data_files(root, name, True)
    cfg = json.loads((root / "peel/config.json").read_text())
    if name in STYLES and check not in cfg["sources"]:
        raise ValueError("訓練用の版が異なります")
    path = root / "peel-data" / name
    start = monotonic()
    out = np.lib.format.open_memmap(
        path / "margin.npy", mode="w+", dtype=np.uint8, shape=(len(source), 128, 128, 2)
    )
    for i in range(0, len(source), batch):
        sl = slice(i, i + batch)
        # The prior cut is erased. Only the flattened impression is shown.
        flat = source[sl, 0] + source[sl, 1]
        x = torch.tensor(flat, device=device).float() / 255.0
        refs, prior, turns = [
            torch.as_tensor(t[k][sl], device=device) for k in ["refs", "prior", "turns"]
        ]
        values = net(x, refs, prior, turns)
        prob = values.softmax(-1)[:, :, :, :2]
        out[sl] = (prob * 255).round().to(torch.uint8).cpu().numpy()
        pace(device)
        if i % (batch * 64) == 0:
            print(name, "predict", i, len(source), round(monotonic() - start, 1), flush=True)
    out.flush()
    checks = dict(
        data=hash_of(path / "source.json"), weights=hash_of(root / "peel/model.safetensors")
    )
    (path / "prediction.json").write_text(json.dumps(checks, indent=1) + "\n")


def assign(estimate, old):
    # Single pixel outcomes, including the third possibility "both".
    left, right = estimate.astype("int16").transpose(2, 0, 1)
    overlap = 255 - left - right
    a, b = old
    full = a + b
    use = full > 0
    owns_left = (left >= right) | (overlap > right)
    r = (right > left) | (overlap > left)
    raw = np.stack([owns_left, r]) & use

    # The motion of long existing contours is expensive. Require evidence
    # of a local conflict before modifying a routed seam. Do not cut a
    # detached island just because another layout would be more common.
    da, db = (cv2.dilate((m >= 128).astype(np.uint8), np.ones((3, 3), np.uint8)) for m in old)
    contact = cv2.dilate(da & db, np.ones((19, 19), np.uint8)) > 0
    sale = a > 0
    conflict = np.where(sale, right, left)
    own = np.where(sale, left, right)
    cost = np.where(contact, 15, 100)
    new_left = sale ^ (conflict > own + cost)
    both = contact & (overlap >= np.maximum(left, right) + 12)
    mask = np.stack([new_left | both, ~new_left | both]) & use

    # Do not erase a whole side on weak evidence. Preserve externally
    # disconnected strokes, including a dot, when resolving tiny islands.
    if min(np.sum(mask & (full >= 128), axis=(1, 2))) < 7:
        mask = old > 0
    for j in (0, 1):
        diff = (mask[j] ^ (old[j] > 0)) & (full >= 96)
        if not diff.any():
            continue
        n, labels, stats, _ = cv2.connectedComponentsWithStats(diff.astype("uint8"), 8)
        if n > 1:
            tiny = np.flatnonzero(stats[1:, 4] < 3) + 1
            if len(tiny):
                tiny = np.isin(labels, tiny)
                mask[j, tiny] = old[j, tiny] > 0
    missed = use & ~mask.any(0)
    mask[:, missed] = old[:, missed] > 0
    return raw, mask


def decode(root, name):
    start = monotonic()
    path = root / "peel-data" / name
    cfg = json.loads((path / "prediction.json").read_text())
    if cfg["data"] != hash_of(path / "source.json") or cfg["weights"] != hash_of(
        root / "peel/model.safetensors"
    ):
        raise ValueError("regenerate the layer estimates")
    source, t, _ = data_files(root, name)
    preds = np.load(path / "margin.npy", mmap_mode="r")
    turns = t["turns"]
    evaluation = name in BOOKS
    n = len(source)
    if evaluation:
        base = root / "layer-data" / name
        out = [
            np.lib.format.open_memmap(
                base / (k + "-prediction.npy"), mode="w+", dtype=np.uint8, shape=(n, 2, 128, 16)
            )
            for k in ("peel", "layer")
        ]
    else:
        base = root / "layer-parts" / name
        base.mkdir(exist_ok=True, parents=True)
        out = np.lib.format.open_memmap(
            base / "mask.npy", mode="w+", dtype=np.uint8, shape=(n, 2, 128, 16)
        )
        with np.load(root / "routed-parts" / name / "model.npz") as z:
            info = dict(z)
        changed = []
    edits = 0
    shared = 0
    for i, image in enumerate(source):
        raw, mask = assign(preds[i], image)
        ink = image[0] + image[1]
        edits += int(np.any((mask ^ (image > 0)) & (ink >= 128)))
        shared += int(np.sum(mask[0] & mask[1] & (ink >= 128)) >= 7)
        if evaluation:
            for q, proposal in enumerate((raw, mask)):
                layer = proposal & (ink >= 128)
                if turns[i]:
                    layer = layer.transpose(0, 2, 1)
                out[q][i] = np.packbits(layer, axis=-1)
        else:
            change = np.any(mask ^ (image > 0))
            if change:
                pieces = mask * ink
                b = np.stack([bounds(s) for s in pieces])
                if min((b[:, 2:] - b[:, :2]).ravel()) < 2:
                    mask = image > 0
                else:
                    info["box"][i] = b
                    info["desc"][i] = np.stack(
                        [descriptor(piece, edge) for piece, edge in zip(pieces, b)]
                    )
                    changed.append(i)
            out[i] = np.packbits(mask, axis=-1)
        if (i + 1) % 4096 == 0:
            print(name, "decode", i + 1, edits, shared, round(monotonic() - start, 1), flush=True)
    print(name, "total", n, edits, shared, round(monotonic() - start, 1), flush=True)
    if evaluation:
        for file in out:
            file.flush()
    else:
        out.flush()
        # Refresh the measure of agreement with other training examples.
        rows = json.loads((root / "pieces/ids.json").read_text())["splits"]["train"]
        labels, _, z, counts = make_index(rows)
        group = z[:, 1:]
        vectors = unit(info["desc"].astype("float32"))
        sums = np.zeros((len(labels), 285), np.float32)
        np.add.at(sums, group.ravel(), vectors.reshape(-1, 285))
        coherence = (unit(sums[group] - vectors) * vectors).sum(2) / np.sqrt(1.16)
        info["quality"] = np.where(counts[group] > 1, coherence, 0.58).astype(np.float32)
        info["amended"] = np.isin(np.arange(n), changed)
        np.savez(base / "model.npz", **info)


def finalize(root):
    out = root / "layer-parts"
    cfg = json.loads((root / "routed-parts/config.json").read_text())
    cfg["styles"] = {s: hash_of(out / s / "model.npz") for s in STYLES}
    cfg["layer_weights"] = hash_of(root / "peel/model.safetensors")
    cfg["overlap"] = True
    (out / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--sets", nargs="+", choices=STYLES + BOOKS, default=STYLES + BOOKS)
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--batch", type=int, default=36)
    ap.add_argument("--step", choices=["predict", "decode", "finalize", "all"], default="all")
    a = ap.parse_args()
    if a.step in ("predict", "all"):
        net = get_model(a.root, a.device)
        for s in a.sets:
            predict(a.root, s, net, a.device, a.batch)
    if a.step in ("decode", "all"):
        for s in a.sets:
            decode(a.root, s)
    if a.step == "finalize" or (a.step in ("decode", "all") and set(STYLES) <= set(a.sets)):
        finalize(a.root)


if __name__ == "__main__":
    main()
