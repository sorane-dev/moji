"""Construct the input planes for composition. Uses no target geometry."""

from pathlib import Path
import argparse
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
import torch

from pieces_data import Pieces, STYLES
from pieces_layout import Cases, load_layout
from pieces_seam import bounds, roles
from sources import ROOT

EQUAL = np.array([[5.0, 6.0, 61.0, 122.0], [67.0, 6.0, 123.0, 122.0]], np.float32)


def warp(ink, box, reference=None):
    # Mapping pixel-center coordinates in the same 128-em grid.
    start = bounds(ink) if reference is None else reference
    if np.any(start[2:] <= start[:2]):
        raise ValueError("空の部品です")
    a = box[:2].clip(-2.0, 119.0)
    b = np.maximum(a + 3.0, box[2:].clip(9.0, 130.0))
    fx, fy = (b - a) / (start[2:] - start[:2])
    dx, dy = a - 0.5 - (start[:2] - 0.5) * [fx, fy]
    return cv2.warpAffine(
        ink, np.array([[fx, 0, dx], [0, fy, dy]], np.float32), (128, 128), flags=cv2.INTER_LINEAR
    )


def upright(im, turn):
    return im.swapaxes(-2, -1) if turn else im


def combine(v):
    return np.maximum(v[..., 0, :, :], v[..., 1, :, :])


class Proposals:
    def __init__(self, bank):
        self.bank = bank
        self.coherence = {}
        z = bank.boxdata["desc"]
        # Prefer parts that agree with several sightings of the component.
        for k, ids in bank.groups.items():
            side = int(k[1])
            sig = z[ids, side]
            center = sig.mean(0)
            center /= max(1.0e-6, float(np.linalg.norm(center)))
            self.coherence[k] = (sig * center).sum(-1)

    def candidates(self, key, side, box, exclude=None):
        if key not in self.bank.groups:
            return []
        ids = self.bank.groups[key]
        b = self.bank.box[ids, side]
        s = np.array([0.32, 0.57]) if side == 0 else np.array([0.38, 0.57])
        size = b[:, 2:] - b[:, :2]
        delta = (size - (box[2:] - box[:2])) * [1.0, 0.63]
        diff = ((b[:, 2:] + b[:, :2]) - (box[2:] + box[:2])) * s * 0.5
        distance = np.sqrt((delta * delta + diff * diff).sum(1))
        weight = distance - 42 * self.coherence[key] - 4.0 * self.bank.coherent[ids]
        order = np.argsort(weight, kind="stable")
        result = ids[order]
        return result[result != exclude][:3] if exclude is not None else result[:3]

    def apply(self, q, rect, exclude=None, parts=None):
        turn = q[0] == "⿱"
        out = np.zeros((3, 2, 128, 128), np.uint8)
        selected = []
        for j, key in enumerate(roles(q)):
            src = self.bank.raw(turn, q[j + 1]) if parts is None else parts[j]
            out[0, j] = warp(src, rect[j])
            chosen = self.candidates(key, j, rect[j], exclude=exclude)
            if len(chosen):
                a = [warp(self.bank.parts[i, j], rect[j], self.bank.box[i, j]) for i in chosen]
                out[1, j] = a[0]
                out[2, j] = np.mean(a, axis=0).round().astype("uint8")
            else:
                out[1:, j] = out[0, j]
            selected.append(int(chosen[0]) if len(chosen) else -1)
        return upright(out, turn), selected


def predict(net, cases, rows, training=False):
    features = cases.features(rows, training=training)
    with torch.inference_mode():
        z, r = map(torch.from_numpy, features)
        return net(z, r).numpy(), net(z, r, drop=1).numpy(), r[:, :8].numpy().reshape(-1, 2, 4)


def render(args):
    root, style, splits = args
    torch.set_num_threads(1)
    net = load_layout(root / "pieces-layout")
    data = Pieces(root)
    bank = Cases(data, style)
    proposals = Proposals(bank)
    for split in splits:
        rows = data.rows[split]
        is_train = split == "train"
        pos, isolated, mean = predict(net, bank, rows, is_train)
        n = len(rows)
        folder = data.folder / (STYLES[style] + "-" + split)
        folder.mkdir(exist_ok=True, parents=True)
        arr = np.lib.format.open_memmap(
            folder / "input.npy", mode="w+", dtype="uint8", shape=(n, 3, 2, 128, 128)
        )
        aux = np.zeros((n, 2), "int32")
        if not is_train:
            plain = np.empty((n, 3, 128, 128), "uint8")
        for i, (_, q, _) in enumerate(rows):
            turn = q[0] == "⿱"
            arr[i], aux[i] = proposals.apply(q, pos[i], exclude=i if is_train else None)
            if not is_train:
                for k, b in enumerate([EQUAL, isolated[i], mean[i]]):
                    plain[i, k] = upright(
                        np.maximum(*[warp(bank.raw(turn, c), bb) for c, bb in zip(q[1:], b)]), turn
                    )
            if i % 5000 == 0:
                print(style, split, i, n)
        if is_train:
            assert not (np.arange(n)[:, None] == aux).any()
        else:
            np.save(folder / "simple.npy", plain)
        arr.flush()
        np.savez(folder / "meta.npz", box=pos, donor=aux)
        print(style, split, "two donors", int(np.all(aux >= 0, 1).sum()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--splits", nargs="+", default=["train", "val", "test", "gallery"])
    a = parser.parse_args()
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(render, [(a.root, j, a.splits) for j in range(2)]))
