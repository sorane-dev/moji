"""Describe each *observed* endpoint before loading the blind answer.

A candidate has two kinds of evidence. The spatial network localizes the
endpoint before looking at the old one. A second stage can compare both
locations with the visible pen neighbourhood, in the damaged program only.
"""

import argparse
from pathlib import Path
from time import monotonic

import numpy as np
from comparison import read
from extent_data import GROUP, PIXEL, SIDE, WIDTH, geometry, load, population
from extent_net import MODES, infer, location, selected
from metrics import save_json
from prepare import digest
from scipy.special import softmax

TRIALS = (
    "validation",
    "validation-mixed",
    "validation-short",
    "validation-long",
    "validation-fine",
    "peer",
    "peer-mixed",
    "gj",
    "test",
    "test-mixed",
    "confirm",
    "confirm-short",
    "reserve512",
    "reserve512-long",
    "peer-short",
    "peer-long",
    "peer-fine",
)
HORIZON = 16.0
CHUNK = 768


def supports(pens, axis, level, k):
    """Coordinates already defined by other strokes of the observed program."""
    junctions = []
    crosses = []
    others = []
    for i, v in enumerate(pens):
        if i == k:
            continue
        t = v.split(":")
        if int(t[0]) % 100 not in (1, 2, 3, 4, 6, 7) or len(t) not in (7, 9, 11):
            continue
        a, b, c, d = map(float, (t[3 + axis], t[4 - axis], t[-2 + axis], t[-1 - axis]))
        for coord, perp in ((a, b), (c, d)):
            if abs(perp - level) < 1.5:
                junctions.append(coord)
            elif abs(perp - level) <= 52:
                others.append(coord)
        if (
            int(t[0]) % 100 == 1
            and a == c
            and min(b, d) - 2.0 <= level <= max(b, d) + 2.0
        ):
            crosses.append(a)
    return junctions, crosses, others


def signed_nearest(values, point):
    if not values:
        return HORIZON
    delta = min(values, key=lambda x: abs(x - point)) - point
    return max(-HORIZON, min(delta, HORIZON))


def bindings(programs, info, pred):
    out = np.empty((len(info), 2, 6), np.float32)
    split = [line.split("$") for line in programs]
    for n, (i, k, axis, level, a, b) in enumerate(info):
        pens = split[int(i)]
        if geometry(pens[int(k)]) != (axis, level, a, b):
            raise ValueError("wrong visible line")
        groups = supports(pens, int(axis), level, int(k))
        for d, old in enumerate((a, b)):
            for j, c in enumerate(groups):
                out[n, d, j] = signed_nearest(c, pred[n, d])
                out[n, d, j + 3] = signed_nearest(c, old)
    return out


def evidence(pixels, old, pred, direction):
    """Read the disputed interval, approach and departure in both images."""
    center = WIDTH // 2
    profiles = (
        np.stack(
            [
                pixels[:, :, center - w : center + w].mean(2, dtype=np.float32)
                for w in (1, 3, 6)
            ],
            2,
        )
        / 255.0
    )
    # Contrast between the external master and the line-free context.
    ref, other = profiles[:, 0], profiles[:, 1]
    planes = np.concatenate((ref, other, ref - other, ref * (1.0 - other)), 1)

    def measure(x):
        idx = np.floor(x / PIXEL).astype(int)
        r, c = np.indices(planes.shape[:2])
        values = planes[r[:, :, None], c[:, :, None], idx[:, None, :].clip(0, SIDE - 1)]
        return values * ((x >= 0) & (x < SIDE * PIXEL))[:, None, :]

    positions = old[:, None] + (pred - old)[:, None] * np.linspace(0.1, 0.9, 13)
    area = measure(positions)
    fields = [area.mean(2), area.std(2), area.min(2), area.max(2)]
    for t in (old, pred):
        step = t[:, None] + direction[:, None] * np.arange(-10, 11)
        q = measure(step)
        near = q[:, :, 3:9].mean(2)
        far = q[:, :, 12:18].mean(2)
        fields.extend((near, far, near - far, q[:, :, 8:13].mean(2)))
    return np.column_stack(fields)


def local(logits, info, images, key):
    n = len(info)
    pos, mass = location(logits)
    old = info[:, 4:6]
    orient = np.array([-1, 1])
    grid = (np.arange(SIDE) + 0.5) * PIXEL
    dist = np.abs(old[:, :, None] - grid)
    gap = np.abs(pos[:, :, None] - grid)
    p = softmax(logits.astype(np.float64), -1)

    def approach(x, d):
        return (p * (x < d)).sum(-1)

    delta = (pos - old) * orient
    error = np.abs(delta)
    entropy = -(p * np.log(p + 1e-16)).sum(-1)
    best = (p.argmax(-1) + 0.5) * PIXEL
    fields = [
        mass,
        delta,
        error,
        np.abs(best - pos),
        p.max(-1),
        entropy,
        (p @ grid - pos) * orient,
        np.broadcast_to(info[:, 2:3], pos.shape),
        np.broadcast_to(old[:, 1:] - old[:, :1], pos.shape),
    ]
    for radius in (1.5, 3.0, 5.0, 8.0, 13.0):
        a = approach(dist, radius)
        b = approach(gap, radius)
        fields.extend((a, b, np.log((b + 1e-10) / (a + 1e-10))))
    current = approach(dist, 2.75)
    score = np.log((mass + 1e-10) ** 2 / (current + 1.0e-10)) - entropy * 0.4
    fields.extend(
        [score, score[:, ::-1], delta[:, ::-1], mass[:, ::-1], entropy[:, ::-1]]
    )
    shape = np.stack(fields, 2)
    if key != "context":
        cue = np.stack(
            [
                evidence(images, old[:, k], pos[:, k], np.full(n, j))
                for k, j in enumerate(orient)
            ],
            1,
        )
        shape = np.concatenate([shape, cue], 2)
    return pos, score, shape.astype(np.float32)


def observation(raw, info, valid, programs, logits, key):
    if (
        key not in MODES
        or logits.shape != (len(info), 2, SIDE)
        or not np.isfinite(logits).all()
        or valid.shape != (len(info),)
        or raw.shape != (len(info), 2, WIDTH, SIDE)
    ):
        raise ValueError("invalid line predictions")
    pieces = []
    for j in range(0, len(info), CHUNK):
        sl = slice(j, j + CHUNK)
        pieces.append(local(logits[sl], info[sl], raw[sl], key))
    pos, score, x = (np.concatenate(v) for v in zip(*pieces, strict=True))
    links = bindings(programs, info, pos)
    x = np.concatenate((x, links, np.abs(links)), 2)
    if not all(np.isfinite(a).all() for a in (pos, score, x)):
        raise ValueError("nonfinite endpoint evidence")
    return {
        "pos": pos,
        "score": score,
        "x": x,
        "links": links,
        "info": info,
        "valid": valid,
    }


def contract(root, key, part, epoch):
    p = root / GROUP / part
    return {
        "images": digest(p / "index.json"),
        "model": digest(root / GROUP / key / "selection.json"),
        "prediction": digest(p / f"{key}-{epoch}.json"),
        "mode": key,
        "epoch": epoch,
        "part": part,
        "span": HORIZON,
        "version": 1,
    }


def path(root, part, key):
    return root / GROUP / part / f"sites-{key}.npz"


def create(root, key, part):
    start = monotonic()
    p = path(root, part, key)
    if p.with_suffix(".json").is_file():
        read_sites(root, key, part)
        return
    epoch = selected(root, key)
    logits = infer(root, key, part, epoch)
    raw, info, ok, ids = load(root, part)
    items, lines, _, _ = population(root, part)
    if [v["id"] for v in items] != ids:
        raise ValueError("wrong line identities")
    features = observation(raw, info, ok, lines, logits, key)
    with p.open("xb") as w:
        np.savez(w, **features)
    save_json(
        p.with_suffix(".json"),
        {
            "config": contract(root, key, part, epoch),
            "sites": digest(p),
            "ids": len(ids),
        },
    )
    print(key, part, features["x"].shape, round(monotonic() - start, 2), flush=True)


def read_sites(root, key, part):
    p = path(root, part, key)
    meta = read(p.with_suffix(".json"))
    if meta["config"] != contract(root, key, part, selected(root, key)) or meta[
        "sites"
    ] != digest(p):
        raise ValueError("stale endpoint cache")
    with np.load(p, allow_pickle=False) as data:
        return {k: data[k] for k in data.files}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("key", choices=MODES)
    p.add_argument("--parts", choices=TRIALS, nargs="+", default=TRIALS)
    a = p.parse_args()
    for part in a.parts:
        create(a.root, a.key, part)
