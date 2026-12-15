"""Sample the two sides of a cubic edge, preserving contour ownership.

Rows are contour points, not pixels. Every curve has fixed partners, fixed
tangents in the source, and five sites where black stroke weight and open
space around the stroke can be observed along the normal. The free edge of
the other part and the predicted whole are always sampled independently.
"""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from pieces_data import STYLES
from sources import ROOT, hash_of

SAMPLES = np.array([0.066, 0.25, 0.5, 0.75, 0.934], np.float32)
T = SAMPLES[:, None]
CURVE = np.c_[(1 - T) ** 3, 3 * T * (1 - T) ** 2, 3 * T * T * (1 - T), T**3]
DERIV = np.c_[-((1 - T) ** 2), (1 - T) * (1 - 3 * T), T * (2 - 3 * T), T * T]
SCALE = np.array([-21, -13, -8, -5, -3.5, -2, -1, 0, 1, 2, 3.5, 5, 8, 13, 21], np.float32)
APERTURE = np.array([-7.25, -3.15, -1.34, 0, 1.34, 3.15, 7.25], np.float32)
PATCH = np.array(np.meshgrid(APERTURE, APERTURE)).reshape(2, -1).T
GROUPS = [64, 96, 128, 160, 192, 224, 256, 320, 400]
OBSERVATIONS = (len(PATCH) + len(SAMPLES) * len(SCALE)) * 3


def normalise(z):
    size = np.sqrt(np.square(z).sum(axis=-1, keepdims=True))
    return z / size.clip(0.025), size


def graph(x, anchor, last):
    # Links in cyclic CFF order. Both handles inherit the observation
    # at the curve to which they belong.
    ix = np.arange(len(x), dtype=np.int32)
    first = np.r_[True, last[:-1]]
    if not (last[-1] and np.all(anchor[first])):
        raise ValueError("open contour")
    right = ix + 1
    right[last] = ix[first]
    left = ix - 1
    left[first] = ix[last]
    group = first.cumsum()
    start = np.maximum.accumulate(ix * anchor)
    line = anchor[right[start]]
    end = np.where(line, right[start], right[right[right[start]]])
    assert np.all(anchor[end])
    ai = x[start]
    bi = x[end]
    v = bi - ai
    b = np.where(line[:, None], ai + v / 3, x[right[start]])
    c = np.where(line[:, None], bi - v / 3, x[left[end]])
    u = np.stack((ai, b, c, bi), axis=1)
    vec, d = normalise(v)
    # Directional features at incoming and outgoing line/curve handles.
    angles = []
    for i in (left, right):
        edge, dist = normalise(x[i] - x)
        angles.extend([edge, np.log1p(dist) / 2.0 - 1.0, (dist < 1) * 1.0, (x[i] == x) * 1.0])
    prev = start[left[start]]
    nxt = end
    features = np.column_stack(
        [
            anchor,
            line,
            ix - start,
            vec,
            np.log1p(d) / 2.0 - 1.0,
            anchor[left],
            anchor[right],
            (v == 0),
            *angles,
        ]
    ).astype(np.float32)
    indices = np.column_stack([left, right, prev, nxt, group])
    return u, features, indices


def sites(x, u):
    shape = u.reshape(len(x), 4, 2)
    pos = CURVE @ shape
    tangent, _ = normalise(DERIV @ shape)
    sides = tangent[:, :, [1, 0]] * np.array([-1.0, 1.0], np.float32)
    sections = pos[:, :, None, :] + sides[:, :, None, :] * SCALE[:, None]
    return np.concatenate([x[:, None] + PATCH, sections.reshape(len(x), -1, 2)], axis=1) - 0.5


def observe(x, anchor, last, slot, count, turn, style, fields, guide):
    x = np.asarray(x, np.float32)
    u, feat, index = graph(x, anchor, last)
    position = sites(x, u)
    planes = []
    for plane in [fields[0], fields[1], guide]:
        planes.append(
            cv2.remap(plane, position, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        )
    views = np.stack(planes, axis=-1)
    views[slot:, :, :2] = views[slot:, :, 1::-1].copy()
    views = views.reshape(len(x), OBSERVATIONS)
    assert views.dtype == np.uint8
    return views, measurements(x, slot, count, turn, style, feat), index


def measurements(x, slot, count, turn, style, feat):
    w = np.zeros((len(x), 10), np.float32)
    for j, ch in enumerate([slice(None, slot), slice(slot, None)]):
        low = x[ch].min(0)
        high = x[ch].max(0)
        span = high - low
        w[ch, :2] = (x[ch] - (high + low) * 0.5) / span.clip(3.0) * 2.0
        w[ch, 2:4] = span / 64.0 - 1.0
        w[ch, 4:6] = np.log1p([count[j], count[1 - j]]) * 0.32 - 1.0
        w[ch, 6:] = [j * 2 - 1, int(turn) * 2 - 1, style * 2 - 1, 1 if count[j] > 1 else -1]
    feat = np.column_stack([x / 64.0 - 1.0, w, feat])
    assert np.isfinite(feat).all()
    return feat


def encode(root, style):
    from loop_prior import open_guess

    t = monotonic()
    d = root / "counterform-data" / style
    config = json.loads((d / "config.json").read_text())
    assert config["tree"] == hash_of(root / "loop-data/compose.json")
    assert config["traces"] == hash_of(d / "traces.npz") and config["masks"] == hash_of(
        d / "impressions.npy"
    )
    with np.load(d / "traces.npz") as f:
        nodes, rows, offset = f["points"], f["rows"], f["offset"]
    print(style, len(nodes), len(rows), flush=True)
    sheet = np.load(d / "impressions.npy", mmap_mode="r")
    guide, ids = open_guess(root, "compose")
    assert np.isin(rows[:, 0], ids).all()
    target = STYLES.index(style)
    for j, entry in enumerate(rows):
        i, turn, slot, _, _, n1, n2, _ = entry
        sl = slice(offset[j], offset[j + 1])
        pts = nodes[sl]
        view, features, links = observe(
            pts[:, :2],
            pts[:, 4] > 0,
            pts[:, 5] > 0,
            slot,
            (n1, n2),
            turn,
            target,
            sheet[j],
            guide[i, target],
        )
        if j == 0:

            def alloc(name, cols, dtype):
                return np.lib.format.open_memmap(
                    d / (name + ".npy"), mode="w+", dtype=dtype, shape=(len(nodes), cols)
                )

            pictures = alloc("profile", view.shape[1], np.uint8)
            vectors = alloc("shape", features.shape[1], np.float16)
            edges = alloc("graph", links.shape[1], np.int16)
        pictures[sl] = view
        vectors[sl] = features
        edges[sl] = links
        if j % 3000 == 0:
            print(j, round(monotonic() - t, 1), flush=True)
    for item in (pictures, vectors, edges):
        item.flush()
    version = dict(
        source=hash_of(d / "config.json"),
        files={k: hash_of(d / (k + ".npy")) for k in ("profile", "shape", "graph")},
    )
    (d / "features.json").write_text(json.dumps(version, indent=1) + "\n")
    print(style, version, round(monotonic() - t, 1), flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", choices=STYLES, required=True)
    cv2.setNumThreads(1)
    encode(**vars(p.parse_args()))
