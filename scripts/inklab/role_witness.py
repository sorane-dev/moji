"""Preserve stroke phase with a central example for each observed role.

The table contains a small impression of a *different, whole* training
character, never a cutout. Its centrality is the sum of normalized inner
products with other whole characters sharing that role. The target example
is omitted both as a candidate and in the computation of the center.
"""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image

from role_data import GRID, Lexicon, Pieces, keys, reduce
from sources import ROOT, hash_of


def representatives(indices, v):
    n = len(indices)
    feat = v[indices]
    score = feat @ feat.T
    total = score.sum(1)
    primary = indices[np.argmax(total)]
    # The contribution of query i to every candidate j must vanish. It is
    # insufficient to merely remove i from the full-data sorted list.
    scores = total[None, :] - score
    np.fill_diagonal(scores, -np.inf)
    k = min(3, n - 1)
    winners = np.argsort(-scores, axis=1, kind="stable")[:, :k]
    if k == 0:
        out = np.full((n, 3), -1, dtype=int)
    else:
        out = indices[winners[:, np.arange(3) % k]]
    assert not (indices[:, None] == out).any()
    if k >= 2 and n > 10:
        i = n // 3
        other = feat[np.arange(n) != i].sum(0)
        truth = feat @ other
        if np.max(abs(truth[np.arange(n) != i] - scores[i, np.arange(n) != i])) > 2.0e-5:
            raise ValueError("invalid exclusion")
    return primary, out


def write(root):
    start = time.monotonic()
    out = root / "role-witness"
    out.mkdir(exist_ok=True)
    data = Pieces(root)
    lex = Lexicon(root)
    rows = data.rows["train"]
    codes = np.array([data.index[c] for c, q, j in rows])
    y = np.empty((len(rows), 2, GRID, GRID, 2), np.uint8)
    for j in range(0, len(y), 192):
        pos = slice(j, j + 192)
        batch = reduce(data, codes[pos])
        batch[..., 0] *= 255.0
        batch[..., 1] = batch[..., 1] * 96 + 128.0
        y[pos] = np.rint(batch).clip(0, 255).astype("uint8")
    print("reduced", len(y), round(time.monotonic() - start, 1), flush=True)
    # Rank with a coarser, two-cut pooled descriptor. No box or estimated
    # component identity map is used for ranking or for the stored exemplar.
    descriptors = (
        y[..., 0].reshape(len(y), 2, 32, 2, 32, 2).mean((1, 3, 5)).reshape(len(y), -1) / 255.0
        - 0.20
    )
    descriptors /= np.linalg.norm(descriptors, axis=1, keepdims=True).clip(0.01)
    by = defaultdict(list)
    for j, (_, q, _) in enumerate(rows):
        for k, key in enumerate(keys(q)[1:]):
            by[(k, lex.index[key])].append(j)
    picks = np.full((len(rows), 2, 3), -1, np.int32)
    selected = np.full(len(lex.index), -1, np.int32)
    for (side, idx), ids in by.items():
        ix = np.asarray(ids)
        selected[idx], picks[ix, side] = representatives(ix, descriptors)
    assert np.sum(selected < 0) == 2
    assert np.all(picks != np.arange(len(rows))[:, None, None])
    benchmark = {c for split, group in data.rows.items() if split != "train" for c, q, j in group}
    assert not benchmark & {c for c, q, j in rows}
    # Only the compact lexicon is needed for inference. Full observations
    # and leave-one-out candidate lists are training-time files.
    chosen = y[selected.clip(0)]
    chosen[selected < 0] = 0
    letters = np.array([rows[i][0] if i >= 0 else "" for i in selected])
    np.savez(out / "table.npz", examples=chosen, letters=letters, selected=selected)
    np.save(out / "records.npy", y)
    np.save(out / "picks.npy", picks)
    cfg = dict(
        n=len(rows),
        terms=len(by),
        grid=GRID,
        lexicon=lex.version,
        rows=hash_of(data.folder / "ids.json"),
        table=hash_of(out / "table.npz"),
        picks=hash_of(out / "picks.npy"),
    )
    (out / "config.json").write_text(json.dumps(cfg, indent=1) + "\n")
    print(cfg, round(time.monotonic() - start, 1), flush=True)
    table = []
    for s in ["⿰口貝", "⿱口貝", "⿰日月", "⿱日月", "⿰木木", "⿱木木"]:
        ids = lex.ids(s)[1:]
        print(s, letters[list(ids)], flush=True)
        table.append(np.hstack([chosen[i, k, :, :, 0] for k in (0, 1) for i in ids]))
    Image.fromarray(255 - np.vstack(table)).resize((512, 768), Image.Resampling.BICUBIC).save(
        out / "audit.png"
    )


class Witness:
    def __init__(self, root, lex):
        self.lex = lex
        path = root / "role-witness"
        cfg = json.loads((path / "config.json").read_text())
        if cfg["lexicon"] != lex.version:
            raise ValueError("用例辞書の版が一致しません")
        self.version = cfg["table"]
        with np.load(path / "table.npz") as x:
            self.data = x["examples"]
            self.letters = x["letters"]

    def query(self, formulas):
        idx = np.asarray([self.lex.ids(q)[1:] for q in formulas])
        return self.data[idx], self.letters[idx]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    write(**vars(parser.parse_args()))
