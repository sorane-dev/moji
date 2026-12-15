"""A reference panel and a set of *different* kana to be designed.

In every training episode the target cut and its related weights/series
are excluded from the candidate bank. No learned face or letter identifier.
Each example can also be prepared from scans at 128 pixels per em.
"""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np

from atlas_style import Style, BLOCKS, describe, distances
from kana_data import (
    PANEL,
    SEQUENCE,
    index,
    properties,
    positions,
    read,
    family,
    REF,
    KREF,
    QUERY,
    HIRA,
    KATA,
)
from kana_rules import script, weights
from metrics import topology
from sources import ROOT, hash_of

PLATES = dict(four="ウへきル", kanji=REF, kana=KREF, both=REF + KREF)
DOMAIN = "kana-proof"
GRAMMAR = ("kanji", "hiragana", "katakana")


def write(path, entries):
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=1, allow_nan=False) + "\n")


def read_json(file):
    return json.loads(file.read_text())


def signature(rule):
    # Printed properties of a character averaged over the training panel.
    # The target-specific shape and typography are deliberately unavailable.
    def normalize(x):
        return (x - x.mean(0)) / np.maximum(0.0001, x.std(0))

    letters = np.eye(3)[[script(c) for c in SEQUENCE]]
    return (
        np.column_stack(
            (letters, normalize(rule.mean[:, :10]), normalize(np.log(rule.scale[:, :10])))
        )
        .clip(-3.5, 3.5)
        .astype("f")
    )


def make_example(style, letters, images):
    ids = index(letters)
    data = style.data
    x = properties(images)
    desc = describe(images, x, style.rules, ids)
    bank = {name: data[name][:, ids] for name in BLOCKS}
    d = distances(bank, desc) / np.maximum(data["scale"][None, ids], 1.0e-5)
    return (style.rules.whiten(x, ids).astype("f"), d.astype("f"))


def build(root):
    folder = root / DOMAIN
    folder.mkdir(exist_ok=True, parents=True)
    style = Style(root)
    table = style.data
    bank = {k: table[k] for k in BLOCKS}
    t = PANEL["train"]
    group = np.array(list(map(family, t)))
    related = group[:, None] == group
    assert set(group).isdisjoint(
        {family(n) for split in ["val", "test", "final"] for n in PANEL[split]}
    )
    samples = read(root)
    cuts = positions("train")
    assert len(cuts) == len(table["properties"])
    support = []
    target = []
    distance = []
    structure = []
    for split in ("train", "val"):
        for i, idx in enumerate(positions(split)):
            tiles = samples[idx]
            if split == "train":
                features = {k: v[i] for k, v in bank.items()}
                z = style.rules.whiten(table["properties"][i], index(SEQUENCE))
                dif = distances(bank, features) / table["scale"].clip(0.00001)
            else:
                z, dif = make_example(style, SEQUENCE, tiles)
            target.append(z)
            distance.append(dif)
            structure.append(np.stack([topology(t >= 128) for t in tiles]))
        support.extend(PANEL[split])
    contrast = np.asarray(distance, dtype="f")
    z = np.stack(target).astype("f")
    topo = np.stack(structure).astype("i")
    agree = (topo[:, None] == topo[None, : len(t)]).all(-1)
    bank_prior = weights(t)
    # z is the actual physical measurement divided by the character's
    # train-only deviation. The bank and unseen panel have distinct rows.
    assert z.shape[1:] == (len(SEQUENCE), 26)
    assert contrast.shape == (len(support), len(t), len(SEQUENCE), 6)
    assert np.isfinite(contrast).all() and np.isfinite(z).all()
    assert np.array_equal(
        np.diagonal(agree[: len(t)], axis1=0, axis2=1), np.ones((len(SEQUENCE), len(t)))
    )
    file = folder / "faces.npz"
    np.savez(
        file,
        z=z,
        signature=signature(style.rules),
        distance=contrast,
        structure=agree,
        related=related,
        prior=bank_prior.astype("f"),
        strength=table["strength"].astype("f"),
    )
    banks = dict(
        version=1,
        labels=SEQUENCE,
        syntax=GRAMMAR,
        train=t,
        groups=group.tolist(),
        validation=PANEL["val"],
        panels=PLATES,
        target=QUERY,
        sha=hash_of(file),
        metric=hash_of(root / "kana-atlas/style.json"),
        raw_sha=hash_of(root / "kana/ink.npy"),
    )
    write(folder / "faces.json", banks)
    print(
        "candidate bank",
        len(t),
        len(set(group)),
        "families",
        contrast.shape,
        np.quantile(contrast, [0, 0.01, 0.5, 0.95, 0.99, 1]).round(4),
        flush=True,
    )


class Data:
    def __init__(self, root, device):
        import torch

        folder = root / DOMAIN
        self.cfg = read_json(folder / "faces.json")
        self.digest = hash_of(folder / "faces.json")
        assert self.cfg["sha"] == hash_of(folder / "faces.npz")
        assert self.cfg["train"] == PANEL["train"] and self.cfg["labels"] == SEQUENCE
        assert self.cfg["validation"] == PANEL["val"] and self.cfg["target"] == QUERY
        with np.load(folder / "faces.npz") as f:
            values = dict(f)
        self.prior = values["prior"].astype(float)
        self.prior /= self.prior.sum()
        self.dev = device
        self.n = len(self.prior)
        for k, v in values.items():
            setattr(
                self,
                "log_prior" if k == "prior" else k,
                torch.as_tensor(np.log(v) if k == "prior" else v, device=device),
            )
        self.bank = self.z[: self.n]
        self.excluded = values["related"]
        self.kana = index(HIRA + KATA)
        self.cjk = index(REF)

    def sample(self, rng, batch, nout):
        # A query letter never appears in its own context. Some panels are
        # deliberately one script only to test transfer to the other one.
        style = int(rng.choice(4, p=[0.14, 0.3, 0.28, 0.28]))
        sets = [self.cjk, self.kana, np.arange(len(SEQUENCE)), self.kana]
        pool = sets[style]
        size = int(
            rng.choice([1, 2, 4, 6, 8, 12, 16], p=[0.11, 0.14, 0.26, 0.09, 0.17, 0.05, 0.18])
        )
        if style == 3:
            pool = pool[: len(HIRA)] if rng.random() < 0.5 else pool[len(HIRA) :]
        refs = pool[np.argsort(rng.random((batch, len(pool))), axis=1)[:, :size]]
        order = rng.random((batch, len(SEQUENCE)))
        order[:, : len(REF)] = 3
        order[np.arange(batch)[:, None], refs] = 4
        tests = order.argsort(1)[:, :nout]
        faces = rng.choice(self.n, batch, p=0.68 * self.prior + 0.32 / self.n)
        mask = self.excluded[faces].copy()
        mask |= rng.random(mask.shape) < rng.uniform(0.0, 0.28, size=(batch, 1))
        if mask.all(1).any():
            mask[mask.all(1)] = self.excluded[faces[mask.all(1)]]
        return self.rows(faces, refs, tests, mask)

    def tensors(self, *args):
        import torch

        return tuple(torch.as_tensor(x, device=self.dev) for x in args)

    def rows(self, faces, refs, tests, blocked):
        k, r, q, mask = self.tensors(faces, refs, tests, blocked)
        donor = self.bank.transpose(0, 1)
        rd = self.distance[k[:, None], :, r]
        actual = self.z[k[:, None], r]
        obs = actual[:, :, None] - donor[r]
        target = donor[q]
        prior = self.log_prior[None].expand(len(faces), -1).masked_fill(mask, -1.0e4)
        inp = (obs, rd, self.signature[r], self.signature[q], target, prior)
        y = self.z[k[:, None], q]
        match = self.structure[k[:, None], :, q]
        dist = self.distance[k[:, None], :, q]
        return inp, (y, match, dist)

    def validation(self, letters):
        cases = len(PANEL["val"])
        return self.rows(
            np.arange(self.n, self.n + cases),
            np.tile(index(letters), (cases, 1)),
            np.tile(index(QUERY), (cases, 1)),
            np.zeros((cases, self.n), bool),
        )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    build(parser.parse_args().root)
