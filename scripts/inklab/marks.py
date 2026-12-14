"""Few-example voicing of kana. Predict where to leave white and move ink.

An RBF regression learns the ten changes inferred by inverse rendering.
Inference can use an unmarked letter and four samples from a new font.
The alphabet and character indices never enter the model.
"""

import argparse
from pathlib import Path
import unicodedata as ud

import cv2
import numpy as np
from scipy.spatial.distance import cdist
from scipy.linalg import solve

from cubic import snap_straights
from letter import Letters, raster
from marks_data import SUPPORT, list_faces, marks, reference, box, SIGNS
from marks_fit import SCALE, CENTER, recover
from print_data import Face, distance
from sources import ROOT, fonts


def change(loops, mark, rect, params):
    a, b, c, d, e = params.reshape(5, 2)

    def move_body(p):
        q = p.copy()
        for _ in range(8):
            focus = np.exp(-np.square(q - CENTER).sum(-1, keepdims=True) / (2 * 31.0**2))
            q = (p + a - 64 * b + focus * c) / (1 - b)
        return q

    center = (rect[:2] + rect[2:]) * 0.5
    shifted = [(ops, snap_straights(ops, p, move_body(p))) for ops, p in loops]
    point = [(ops, (p - center) / (1 - e) + center + d) for ops, p in mark]
    return shifted, point


def features(source, part, index, boxes, examples):
    # All channels describe visible ink, support geometry or the requested mark.
    m = source > 0
    y, x = np.nonzero(m)
    bounds = np.array([x.min(), y.min(), x.max(), y.max(), x.mean(), y.mean()], dtype="float32")
    sel = boxes[index]
    flag = np.asarray([index % 2, index // 2], "float32")
    y, x = np.nonzero(part > 0)
    clearance = -source[y, x]
    gap = np.r_[np.quantile(clearance, [0, 0.05, 0.25, 0.5, 0.9]), (clearance < 0).mean() * 16]
    context = np.clip(-cv2.resize(source, (10, 10), interpolation=cv2.INTER_LINEAR), -4.0, 19.0)
    y, x = np.indices((128, 128))
    visual = np.array(
        [
            m.mean(),
            (part > 0).mean() * 9,
            (m & (x - y > 55)).mean() * 4,
            (m & (x > 76) & (y < 47)).mean() * 6,
        ]
    )
    profiles = []
    for ang in [0.35, 0.7, 1.0, 1.4, 2.5, 5.0]:
        d = (128 - x + y * ang) / np.sqrt(1 + ang**2)
        profiles.extend([d[m].min(), np.quantile(d[m], 0.05)])
    confidence = examples[:4, :6] / SCALE[:6]
    pivot = np.r_[
        0.85 * flag,
        (sel - [88.0, 8.0, 122.0, 36.0]) / 18.0,
        (bounds - [10, 10, 118, 118, 64, 64]) / 28.0,
        visual / 0.14,
        0.6 * (np.array(profiles) - 42.0) / 18.0,
        0.65 * (gap - 12.0) / 16.0,
    ]
    # Use an area image and a signed distance image only in the affected corner.
    return np.concatenate(
        [
            pivot,
            0.38 * (boxes.ravel() - np.tile([88, 8, 122, 36], 4)) / 16.0,
            confidence.ravel() * 0.32,
            0.18 * (context[:6, 4:] - 7).ravel() / 7.0,
        ]
    ).astype("float32")


def training(folder):
    rows = []
    for name in list_faces("train"):
        with np.load(folder / (name + ".npz")) as f:
            v = f["images"].astype("float32") / 32
            b = f["boxes"]
            response = np.load(folder / "teacher" / (name + ".npy"))
            for i in range(len(SUPPORT), len(v)):
                feat = features(v[i, 0], v[i, 1], int(f["source"][i]), b, response)
                rows.append((feat, response[i]))
    x, y = map(np.stack, zip(*rows))
    return x, y[:, :-1] / SCALE, y[:, -1]


def kernel(x, z, width):
    return np.exp(-cdist(x, z, "sqeuclidean") / (2 * width**2))


def train(root):
    dst = root / "marks"
    x, y, err = training(dst)
    mid = np.median(y, 0)
    noise = np.maximum(0.72, np.minimum(12.0, err / 0.022))
    values = {}
    for i, (radius, reg) in enumerate(
        [(2.1, 0.065), (4.0, 0.028), (1.2, 0.05), (3.0, 0.008), (6.0, 0.014), (4.0, 0.16)]
    ):
        k = kernel(x, x, radius)
        w = solve(k + np.diag(reg * noise), y - mid, assume_a="pos")
        print(i, len(x), radius, reg, "fit", np.round(np.abs(k @ w + mid - y).mean(0), 3))
        values["w" + str(i)] = w
        values["r" + str(i)] = np.asarray(radius)
    np.savez_compressed(dst / "kernel.npz", x=x, mid=mid, **values)


def read_model(root):
    with np.load(root / "marks/kernel.npz") as f:
        return dict(f)


def infer(model, x, version=0):
    if version < 0:
        return np.repeat(model["mid"][None] * SCALE, len(x), axis=0)
    v = str(version)
    k = kernel(x, model["x"], float(model["r" + v]))
    a = k @ model["w" + v] + model["mid"]
    return a.clip(-2.5, 2.5).astype("float32") * SCALE


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    train(**vars(p.parse_args()))


def grid(n=128):
    return np.stack(np.meshgrid(np.arange(n), np.arange(n)), -1).astype("float32") + 0.5


GRID = grid()
FOCUS = np.exp(-np.square(GRID - CENTER).sum(-1, keepdims=True) / (2 * 31.0**2))


def trans(v, coord):
    return cv2.remap(
        v,
        coord.astype("float32") - 0.5,
        None,
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=-12,
    )


def guard(body, mark, rect, params, white=2.75):
    """Find a clear position at minimum cost to the predicted voice and base.

    For each candidate local concession of the body a grayscale erosion with
    the mark silhouette as structuring element supplies all minimum clearances.
    """
    if white <= 0:
        return params
    a, b, c, d, e = params.reshape(5, 2)
    center = (rect[:2] + rect[2:]) * 0.5
    # A padded stamp is independent of its eventual translation.
    top = np.floor(center - 40).astype("int32")
    q = GRID[:80, :80] + top
    sign = (trans(mark, q - (q - center) * e) >= 0).astype("uint8")
    left, up, w, h = cv2.boundingRect(sign)
    if not w or not h:
        raise ValueError("点の形を取得できません")
    stamp = sign[up : up + h, left : left + w]
    home = top + np.array([left, up]) + d
    cols = np.arange(max(0, round(home[0] - 25)), min(129 - w, round(home[0] + 26)))
    rows = np.arange(max(0, round(home[1] - 25)), min(129 - h, round(home[1] + 26)))
    dist = (cols[None, :] - home[0]) ** 2 + (rows[:, None] - home[1]) ** 2
    best = np.inf
    chosen = params.copy()
    for tx, ty in [(0.0, 0.0), (-1.8, 2.6), (-3.5, 5.0), (-5.5, 8.0), (-8.0, 11.0), (-12.0, 14.0)]:
        cost = 0.57 * (tx**2 + ty**2)
        if cost > best:
            break
        slide = c + np.array([tx, ty], dtype="float32")
        exposure = -trans(body, GRID - a - b * (GRID - 64) - FOCUS * slide)
        if not rows.size or not cols.size:
            break
        sample = exposure[rows[0] : rows[-1] + h, cols[0] : cols[-1] + w]
        space = cv2.erode(sample, stamp, anchor=(0, 0))[: len(rows), : len(cols)]
        penalty = dist + cost + 54 * np.maximum(0, white - space) ** 2
        iy, ix = np.unravel_index(penalty.argmin(), penalty.shape)
        if penalty[iy, ix] < best:
            best = penalty[iy, ix]
            chosen[4:6] = slide
            chosen[6:8] = d + np.array([cols[ix], rows[iy]]) - home
            if best <= 0.51:
                return params
    return chosen


def components(text):
    pair = ud.normalize("NFD", text)
    if (
        len(pair) != 2
        or pair[1] not in SIGNS
        or not (
            0x3041 <= ord(pair[0]) <= 0x3096
            or 0x30A1 <= ord(pair[0]) <= 0x30FA
            or 0x31F0 <= ord(pair[0]) <= 0x31FF
        )
    ):
        raise ValueError("「が」「カ゚」のように、かなと濁点・半濁点を指定してください")
    return tuple(pair)


def supports(face, boxes, images):
    rows = []
    for s, m in zip(SUPPORT, images, strict=True):
        base, sign = components(s)
        rows.append([distance(face.draw(base)), m, distance(face.draw(s))])
    values, err = recover(np.stack(rows), boxes)
    return np.c_[values, err]


class Voicer:
    def __init__(self, root, name, custom=None, idx=0):
        self.file = custom or fonts(root)[name]
        self.source = Letters(self.file, idx)
        self.face = Face(self.file, index=idx)
        entries = marks(self.source)
        self.origin = {c: next(k for k, v in entries.items() if v is t) for c, t in entries.items()}
        self.points = list(entries.values())
        self.boxes = np.stack([box(v) for v in self.points])
        self.images = np.stack([distance(m) for m in raster(self.points)])
        trainfile = root / "marks/teacher" / (name + ".npy")
        self.response = (
            np.load(trainfile)[:4]
            if not custom and trainfile.exists()
            else supports(self.face, self.boxes, self.images)
        )
        self.model = read_model(root)
        self.name = name
        self.cache = {}

    def close(self):
        self.source.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def prepare(self, text):
        base, sign = components(text)
        if text in self.cache:
            return self.cache[text]
        ori = reference(base, sign)
        index = SUPPORT.index(ori)
        ref = self.origin[ori]
        body = self.source.read(base)
        planes = distance(self.face.draw(base)), self.images[index]
        rect = self.boxes[index]
        x = features(*planes, index, self.boxes, self.response)
        result = dict(
            seq=base + sign,
            source=ref,
            planes=planes,
            rect=rect,
            base=body,
            mark=self.points[index],
            x=x,
        )
        self.cache[text] = result
        return result

    def realize(self, data, design, white=0.0):
        v = guard(*data["planes"], data["rect"], design, white)
        loops = change(data["base"], data["mark"], data["rect"], v)
        return dict(paths=loops, params=v, source=data["source"], seq=data["seq"], design=design)

    def adapted(self, x, variant=5):
        # Faces with stationary bodies in all four demonstrations should
        # conserve that habit, even for the less common mark.
        design = infer(self.model, x, variant)
        design[:, :6] *= min(1.0, float(abs(self.response[:, :2]).mean()) / 0.6)
        return design

    def voice(self, items, variant=5, white=2.75):
        dataset = [self.prepare(t) for t in items]
        x = np.stack([v["x"] for v in dataset])
        values = self.adapted(x, variant)
        return [self.realize(q, r, white) for q, r in zip(dataset, values, strict=True)]
