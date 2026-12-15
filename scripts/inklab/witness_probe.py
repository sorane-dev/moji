"""Describe agreement among independent proposals, without any answer key.

Each character supplies four views for each cut, the two exported outlines
and the two predicted ink guides. Ink guides are not independent ground
truth. Predict which of two proposals is likelier to have lost something.
"""

from argparse import ArgumentParser
from pathlib import Path
import json
from time import monotonic

import cv2
import numpy as np

from pieces_data import STYLES
from solo_route import Study, read
from sources import ROOT, hash_of

# For each query drawing, compare against the competing draft in the same
# cut, both ink predictions, and the four witnesses in the companion cut.
VIEWS = ("composition", "restoration", "guide", "inverse")
PARTS = (
    "competitor",
    "guide",
    "inverse",
    "other_composition",
    "other_restoration",
    "other_guide",
    "other_inverse",
)


def edges(a):
    # Shared orientation bins at all positions. Pooling does not discard
    # the left/right assignment, in contrast with an all-letter histogram.
    x = cv2.GaussianBlur(a, (5, 5), 1.0)
    gx = cv2.Sobel(x, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(x, cv2.CV_32F, 0, 1)
    size, ang = cv2.cartToPolar(gx, gy)
    sector = (ang * 4 / np.pi + 0.5).astype("int32") % 8
    location = np.arange(64, dtype=np.int32) // 8
    bin_id = ((location[:, None] * 8 + location) * 8 + sector).ravel()
    z = np.sqrt(np.bincount(bin_id, weights=size.ravel(), minlength=512))
    return (z / max(1e-5, np.linalg.norm(z))).astype("f")


def evidence(x):
    h = x.astype("f") / 255.0
    mass = h.sum((1, 2)).clip(1)
    length = h.reshape(len(x), 8, 8, 8, 8).mean((2, 4))
    cdf = np.stack([h.sum(1).cumsum(1), h.sum(2).cumsum(1)], 1) / mass[:, None, None]
    dist = np.stack([cv2.distanceTransform(np.uint8(q < 0.5), cv2.DIST_L2, 5) for q in h]).clip(
        0, 18
    )
    # White gaps and disconnected ink are compared separately.
    void = np.stack([cv2.distanceTransform(np.uint8(q >= 0.5), cv2.DIST_L2, 5) for q in h]).clip(
        0, 8
    )
    hist = np.stack([edges(q) for q in h])
    return h, mass, length, cdf, dist, void, hist


def ab(a, b):
    x, u, v, c, d, w, f = a
    y, t, g, h, e, j, r = b

    # How much ink in B has no nearby equivalent in A? And is a very
    # substantial hole in B unexpectedly covered by A? Also keep reverse.
    def total(v):
        return v.sum((1, 2))

    def unsupported(d, y, m):
        p = y * np.maximum(d - 1.25, 0)
        hot = p.reshape(len(y), 8, 8, 8, 8).mean((2, 4))
        return [total(p) / m, np.max(hot, (1, 2)), total(y * (d > 3.5)) / m]

    examples = [
        (f * r).sum(1),
        np.log(u / t),
        abs(np.log(u / t)),
        2 * total(x * y) / (total(x * x + y * y).clip(0.01)),
        2 * total(v * g) / total(v * v + g * g).clip(0.01),
        *abs(c - h).sum(2).T,
        *abs(c - h).max(2).T,
        total(abs(w - j)) / (u + t),
        total((w * j) ** 0.5) / np.sqrt(u * t),
        *unsupported(d, y, t),
        *unsupported(e, x, u),
    ]
    return np.column_stack(examples).astype("f")


def relationships(bank):
    for side in (0, 1):
        for draft in (0, 1):
            for j in range(7):
                idx = (1 - draft, 2, 3, 4, 5, 6, 7)[j]
                yield (side, draft, j), bank[side, draft], bank[side ^ (idx // 4), idx % 4]


def traditional(im):
    memory = {(s, t): evidence(im[s, t]) for s in (0, 1) for t in range(4)}
    a = np.stack([ab(x, y) for _, x, y in relationships(memory)])
    return a.reshape(2, 2, 7, im.shape[2], -1).transpose(0, 3, 1, 2, 4)


def neural(im, folder):
    import torch
    from witness_net import read as load_net

    torch.set_num_threads(min(4, torch.get_num_threads()))
    net, cfg = load_net(folder)
    count = im.shape[2]
    shots = torch.tensor(im.reshape(-1, 64, 64), dtype=torch.float32) / 255.0
    store = {}
    table = np.empty((2, 2, 7, count, 11), np.float32)
    maps = np.empty((2, 2, 7, count, 16, 16, 2), np.uint8)
    with torch.inference_mode():
        for start in range(0, count, 48):
            stop = min(start + 48, count)
            x = shots.reshape(2, 4, count, 64, 64)[:, :, start:stop].reshape(-1, 64, 64)
            a, b, d = (v.reshape(2, 4, stop - start, *v.shape[1:]) for v in net.encode(x))
            for si in (0, 1):
                for ti in range(4):
                    store[si, ti] = a[si, ti], b[si, ti], d[si, ti]
            for (s, t, j), u, v in relationships(store):
                h = torch.cat([u[0], v[0]])
                c = torch.cat([u[1], v[1]])
                scores = net.detect(h, c).sigmoid()
                left, right = scores.chunk(2, 0)

                def stats(z):
                    peak = z.flatten(1, 2).topk(4, 1).values.mean(1)
                    return [peak, z.mean((1, 2))]

                # Total deficit in the query versus the witness is also
                # represented by extra ink in that witness versus the query.
                agreement = (u[2] * v[2]).sum(1, keepdim=True)
                feats = torch.cat(
                    [agreement, *stats(left), *stats(right), (left - right).abs().mean((1, 2))], 1
                )
                table[s, t, j, start:stop] = feats.numpy()
                maps[s, t, j, start:stop] = np.rint(left.numpy() * 255).astype("u1")
    return table.transpose(0, 3, 1, 2, 4), maps.transpose(0, 3, 1, 2, 4, 5, 6)


def inputs(root, split):
    pick = read(root / "solo-mix/selection.json")
    chosen = pick["chosen"]
    base = root / "solo-compare" / chosen / "val" if split == "val" else None
    studies = [Study(root, split, cut, base) for cut in STYLES]
    assert all(q.back["model"] == pick["validation"][chosen]["model"] for q in studies)
    assert studies[0].sub == studies[1].sub
    imgs = []
    for st in studies:
        src = (st.drafts["front"], st.drafts["vote"], st.guide, st.inv)
        imgs.append(
            np.stack(
                [
                    np.stack([cv2.resize(im, (64, 64), interpolation=cv2.INTER_AREA) for im in seq])
                    for seq in src
                ]
            )
        )
    return studies, np.stack(imgs)


def prepare(root, split, folder):
    start = monotonic()
    studies, im = inputs(root, split)
    assert im.shape[:2] == (2, 4)
    folder.mkdir(parents=True, exist_ok=True)
    primary = np.stack([s.features("vote") for s in studies])
    q = traditional(im)
    file = folder / (split + ".npz")
    assert np.isfinite(q).all()
    np.savez(file, images=im, primary=primary, pairs=q, ids=studies[0].index)
    rec = dict(
        letters=studies[0].sub,
        frames=VIEWS,
        pairs=PARTS,
        split=split,
        generator=studies[0].back["model"],
        generated=[hash_of(s.dest / "manifest.json") for s in studies],
        constructed=[hash_of(s.src / "manifest.json") for s in studies],
        sha=hash_of(file),
    )
    file.with_suffix(".json").write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    print(root, split, len(rec["letters"]), q.shape, round(monotonic() - start, 1), flush=True)


def score(root, split, net, folder):
    start = monotonic()
    file = folder / (split + ".npz")
    meta = read(file.with_suffix(".json"))
    assert hash_of(file) == meta["sha"]
    with np.load(file) as z:
        im = z["images"]
    cfg = read(net / "config.json")
    data = read(net.parent / "witness-data/config.json")
    assert cfg["source"] == hash_of(net.parent / "witness-data/config.json")
    assert not set(data["chars"]) & set(meta["letters"])
    stamp = hash_of(net / "model.safetensors")
    q, m = neural(im, net)
    assert np.isfinite(q).all()
    out = folder / (split + "-net.npz")
    np.savez_compressed(out, features=q, maps=m)
    assert hash_of(net / "model.safetensors") == stamp
    out.with_suffix(".json").write_text(
        json.dumps(dict(net=stamp, sha=hash_of(out), source=meta["sha"]), indent=1) + "\n"
    )
    print(root, split, "compared", q.shape, round(monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--split", choices=["val", "test"], nargs="+", default=["val", "test"])
    p.add_argument("--net", type=Path)
    p.add_argument("--prepare", action="store_true")
    a = p.parse_args()
    if not (a.prepare or a.net):
        p.error("supply --prepare or --net")
    folder = a.out or a.root / "witness-input"
    for split in a.split:
        if a.prepare:
            prepare(a.root, split, folder)
        if a.net:
            score(a.root, split, a.net, folder)
