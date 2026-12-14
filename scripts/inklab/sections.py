"""Count runs of ink at many parallel cross sections, before averaging.

TV of a line with white endpoints is twice the number of dark intervals,
integrated over all opacity thresholds. This follows by integrating a
thresholded transition indicator along each adjacent pair of samples.
Keep four longitudinal bands and 32 perpendicular strips per direction.
The operation is nonlinear, so measuring a mean impression loses strokes.
"""

import argparse
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch.nn import functional as F

from role_data import Lexicon, Pieces, make_index, indicator, influence, linear
from sources import ROOT, hash_of


def bands(x):
    """Input ends in 128 x 128, output ends in [2,32,4] (horizontal first)."""

    def one(m):
        # Half the measure at each side of an edge. Pad with paper on both
        # sides, and route exterior edge measurements to the nearest band.
        d = F.pad(m, (1, 1)).diff(dim=-1).abs()
        core = (d[..., :128] + d[..., 1:]).reshape(*m.shape[:-2], 32, 4, 4, 32).sum(
            (-1, -3)
        ) * 0.0625
        b = d[..., [0, -1]].reshape(*m.shape[:-2], 32, 4, 2).sum(-2) * 0.0625
        return core + torch.cat((b[..., :1], b * 0.0, b[..., 1:]), -1)

    return torch.stack([one(x), one(x.transpose(-1, -2))], -3)


def write(root):
    t = time.monotonic()
    dest = root / "role-sections"
    dest.mkdir(exist_ok=True)
    bank = Lexicon(root)
    data = Pieces(root)
    rows = data.rows["train"]
    labels, index, z, count = make_index(rows)
    assert index == bank.index and np.array_equal(count, bank.count)
    assert hash_of(data.folder / "ids.json") == bank.meta["origin"]
    # A small diagnostic that would fail with unpadded edges, averaging
    # before counting, or a confusion between x and y.
    a = torch.zeros(3, 128, 128)
    a[1, :, ::16] = 1
    a[2, :, 2::16] = 1
    s = bands(a)
    assert torch.all(s[0] == 0) and torch.all(s[1:, 0].sum(-1) == 8)
    assert torch.all(bands(torch.ones_like(a)).sum(-1) == 1)
    b = torch.zeros_like(a)
    b[1, :, :30] = 1
    b[2, :, 1:31] = 1
    assert torch.all(bands(b[1:].mean(0))[0].sum(-1) == 1)
    loc = np.array([data.index[c] for c, q, j in rows])
    target = np.empty((len(loc), 2, 2, 32, 4), np.float32)
    source = np.lib.format.open_memmap(
        dest / "dist.tmp", mode="w+", shape=(len(loc), 2, 128, 128), dtype=np.uint8
    )
    for i in range(0, len(loc), 64):
        k = slice(i, i + 64)
        cell = np.stack([v[loc[k]] for v in data.source], 1)
        source[k] = cell[..., 1]
        x = torch.from_numpy(cell[..., 0]).float() / 255
        target[k] = bands(x).numpy()
        if i == 0:
            exact = (
                np.abs(
                    np.diff(cell[..., 0].astype("float32") / 255, axis=-1, prepend=0, append=0)
                ).sum(-1)
                / 2
            )
            np.testing.assert_allclose(
                exact.reshape(len(cell), 2, 32, 4).mean(-1), target[k, :, 0].sum(-1), atol=1.0e-5
            )
    print("counted", len(loc), round(time.monotonic() - t, 1), flush=True)
    with np.load(root / "role-witness/table.npz") as f:
        selection = f["selected"]
    chosen = source[selection.clip(min=0)]
    chosen[selection < 0] = 1
    del source
    (dest / "dist.tmp").replace(dest / "dist.npy")
    p = len(labels)
    x = indicator(z, p)
    solve = linear(x, bank.meta["ridge"])
    gain = influence(solve, z, p)
    y = target.reshape(len(loc), -1)
    estimate = solve(x.T @ y)
    residual = y - estimate[z].sum(1)
    effects = estimate.reshape(p, 2, 2, 32, 4)
    leave = estimate[z] - gain[:, :, None] * residual[:, None]
    same = (leave[:, 1:] + 0.5 * leave[:, :1]).reshape(len(loc), 2, 2, 2, 32, 4)
    np.save(dest / "excluded.npy", same.astype("float16"))
    np.savez_compressed(dest / "table.npz", effects=effects.astype("float16"), sdf=chosen)
    rec = dict(
        lexicon=bank.version,
        witness=hash_of(root / "role-witness/table.npz"),
        version=hash_of(dest / "table.npz"),
        n=len(rows),
        shape=list(same.shape),
        ridge=bank.meta["ridge"],
    )
    (dest / "config.json").write_text(json.dumps(rec, indent=1) + "\n")
    print(rec, "seconds", round(time.monotonic() - t, 1), flush=True)


class Sections:
    def __init__(self, root, lex, examples):
        path = root / "role-sections"
        self.lex = lex
        cfg = json.loads((path / "config.json").read_text())
        if cfg["lexicon"] != lex.version or cfg["witness"] != examples.version:
            raise ValueError("見本の版が一致しません")
        self.version = cfg["version"]
        with np.load(path / "table.npz") as f:
            self.effects = f["effects"]
            self.sdf = f["sdf"]

    def query(self, formulas):
        z = np.asarray([self.lex.ids(q) for q in formulas])
        v = self.effects[z].astype("float32")
        return v[:, 1:] + v[:, :1] * 0.5, self.sdf[z[:, 1:]]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    write(**vars(ap.parse_args()))
