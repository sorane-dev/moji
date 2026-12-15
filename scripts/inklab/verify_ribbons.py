"""Mask every undisclosed drawing and regenerate all 988 transfer cases."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

import numpy as np

from kana_data import QUERY, PANEL, SEQUENCE, names, positions, index
from kana_rules import weights
from metrics import compare
from panel_context import PLATES, write, read_json
from ribbon_archive import load
from ribbon_families import discover
from ribbon_exam import Exam, STEPS
from ribbon_eye import FOLDER
from ribbon_memory import remember
from ribbon_traits import POOL, VALID
from sources import ROOT, hash_of


def verify(root):
    folder = root / FOLDER
    saved = read_json(folder / "exam.json")
    obj = Exam(root)
    m = obj.m
    keys, values = load(root, m.model)
    bank = m.train
    ids = np.isin(keys[:, 0], bank)
    t = discover(keys[ids], values[ids], bank, weights(PANEL["train"]))
    assert len(t) == len(m.table)
    for a, b in zip(t, m.table, strict=True):
        assert a.c == b.c and a.axis == b.axis and np.array_equal(a.location, b.location)
    assert not set(POOL + VALID) & set(QUERY)
    assert SEQUENCE and not set(PLATES["both"]) & set(QUERY)
    # Check sufficient statistics on a fold with highly correlated weights.
    relevant = m.unique[:72]
    blocked = np.arange(6)
    stats = remember(m, relevant, blocked)
    old = m.values[blocked].copy()
    m.values[blocked] = 99
    masked = remember(m, relevant, blocked)
    assert np.array_equal(stats.props, masked.props)
    m.values[blocked] = old
    # Replace every test datum except the 32 observations, including
    # measurements previously cached for scoring the proposed motions.
    faces = np.concatenate([positions(s) for s in ("val", "test", "final", "extra")])
    visible = m.group(PLATES["both"])
    truth = obj.truth
    obj.truth = np.zeros_like(truth)
    obj.truth[:, index(PLATES["both"])] = truth[:, index(PLATES["both"])]
    hide = np.ix_(faces, ~visible)
    m.values[hide] = np.nan
    m.seen[hide] = False
    m.raw[hide] = np.nan
    obj.f.z[faces] = np.nan
    n = 0
    releases = 0
    for i in faces:
        ink, detail = obj.generate(i, QUERY, [STEPS["all"]])
        assert np.isfinite(ink).all() and np.isfinite(detail).all()
        assert sha256(ink[0].tobytes()).hexdigest() == saved["prints"][names()[i]]["all"]
        actual = compare(ink[0], truth[i, index(QUERY)])["iou"]
        recorded = saved["scores"][names()[i]]["all"]
        assert np.array_equal(actual, recorded["iou"])
        assert np.array_equal(detail[0, :, 2], recorded["releases"])
        releases += int(detail[0, :, 2].sum())
        n += len(QUERY)
    result = dict(
        marks=len(t),
        fonts=len(faces),
        drawings=n,
        releases=releases,
        reference=PLATES["both"],
        targets=QUERY,
        source=hash_of(folder / "exam.json"),
    )
    print(result, flush=True)
    write(folder / "masked.json", result)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    verify(**vars(p.parse_args()))
