"""Find and separate a candidate stroke in a finished printing, including junctions."""

from ctypes import CDLL, POINTER, c_double, c_size_t
from dataclasses import dataclass
from pathlib import Path
from subprocess import run

import cv2
import numpy as np

from sources import hash_of
from panel_context import read_json

FOLDER = "ribbons"
W, H = 96, 48
START, END = 14, 82
RANGE = END - START
SRC = Path(__file__).with_name("ribbon_search.rs")


def build(root):
    folder = root / FOLDER
    folder.mkdir(exist_ok=True, parents=True)
    run(
        [
            "rustc",
            "-O",
            "--edition=2024",
            "-D",
            "warnings",
            "--crate-type=cdylib",
            str(SRC),
            "-o",
            str(folder / "search.so"),
        ],
        check=True,
    )


def point(t):
    return np.asarray(t, dtype=float)


@dataclass
class Span:
    axis: int
    score: float
    x: float
    ys: np.ndarray

    @property
    def length(self):
        return len(self.ys) * 3.0

    @property
    def endpoints(self):
        h = self.ys
        a = np.mean(h[:3])
        b = np.mean(h[-3:])
        return point([[self.x - 1.5, a], [self.x + self.length - 1.5, b]])

    def align(self):
        return Align.make(self.endpoints, self.axis)


class Guide:
    def __init__(self, root):
        lib = CDLL(str((root / FOLDER / "search.so").resolve()))
        lib.field.argtypes = []
        lib.field.restype = POINTER(c_double)
        lib.propose.argtypes = [c_size_t, c_size_t]
        lib.propose.restype = POINTER(c_double)
        self.lib = lib

    def __call__(self, a, axes=3, num=6):
        assert a.shape == (128, 128)
        raw = self.lib.field()
        np.ctypeslib.as_array(raw, shape=a.shape)[:] = a / 255.0 if a.dtype == np.uint8 else a
        out = self.lib.propose(axes, num)
        if not out:
            raise ValueError("invalid image or settings")
        w = np.ctypeslib.as_array(out, shape=(int(out[0]),))
        i = 1
        result = []
        while i < len(w):
            k, v, start, m = w[i : i + 4]
            i += 4
            result.append(Span(int(k), v, start, w[i : i + int(m)].copy()))
            i += int(m)
        return result


U, V = np.indices((W, H), dtype=np.float32) + 0.5


@dataclass
class Align:
    origin: np.ndarray
    m: np.ndarray

    @classmethod
    def make(cls, ends, axis=0):
        a, b = point(ends)
        vec = (b - a) / RANGE
        normal = point([-vec[1], vec[0]])
        # Very short, thick strokes should still fit inside the crop.
        normal *= max(1.0, 0.67 / max(0.02, np.linalg.norm(vec)))
        m = np.stack([vec, normal])
        p = (a + b) / 2.0 - point([W / 2, H / 2]) @ m
        return cls(p[::-1], m[:, ::-1]) if axis else cls(p, m)

    def transform(self, positions):
        return np.asarray(positions) @ self.m + self.origin

    def crop(self, ink):
        t, u = self.m.astype(np.float32)
        x, y = self.origin.astype(np.float32) - 0.5
        img = cv2.remap(ink, x + t[0] * U + u[0] * V, y + t[1] * U + u[1] * V, cv2.INTER_LINEAR)
        return img.astype(np.float32) / 255.0 if ink.dtype == np.uint8 else img

    def warp(self, a):
        mat = np.column_stack([self.m.T, self.transform([0.5, 0.5]) - 0.5])
        return cv2.warpAffine(a.T, mat, (128, 128), flags=cv2.INTER_LINEAR)


def network(root, name, live=False, device="cpu"):
    import torch
    from ribbon_model import Section

    folder = root / FOLDER
    path = folder / (name + ".npz")
    if not live:
        meta = read_json(path.with_suffix(".json"))
        assert hash_of(path) == meta["sha"]
        net = Section(meta["width"], meta["dilation"])
    else:
        from train_ribbons import STEPS

        with np.load(path) as z:
            n = z["entry.bias"].shape[0]
        net = Section(n, STEPS[name])
    with np.load(path) as z:
        net.load_state_dict({k: torch.from_numpy(z[k]) for k in z.files}, strict=True)
    return net.to(device).eval()


def segment(net, a):
    import torch

    device = next(net.parameters()).device
    with torch.inference_mode():
        p, b = net(torch.as_tensor(np.asarray(a), dtype=torch.float32, device=device))
        return p.sigmoid().cpu().numpy(), b.sigmoid().cpu().numpy()
