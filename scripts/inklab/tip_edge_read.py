"""Compare the exposed faces of a stroke from several directions.

The 32-letter sheet is the only printed input. Its observed strokes are a
small, unordered memory, partitioned by role. No font or letter IDs are
passed to the network. A paired source is always a draft of that same
practice letter. Independent query targets never enter the memory.
"""

from pathlib import Path

import numpy as np
import torch
from tip_exchange import DEV, KNOWN
from tip_matrix import Matrix, format_query
from tip_serif import decode
from tip_serif_path import wing

SLOPES = [-0.32, -0.12, 0.0, 0.12, 0.32]
FEATURES = 12


def details(path, f):
    """Support positions and spans. The coordinate frame follows the stem."""
    x, y = path.transpose(2, 0, 1)
    w = f[:, 3]
    d = f[:, 2]
    h = -y.min(1) - w * 0.5
    a = y.max(1) - w * 0.5
    reach = x.max(1)
    j = np.arange(len(x))
    top = x[j, y.argmin(1)]
    toe = x[j, y.argmax(1)]
    profiles = []
    for slope in SLOPES:
        p = x + y * slope
        q = np.exp((p - p.max(1, keepdims=True)) / 2)
        q /= q.sum(1, keepdims=True)
        profiles.append((q * y).sum(1))
    dx = reach[:, None] - x
    mass = np.exp(-dx / 5)
    mass /= mass.sum(1, keepdims=True)
    spread = np.sqrt((mass * (y - (mass * y).sum(1, keepdims=True)) ** 2).sum(1))
    k = np.column_stack(
        [
            h / 36,
            a / 36,
            (reach - d) / 30,
            (reach - top) / 90,
            (reach - toe) / 90,
            wing(path, w) / 2400,
            spread / 20,
            np.column_stack(profiles) / 45,
        ]
    )
    assert k.shape[1] == FEATURES
    return np.clip(k, -5, 5).astype(np.float32)


def draft(m, d, field):
    work = []
    for start in range(0, len(d[field]), 4096):
        s = slice(start, start + 4096)
        f = d["f"][s]
        path = decode(m, d[field][s], f)
        work.append(details(path, f))
    return np.vstack(work)


def examples(m, d):
    source = draft(m, d, "z")
    ref = details(d["goal"], d["g"])
    key = np.c_[d["x"][:, :16], d["z"]]
    value = np.c_[
        format_query(d["g"], d["kind"]),
        d["code"],
        d["code"] - d["z"],
        ref,
        ref - source,
    ]
    return key, value


def features(m, d):
    return np.c_[d["x"], d["z"], d["old"], draft(m, d, "old")]


def banks(m, records, device):
    rows = [examples(m, d) for d in records]
    segments = []
    for rec, (k, v) in zip(records, rows):
        for i in range(4):
            ok = rec["kind"] == i
            assert ok.sum() >= 4
            segments.append(np.column_stack([k[ok], v[ok]]))
    width = max(map(len, segments))
    blocks = np.zeros((len(segments), width, segments[0].shape[1]), np.float32)
    mask = np.zeros((len(segments), width), bool)
    for j, item in enumerate(segments):
        blocks[j, : len(item)] = item
        mask[j, : len(item)] = True
    return (torch.tensor(blocks, device=device), torch.tensor(mask, device=device))


def read(folder, name):
    with np.load(Path(folder) / (name + ".npz"), allow_pickle=False) as d:
        return dict(d)


class Table:
    def __init__(self, root, device):
        self.m = Matrix(root)
        folder = root / "nibs/edge"
        group = {}
        inputs, goals, widths, roles = [], [], [], []
        support = []
        start = 0
        self.names = KNOWN + DEV
        for i, name in enumerate(self.names):
            d = read(folder, name)
            support.append(read(folder, name + "-control"))
            k, part = d["kind"], d["split"]
            assert (np.isin(part, [0, 1])).all()
            if name in DEV:
                assert part.min() == 1
            inputs.append(features(self.m, d))
            goals.append(d["goal"])
            widths.append(np.c_[d["f"][:, 2:4], d["g"][:, 3]])
            roles.append(4 * i + k)
            for j in range(4):
                for subset in [1] if name in DEV else [0, 1]:
                    idx = np.flatnonzero((k == j) & (part == subset)) + start
                    assert len(idx)
                    group.setdefault(subset + int(name in DEV), []).append(idx)
            start += len(k)
        self.data = tuple(
            torch.tensor(
                np.concatenate(a),
                device=device,
                dtype=torch.long if a is roles else torch.float32,
            )
            for a in (inputs, roles, widths, goals)
        )
        self.bank = banks(self.m, support, device)
        self.ids = group
        self.device = device
        self.count = {k: sum(map(len, ids)) for k, ids in group.items()}
        assert sum(self.count.values()) == start
        for j, ids in group.items():
            size = max(map(len, ids))
            pool = np.array([np.pad(a, (0, size - len(a)), mode="wrap") for a in ids])
            setattr(self, f"pool_{j}", (pool, np.array(list(map(len, ids)))))

    def sample(self, rng, subset, n):
        pool, length = getattr(self, f"pool_{subset}")
        g = rng.integers(len(length), size=n)
        col = (rng.random(n) * length[g]).astype(np.int64)
        return pool[g, col]

    def batch(self, indices):
        idx = torch.as_tensor(indices, device=self.device)
        return [a[idx] for a in self.data]
