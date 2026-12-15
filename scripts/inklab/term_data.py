"""Learn local editing across disconnected alternatives on *other* letters.

One sample per join on a periodic cubic. Each output head is a training
style. Only a subset of their displacements is observed at a given join.
Use features from the neutral shape only, without a letter or form index.
"""

from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from scipy.ndimage import map_coordinates

from kana_data import PANEL, QUERY, index
from kana_fit import Library, KANA, FOLDER
from kana_lens import Lens, stamps
from kana_rules import TypeRules
from panel_context import write
from sources import ROOT, hash_of

VALID = "えすはひやアイケスヨ"
TRAIN = "".join(c for c in KANA if c not in VALID + QUERY)
DOMAIN = "terminal"
SAMPLE = np.array([1.2, 2.4, 4.0, 6.4, 9.2, 13.0, 18.0, 25.0, 36.0])
CHANNELS = ["displacement", "detail", "next", "previous"]


def sample(x):
    """Sample the cubic ring on each side at fixed arc distances."""
    t = np.arange(12) / 12.0
    b = np.stack(((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t**2 * (1 - t), t**3), -1)
    p = np.concatenate([x, np.roll(x[:, :1], -1, axis=0)], 1)
    v = (b @ p).reshape(-1, 2)
    arc = np.r_[0.0, np.linalg.norm(np.roll(v, -1, 0) - v, axis=1).cumsum()]
    d = np.arange(0, len(v), len(t))
    coords = arc[d, None, None] + np.array([-1.0, 1.0])[None, :, None] * SAMPLE
    value = np.stack([np.interp(coords, arc[:-1], u, period=arc[-1]) for u in v.T], -1)
    return (value - x[:, 0, None, None]) / SAMPLE[None, None, :, None], arc[d], arc[-1]


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1.0e-7)


def response(x):
    return np.stack((x[:, :, 1] - x[:, :, 0], np.roll(x[:, :, 2], 1, axis=1) - x[:, :, 0]), axis=2)


def transform(pairs, axis):
    a = np.stack([axis, np.stack([-axis[:, 1], axis[:, 0]], axis=1)], 1)
    return np.einsum("n...d,nkd->n...k", pairs, a)


def analyze(curve, steps, ink, corner):
    # Use a robust tangent where the two immediate directions approach a
    # cusp. Predict both handles of the same knot in a common frame.
    offsets, s, L = sample(curve)
    axis = unit((offsets[:, 1, :4] - offsets[:, 0, :4]).mean(1))
    bad = np.linalg.norm(axis, axis=1) < 0.5
    axis[bad] = np.array([1.0, 0.0])
    pin = curve[:, 0]
    n = len(pin)
    arms = response(curve[None])[0]
    spread = np.linalg.norm(arms, axis=2)
    lengths = (np.roll(s, -1) - s) % L
    context = np.column_stack(
        [pin / 64.0 - 1.0, axis, corner, spread / 3.0, lengths / 10.0, np.roll(lengths, 1) / 10.0]
    )
    delta = np.abs(s[:, None] - s)
    distance = np.minimum(delta, L - delta)
    blur = np.exp(-0.5 * (distance / 10.0) ** 2) * (lengths + np.roll(lengths, 1))[None]
    blur /= blur.sum(1, keepdims=True)
    movement = steps[:, :, 0]
    detail = movement - blur @ movement
    change = response(steps)
    scale = np.sqrt(2.3 / (1.0 + spread))
    y = np.concatenate(
        (movement[:, :, None], detail[:, :, None], change * scale[None, :, :, None]), axis=2
    ).transpose(1, 0, 2, 3)
    turn = (unit(offsets[:, 0]) * unit(offsets[:, 1])).sum(-1)
    # A soft evaluation mask for a boundary that turns around a tip.
    # It includes some serif or sharply folded corners, irrespective of pen order.
    tip = turn[:, 2:6].mean(1) > -0.05
    # Local occupancy on concentric rings. Sample in the common frame
    # and in the reading direction (front/back of broad nib).
    theta = np.arange(16) * np.pi / 8.0
    beta = np.arctan2(axis[:, 1], axis[:, 0])
    values = []
    for angle in [theta[None] + beta[:, None], np.broadcast_to(theta, (n, len(theta)))]:
        v = np.stack([np.cos(angle), np.sin(angle)], 2)
        z = (
            pin[:, None, None]
            - 0.5
            + v[:, None] * np.array([2.0, 4.0, 7.0, 11.0, 18.0, 26.0])[None, :, None, None]
        )
        values.append(map_coordinates(ink, [z[..., 1], z[..., 0]], order=1).reshape(n, -1))
    local = np.column_stack(
        [
            context,
            unit(arms).reshape(n, -1),
            offsets.reshape(n, -1),
            transform(offsets, axis).reshape(n, -1),
            turn,
        ]
    )
    return dict(x=local, patch=np.column_stack(values), axis=axis, y=y, tip=tip, scale=scale)


def build(root):
    assert set(TRAIN + VALID + QUERY) == set(KANA) and len(TRAIN + VALID + QUERY) == len(KANA)
    lib = Library(root)
    r = TypeRules.load(root)
    lens = Lens(root / FOLDER)
    dest = root / DOMAIN
    dest.mkdir(exist_ok=True)
    allrows = []
    manifest = {}
    cur = 0
    for c in KANA:
        g = r.mean[index(c)[0]]
        for item in lib.forms[c]:
            tag = item["tag"]
            b = lib.controls[tag]
            x = lib.draft(item, np.zeros(len(b) - 1), g)
            ink = lens.scan(x, item["lengths"])[1]
            sizes = item["lengths"]
            # This is the learned displacement in the common registration,
            # not an attribution of pen trajectories to the author.
            d = np.einsum("ik,knsd->insd", lib.codes[tag], b[1:]) * (128 * np.exp(g[3:5]))
            moves = np.zeros((len(PANEL["train"]), *x.shape))
            moves[item["sources"]] = d
            mask = np.zeros(len(moves))
            mask[item["sources"]] = 1.0
            corners = np.zeros(len(x))
            corners[item["corners"]] = 1.0
            manifest[tag] = [cur, cur + len(x)]
            start = 0
            for i, length in enumerate(sizes):
                sub = slice(start, start + length)
                table = analyze(x[sub], moves[:, sub], ink, corners[sub])
                table.update(
                    mask=np.broadcast_to(mask, (length, len(mask))),
                    hole=np.full(length, i >= item["signature"][0]),
                    letter=np.full(length, KANA.index(c)),
                    form=np.full(length, len(manifest) - 1),
                )
                allrows.append(table)
                cur += length
                start += length
    batched = {k: np.concatenate([v[k] for v in allrows]).astype("<f4") for k in allrows[0]}
    file = dest / "examples.npz"
    assert np.allclose(batched["y"].mean(1), 0.0, atol=1e-5)
    np.savez_compressed(file, **batched)
    groups = dict(train=TRAIN, validation=VALID, query=QUERY)
    stats = {}
    for key, text in groups.items():
        mask = np.isin(batched["letter"], [KANA.index(c) for c in text])
        flags = batched["mask"][mask]
        y = batched["y"][mask]
        stats[key] = dict(
            knots=int(mask.sum()),
            observed=int(flags.sum()),
            turns=int(batched["tip"][mask].sum()),
            sigma=np.sqrt(np.sum(y**2, (0, 1, 3)) / (2 * flags.sum())).tolist(),
        )
        print(key, text, stats[key], flush=True)
    write(
        dest / "examples.json",
        dict(
            source=lib.stamp,
            engine=stamps(),
            faces=PANEL["train"],
            sequence=KANA,
            letters=groups,
            classes=manifest,
            channels=CHANNELS,
            sets=stats,
            archive=hash_of(file),
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    build(p.parse_args().root)
