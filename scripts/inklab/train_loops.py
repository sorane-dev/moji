"""Fit both outline regressions from the held-in compound glyphs only."""

import argparse
import json
from pathlib import Path
from time import monotonic

import numpy as np

from loop_features import Context
from loop_model import fit, compact, ridge
from loop_templates import Bank
from loop_prior import open_guess
from sources import ROOT, hash_of
from pieces_data import STYLES
from tree_data import Corpus
from tree_ridge import Vocabulary


def guide_field(root, style):
    raw, ids = open_guess(root, "compose")
    keep = np.zeros(len(raw), bool)
    keep[ids] = True
    field = np.zeros((len(raw), 64, 64), np.float32)
    for j in range(0, len(ids), 256):
        i = ids[j : j + 256]
        z = raw[i, STYLES.index(style)].reshape(len(i), 64, 2, 64, 2)
        field[i] = z.mean((2, 4), dtype=np.float32)
    return field, keep


def inspect(context, group):
    # A descriptive diagnostic within training data. Each label's
    # complete topology is given, so this is not a generation score.
    n = group.count
    m = group.values.shape[1]
    if n < 24 or m < 12:
        return None
    rng = np.random.default_rng(88932 + group.group)
    ix = rng.permutation(n)
    v, t = ix[: round(n * 0.2)], ix[round(n * 0.2) :]
    center = group.values[t].mean(0)
    y = (group.values - center).reshape(n, -1)
    x = context.training(group).astype(float)
    x -= x[t].mean(0)
    z = x[v] @ ridge(x[t], y[t])

    def err(a):
        return np.sqrt(np.sum(((y[v] - a) / 0.128) ** 2, 1) / m)

    random = np.random.default_rng(group.group).permutation(z, 0)
    return np.c_[err(0), err(z), err(random)]


def train(root, style):
    start = monotonic()
    c = Corpus(root)
    reg = Vocabulary(c.rows["train"])
    bank = Bank(root, style, c)
    ctx = Context(root, style, bank)
    folder = root / "loop-model" / style
    folder.mkdir(exist_ok=True, parents=True)
    data = []
    papers = []
    table = []
    debug = []
    guide, valid = guide_field(root, style)
    print("prepared", style, round(monotonic() - start, 2), flush=True)
    for g in range(len(bank.templates["table"])):
        p = bank.pattern(g)
        x = inspect(ctx, p)
        if x is not None:
            debug.append(x)
        r = fit(bank, p, ctx, guide, valid)
        data.append(r)
        ids = p.ids
        sel = np.argsort(np.abs(p.values - r["center"]).mean((1, 2)))[:6]
        papers.append("".join(reg.records[int(ids[i])][0] for i in sel))
        table.append([p.token, p.slot, len(ids), len(r["axes"])])
        if g % 2500 == 0:
            print(style, g, len(debug), round(monotonic() - start, 1), flush=True)
    check = np.vstack(debug)
    summary = dict(
        n=len(check),
        groups=len(debug),
        means=check.mean(0).tolist(),
        medians=np.median(check, 0).tolist(),
        fields=["group mean", "companion prediction", "permuted"],
    )
    params = compact(data, folder)
    np.save(folder / "context.npy", ctx.mean)
    meta = dict(
        guide=hash_of(root / "tree/model.safetensors"),
        table=table,
        examples=papers,
        entries=reg.entries,
        parameters=params,
        bank=bank.record["sha"],
        source=ctx.signature,
        context=hash_of(folder / "context.npy"),
        support=summary,
    )
    (folder / "config.json").write_text(
        json.dumps(meta, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    print("end", style, summary, round(monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--style", required=True, choices=STYLES)
    train(**vars(p.parse_args()))
