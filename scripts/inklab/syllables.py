"""Compile the shared Rust/Wasm kernel and check its reference measurements."""

from argparse import ArgumentParser
from ctypes import CDLL, POINTER, c_double, c_size_t
from pathlib import Path
from subprocess import run

import numpy as np

from atlas_style import markers
from counter_rules import enclosed
from kana_space import version
from kana_data import positions, read, properties, SEQUENCE
from metrics import topology
from panel_context import write
from sources import ROOT, hash_of

FOLDER = "syllables"
SRC = Path(__file__).with_suffix(".rs")
FILES = [SRC, SRC.with_name("kana_eye.rs"), SRC.with_name("kana_tips.rs")]


def stamp():
    return {**version(), **{p.name: hash_of(p) for p in FILES}}


def compile_library(root):
    folder = root / FOLDER
    folder.mkdir(exist_ok=True, parents=True)
    for wasm in [False, True]:
        opt = (
            [
                "--target",
                "wasm32-unknown-unknown",
                "-C",
                "strip=symbols",
                "-C",
                "panic=abort",
                "-Clto=fat",
            ]
            if wasm
            else []
        )
        out = folder / ("layout.wasm" if wasm else "layout.so")
        run(
            [
                "rustc",
                "--edition=2024",
                "-D",
                "warnings",
                "-O",
                "--crate-type=cdylib",
                *opt,
                str(SRC),
                "-o",
                str(out),
            ],
            check=True,
        )
    write(
        folder / "source.json",
        dict(rust=stamp(), binary={k: hash_of(folder / k) for k in ["layout.wasm", "layout.so"]}),
    )


class Test:
    def __init__(self, folder):
        self.lib = CDLL(str((folder / "layout.so").resolve()))
        for name in ("tray", "study"):
            op = getattr(self.lib, name)
            op.argtypes = [c_size_t]
            op.restype = POINTER(c_double)

    def call(self, raw, mode=0):
        x = np.ravel(raw)
        slot = self.lib.tray(len(x))
        if not slot:
            raise ValueError("limit")
        np.ctypeslib.as_array(slot, shape=(len(x),))[:] = x
        v = self.lib.study(mode)
        if not v:
            raise ValueError("invalid specimen")
        return np.ctypeslib.as_array(v, shape=(int(v[0]) + 1,))[1:].copy()


def contacts(root, lib):
    from cap_data import extract, descriptor
    from cap_survey import find
    from kana_master import Library
    from kana_rules import TypeRules
    from kana_fit import KANA
    from kana_data import HIRA, index
    from scipy.spatial.distance import cdist

    sums = []
    report = {}

    def check(answer, test):
        x = test.reshape(-1, 109)[:, 5:]
        if len(x) and len(answer):
            d = cdist(answer, x)
            sums.append([len(answer), len(x), max(d.min(1).max(), d.min(0).max())])
        else:
            sums.append([len(answer), len(x), 0.0 if len(x) == len(answer) else 2.0])

    def summarize(key):
        n, d, e = np.array(sums).T
        report[key] = dict(
            glyphs=len(n),
            original=int(sum(n)),
            portable=int(sum(d)),
            mismatch=int(sum(n != d)),
            worst=float(e.max()),
            p99=float(np.percentile(e, 99)),
            large=int(sum(e > 1.0e-6)),
        )
        print(key, report[key], flush=True)
        sums.clear()

    ink = read(root)
    for split in ["val", "test", "final"]:
        for i in positions(split):
            for c, j in zip(KANA, index(KANA), strict=True):
                a = ink[i, j]
                check(extract(a, c), lib.call(np.r_[int(c in HIRA), a.ravel()], 1))
        summarize(split)
    curves = Library(root)
    rules = TypeRules.load(root)
    for c, items in curves.forms.items():
        for row in items:
            x = curves.draft(row, np.array(row["neutral"]), rules.mean[index(c)[0]])
            r = row["lengths"]
            tracks, caps = find(np.split(x, np.cumsum(r)[:-1]))
            expected = [descriptor(s, tracks[s.ring], c) for s in caps]
            check(expected, lib.call(np.r_[int(c in HIRA), len(r), r, x.ravel()], 2))
    summarize("curves")
    assert all(v["mismatch"] == v["large"] == 0 for v in report.values())
    return report


def audit(root):
    lib = Test(root / FOLDER)
    samples = read(root)
    measures = {}
    for split in ["val", "test", "final"]:
        x = samples[positions(split)].reshape(-1, 128, 128)
        reference = properties(x)
        expected = np.stack(
            [
                np.concatenate((p, *markers(t, p), topology(t >= 128), [enclosed(t)]))
                for t, p in zip(x, reference, strict=True)
            ]
        )
        actual = np.stack([lib.call(v) for v in x])
        residual = np.abs(expected - actual)
        blocks = {}
        for name, cols in zip(
            ("properties", "turn", "draw", "counts"),
            np.split(residual, [26, 106, 682], axis=1),
            strict=True,
        ):
            n = np.abs(cols)
            blocks[name] = [float(n.mean()), float(np.percentile(n, 99)), float(n.max())]
            print(
                split, name, len(n), blocks[name], np.unravel_index(n.argmax(), n.shape), flush=True
            )
        assert blocks["counts"][-1] == 0 and blocks["properties"][-1] < 8.0e-6
        assert blocks["turn"][0] < 1.0e-6 and blocks["turn"][-1] < 0.004
        assert blocks["draw"][-1] < 8.0e-6
        measures[split] = blocks
    write(
        root / FOLDER / "kernel.json",
        dict(
            inputs=hash_of(root / "kana/ink.npy"),
            engine=stamp(),
            letters=SEQUENCE,
            errors=measures,
            ends=contacts(root, lib),
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--compile", action="store_true")
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if a.compile:
        compile_library(a.root)
    if a.verify:
        audit(a.root)
