"""Train-only evidence of how ink is allocated inside a compound.

Reuse the sampling operator of enclosed forms, but no contours, metadata
or fitted coefficients from that experiment. Its split differs.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import json
from pathlib import Path
import time

import cv2
import numpy as np

from cubic import Contours, map_box, samples, separate, turn_box
from frame_data import comparable, mask, rectangle
from frame_edges import encode, geometry, labels
from frame_fit import extent
from pieces_data import Pieces, STYLES
from pieces_seam import roles, bounds
from sources import FACES, ROOT, fonts, hash_of

SEED = 443811
BLOCK = 432
TAKE = 112


def shape_features(q, normals, inside, outside, scale, style, turned, side, reused):
    basic = encode(q, normals, inside, outside, scale, style)
    # A previously composed part can require much less compensation than
    # an independent glyph. Expose the role and the direction of compression.
    extra = np.broadcast_to([turned, side, reused], (len(q), 3))
    return np.column_stack((basic, extra)).astype("float32")


class Archive:
    def __init__(self, root, style):
        from pieces_layout import Cases
        from pieces_render import Proposals

        self.style = style
        self.data = Pieces(root)
        self.cases = Cases(self.data, style)
        self.prop = Proposals(self.cases)
        self.face = Contours(fonts(root)[FACES["content"][style]])

    @lru_cache(maxsize=384)
    def decompose(self, j):
        c, q, _ = self.cases.train[j]
        turn = q[0] == "⿱"
        parts = separate(self.face.read(c), self.cases.parts[j], turn)
        result = []
        for i, (paths, cost) in enumerate(parts):
            b = turn_box(self.cases.box[j, i], turn)
            if not paths or cost > 0.11 or np.min(extent(b)) < 6:
                result.append(None)
                continue
            loops = samples(paths)
            true = rectangle(np.vstack(loops))
            if np.max(np.abs(b - true)) > 4.0:
                result.append(None)
                continue
            result.append((paths, b, comparable(mask(loops)), float(cost)))
        return result

    @lru_cache(maxsize=512)
    def isolated(self, c):
        raw = self.cases.raw(False, c)
        return self.face.read(c), bounds(raw), comparable(raw), 0.0

    def collect(self, j):
        c, q, _ = self.cases.train[j]
        turn = q[0] == "⿱"
        targets = self.decompose(j)
        if any(t is None for t in targets):
            return
        for side, key in enumerate(roles(q)):
            paths, b, profile, cost = targets[side]
            cloud = [self.isolated(q[1 + side])]
            for k in self.prop.candidates(key, side, self.cases.box[j, side], exclude=j):
                if k % 11 == 4:
                    continue
                ref = self.decompose(int(k))[side]
                if ref is not None:
                    cloud.append(ref)
                    break
            # Use an available *input* estimate of the neighbor, not its
            # edge field in the answer. This is important for narrow joins.
            other, orig, *_ = self.isolated(q[2 - side])
            neighboring = map_box(other, targets[1 - side][1], orig)
            for val, (source, b0, shape, damage) in enumerate(cloud):
                quality = (profile * shape).sum()
                conf = float(
                    np.clip((quality - 0.46) * 2.8, 0.0, 1.0)
                    * (1.0 - cost * 4.0)
                    * (1.0 - damage * 4.0)
                )
                scale = extent(b) / extent(b0)
                if conf < 0.04 or np.min(scale) < 0.16 or np.max(scale) > 1.8:
                    continue
                placed = map_box(source, b, b0)
                _, p, n, w = geometry(placed)
                rng = np.random.default_rng(SEED + 17 * j + self.style * 4 + side * 2 + val)
                idx = rng.choice(len(p), min(TAKE, len(p)), replace=False, p=w / w.sum())
                inp = shape_features(
                    p[idx], n[idx], placed, neighboring, scale, self.style, turn, side, val
                )
                y = labels(p[idx], n[idx], paths)
                y[:, 1] *= conf
                use = y[:, 1] > 0.005
                if use.any():
                    yield inp[use], y[use], np.full(use.sum(), j, "int32")


@lru_cache(maxsize=2)
def source(root, style):
    import torch

    torch.set_num_threads(1)
    cv2.setNumThreads(1)
    return Archive(root, style)


def extract(args):
    root, style, start, limit, path, stamp = args
    archive = source(root, style)
    stack = []
    for j in range(start, limit):
        stack.extend(archive.collect(j))
    x, y, z = map(np.concatenate, zip(*stack))
    tmp = path.with_suffix(".partial")
    with tmp.open("wb") as f:
        np.savez(f, x=x.astype("float16"), y=y.astype("float16"), index=z, stamp=stamp)
    tmp.replace(path)
    return STYLES[style], start, len(z)


def provenance(root):
    return {
        p.name: hash_of(p)
        for p in [
            root / "pieces/ids.json",
            *(root / "pieces" / (n + "-boxes.npz") for n in STYLES),
            *[fonts(root)[f] for f in FACES["content"]],
        ]
    }


def run(root, workers, reuse, limit):
    out = root / "side-edges"
    out.mkdir(exist_ok=True)
    n = len(Pieces(root).rows["train"])
    if limit:
        n = min(n, limit)
    stamp = json.dumps(
        dict(origin=provenance(root), take=TAKE, block=BLOCK, seed=SEED, n=n), sort_keys=True
    )
    files = []
    tasks = []
    for start in range(0, n, BLOCK):
        for s, k in enumerate(STYLES):
            path = out / f"{k}-{start:05d}.npz"
            files.append(path.name)
            if reuse and path.is_file():
                with np.load(path) as z:
                    if str(z["stamp"]) == stamp:
                        continue
            tasks.append((root, s, start, min(start + BLOCK, n), path, stamp))
    print("pending", len(tasks), "of", len(files), flush=True)
    t = time.time()
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for r in ex.map(extract, tasks):
            print(*r, round(time.time() - t, 2), flush=True)
    (out / "manifest.json").write_text(
        json.dumps(dict(files=files, **json.loads(stamp)), indent=1) + "\n"
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT, type=Path)
    ap.add_argument("--workers", type=int, default=5)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--reuse", action="store_true")
    run(**vars(ap.parse_args()))
