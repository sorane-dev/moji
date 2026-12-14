"""Extend a type family with two context-dependent examples per request.

Fourteen fixed impressions measure the cut. The remaining two are chosen
using only the source dictionary and the available codepoints, *before*
looking at their ink. Library construction here touches the 38 training
fonts. Validation and new families will need only the selected examples.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from pathlib import Path
from time import monotonic

import cv2
import numpy as np
from fontTools.ttLib import TTFont

from fragments import partitions
from pieces_data import STYLES
from print_data import REF, Face, distance
from routed_parts import seams, propose
from sources import FACES, ROOT, fonts, hash_of

cv2.setNumThreads(1)
PROBES = REF[:14]


def cmap(file, index=0):
    with TTFont(file, fontNumber=index, lazy=True) as f:
        return {chr(k): f.getGlyphID(v) for k, v in f.getBestCmap().items()}


def record(ink):
    return (np.rint(distance(ink) * 20).clip(-127.0, 127.0) + 128).astype("uint8")


def coverage(maps):
    return np.clip((maps.astype("float32") - 128) / 20.0 + 0.5, 0.0, 1.0)


class Partition:
    def __init__(self, root):
        self.root = root
        self.origin = root / "pieces/ids.json"
        self.library = root / "routed-parts"
        self.rows = json.loads(self.origin.read_text())["splits"]["train"]
        self.turns = np.array([q[0] == "⿱" for c, q, j in self.rows])
        self.letters = [c for c, q, _ in self.rows]
        self.keys = {c: i for i, c in enumerate(self.letters)}
        data = []
        for style in STYLES:
            with np.load(self.library / style / "model.npz") as f:
                data.append(dict(f))
        self.box = np.stack([d["box"] for d in data], 1)
        self.trust = np.stack([d["quality"] for d in data], 1)
        self.method = np.stack([d["method"] for d in data], 1)
        self.descriptor = np.stack([d["desc"] for d in data], 1).astype("float32")
        self.sha = hash_of(self.library / "config.json")

    def one(self, img, i, lines):
        # An unseen typeface is allowed to differ from the paired training
        # examples, including a different proportion between the parts.
        # Score the two halves *together*, matching both independent styles.
        options = list(partitions(img, True, propose(img, lines)))
        if not options:
            return
        unary, boxes, feat, method, left = zip(*options)
        sim = np.einsum("rad,sad->rsa", np.stack(feat), self.descriptor[i]) / 1.16
        d = np.abs(np.stack(boxes)[:, None] - self.box[i]).clip(max=21.0).mean((2, 3))
        comp = 1.35 * sim.mean(2) - 0.010 * d
        total = comp.max(1) + 0.21 * comp.min(1) + 0.48 * np.asarray(unary)
        pick = int(total.argmax())
        box = boxes[pick]
        a = left[pick]
        b = img - a
        # Preserve a measured zero for each side; no prior outline is
        # pasted into either of these two reference impressions.
        fields = np.stack([record(a), record(b)])
        return fields, box, method[pick], sim[pick].max(0)

    def extract(self, imgs, indices):
        x = np.stack(
            [img.T if self.turns[i] else img for img, i in zip(imgs, indices, strict=True)]
        )
        return [self.one(img, j, lines) for img, j, lines in zip(x, indices, seams(x), strict=True)]


def make(root, name, limit=0):
    folder = root / "cast-bank" / name
    folder.mkdir(exist_ok=True, parents=True)
    cfg = folder / "config.json"
    bank = Partition(root)
    file = fonts(root)[name]
    version = dict(
        font=hash_of(file), ids=hash_of(bank.origin), parts=bank.sha, probes=PROBES, version=1
    )
    if cfg.is_file():
        c = json.loads(cfg.read_text())
        if c["source"] != version:
            raise ValueError("refresh the library for " + name)
        for k in ["data", "metadata"]:
            path = folder / ("fields.npy" if k == "data" else "index.npz")
            if hash_of(path) != c[k]:
                raise ValueError("incomplete library for " + name)
        return
    start = monotonic()
    gids = cmap(file)
    face = Face(file)
    seen = set()
    available = []
    # Deduplicate by glyph ID. Probes are reserved for style and cannot
    # be used as target responses. They may occur as additional context.
    for i, c in enumerate(bank.letters):
        g = gids.get(c)
        if g and g not in seen:
            available.append(i)
            seen.add(g)
    if limit:
        available = available[:limit]
    n = len(available)
    storage = np.lib.format.open_memmap(
        folder / "fields.npy", mode="w+", dtype=np.uint8, shape=(n, 2, 128, 128)
    )
    ok = np.zeros(n, bool)
    method = np.zeros(n, dtype=np.int8)
    boxes = np.zeros((n, 2, 4), np.float32)
    similarity = np.zeros((n, 2), np.float32)
    for i in range(0, n, 32):
        group = available[i : i + 32]
        imgs = [face.draw(bank.letters[j]) for j in group]
        valid = [z for z, img in enumerate(imgs) if img is not None and img.sum() > 4100]
        if not valid:
            continue
        items = bank.extract([imgs[t] for t in valid], [group[t] for t in valid])
        for idx, item in zip(valid, items, strict=True):
            if item is None:
                continue
            q = i + idx
            storage[q], boxes[q], method[q], similarity[q] = item
            ok[q] = True
        if i % 4096 == 0:
            print(name, i, n, round(monotonic() - start, 2), flush=True)
    storage.flush()
    del storage
    np.savez(
        folder / "index.npz",
        ids=np.array(available, dtype=np.int32),
        valid=ok,
        method=method,
        boxes=boxes,
        sim=similarity,
        probe=np.stack([face.draw(c) for c in PROBES]),
    )
    print(
        name,
        n,
        int(ok.sum()),
        np.round(np.quantile(similarity[ok], [0.01, 0.1, 0.5]), 4),
        np.bincount(method[ok]),
        round(monotonic() - start, 1),
        flush=True,
    )
    cfg.write_text(
        json.dumps(
            dict(
                source=version,
                requested=n,
                valid=int(ok.sum()),
                data=hash_of(folder / "fields.npy"),
                metadata=hash_of(folder / "index.npz"),
            ),
            ensure_ascii=False,
            indent=1,
        )
        + "\n"
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--names", nargs="+", choices=FACES["train"], default=FACES["train"])
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for _ in ex.map(partial(make, a.root), a.names):
            pass


if __name__ == "__main__":
    main()
