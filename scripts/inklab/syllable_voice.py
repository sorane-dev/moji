"""Recover the concessions for dakuten and handakuten from the training cuts.

The generator has no reference measurements on a voiced syllable. For
each training face we do see plain and voiced forms. Optimize their
registration and transfer the learned local concessions in the browser.
"""

from argparse import ArgumentParser
from pathlib import Path
from time import monotonic
import unicodedata as ud

import numpy as np
import torch

from elastic_curves import Contours, polygon, render
from kana_data import PANEL, files
from marks_data import VOICED, SUPPORT, reference
from marks_fit import recover
from panel_context import write
from print_data import distance, Face
from sources import ROOT, hash_of
from syllable_extra import isolate, DEST


def summary(ink):
    y, x = np.nonzero(ink >= 128)
    if not len(x):
        raise ValueError("empty mark")
    return np.array([min(x), min(y), max(x) + 1, max(y) + 1], dtype=np.float32)


def profile(ink):
    y, x = np.nonzero(ink >= 128)
    right = 127.5 - x
    top = y + 0.5
    return np.array(
        [
            np.min((right + top * k) / np.hypot(1, k))
            for k in [0.0, 0.26, 0.5, 0.8, 1.0, 1.4, 2.0, 3.0, 5.0, 16.0]
        ]
    )


def samples(path):
    book = Contours(path)
    try:
        signs = [render(*polygon(isolate(book, c))[:3]) for c in SUPPORT]
    finally:
        book.close()
    face = Face(path)
    for j, c in enumerate(VOICED):
        base, accent = ud.normalize("NFD", c)
        image = face.draw(c)
        if image is None:
            continue
        plain = face.draw(base)
        q = SUPPORT.index(reference(base, accent))
        sign = signs[q]
        yield (
            j,
            np.stack([distance(x) for x in (plain, sign, image)]),
            summary(sign),
            profile(plain),
        )


def train(root, threads):
    torch.set_num_threads(threads)
    folder = root / DEST
    folder.mkdir(exist_ok=True)
    names = files(root)
    began = monotonic()
    observations = []
    valid = []
    for i, name in enumerate(PANEL["train"]):
        face = list(samples(names[name]))
        observations.extend(r[1:] for r in face)
        valid.extend((i, r[0]) for r in face)
    report = []
    for start in range(0, len(valid), 40):
        batch = observations[start : start + 40]
        x, b, p = map(np.stack, zip(*batch, strict=True))
        theta, loss = recover(x, b)
        print(
            start,
            len(valid),
            round(float(np.mean(loss)), 4),
            round(monotonic() - began, 1),
            flush=True,
        )
        report.append(np.column_stack([theta, loss, b, p]))
    table = np.concatenate(report)
    assert np.isfinite(table).all()
    fit = np.zeros((len(VOICED), len(PANEL["train"]), table.shape[-1]), dtype="<f4")
    i, j = map(np.array, zip(*valid, strict=True))
    fit[j, i] = table
    dest = folder / "voice.npy"
    np.save(dest, fit)
    data = dict(
        cuts=PANEL["train"],
        letters=VOICED,
        count=len(i),
        min=int(np.bincount(j).min()),
        files={n: hash_of(names[n]) for n in PANEL["train"]},
        sha=hash_of(dest),
        loss=np.percentile(table[:, 10], [10, 50, 90, 99]).tolist(),
    )
    write(folder / "voice.json", data)
    print(fit.shape, data["loss"], dest, flush=True)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--threads", type=int, default=4)
    train(**vars(p.parse_args()))
