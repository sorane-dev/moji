"""An outline-only corrector for unstable ink connections and counters."""

from ctypes import CDLL, POINTER, c_double, c_size_t
from pathlib import Path
from subprocess import run

import numpy as np

from panel_context import write
from proof_bank import FOLDER
from sources import hash_of

SRC = Path(__file__).with_suffix(".rs")
FILES = [SRC] + [
    SRC.with_name(p + ".rs")
    for p in [
        "ink_saddles",
        "proof_shift",
        "proof_neck",
        "proof_guard",
        "kana_lens",
        "kana_pressure",
    ]
]


def stamp():
    return {p.name: hash_of(p) for p in FILES}


def build(root):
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
        out = folder / ("proof.wasm" if wasm else "libproof.so")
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
        folder / "code.json",
        dict(rust=stamp(), binary={k: hash_of(folder / k) for k in ["proof.wasm", "libproof.so"]}),
    )


def plate(size=128, dx=0.0, dy=0.0, weight=1.0):
    return [size / 128, dx, dy, weight]


CENTER = [plate(weight=4.0)]
SHIFT = CENTER + [
    plate(128, x, y) for x, y in [(0.37, 0.26), (-0.29, 0.38), (-0.36, -0.23), (0.27, -0.36)]
]
PAIR = SHIFT + [plate(96), plate(96, 0.31, 0.22), plate(96, -0.25, -0.34)]
MULTI = PAIR + [plate(64), plate(64, 0.27, -0.3), plate(64, -0.21, 0.4)]
FIELDS = "failed0 count0 loss0 failed count loss steps peak rms pairs0 pairs vector".split()


class Corrector:
    def __init__(self, root):
        lib = CDLL(str((root / FOLDER / "libproof.so").resolve()))
        self.lib = lib
        for name, n in (("proofs", 1), ("refine", 4), ("crossings", 1), ("relieve", 2)):
            method = getattr(lib, name)
            method.restype = POINTER(c_double)
            method.argtypes = [c_size_t] * n

    def crossings(self, row, x):
        r = row["r"]
        p = np.r_[r, x.ravel()].astype(np.float64)
        buf = self.lib.proofs(len(p))
        if not buf:
            raise ValueError("invalid size")
        np.ctypeslib.as_array(buf, shape=p.shape)[:] = p
        out = self.lib.crossings(len(r))
        if not out:
            raise ValueError("invalid curves")
        return [(int(out[j * 2 + 1]), int(out[j * 2 + 2])) for j in range(int(out[0]))]

    def relieve(self, row, x):
        r = row["r"]
        p = np.r_[r, x.ravel()].astype(np.float64)
        buf = self.lib.proofs(len(p))
        if not buf:
            raise ValueError("invalid size")
        np.ctypeslib.as_array(buf, shape=p.shape)[:] = p
        out = self.lib.relieve(len(r), row["b"])
        if not out:
            return None
        return np.ctypeslib.as_array(out, shape=x.shape).copy()

    def apply(
        self,
        row,
        x,
        *,
        plates=CENTER,
        radius=4.0,
        margin=0.09,
        limit=1.0,
        damping=0.012,
        steps=6,
        width=0.0,
        retry=False,
        guard=0.0,
    ):
        r, b = row["r"], row["b"]
        raw = np.r_[
            [margin, radius, limit, damping, width, float(retry), guard],
            np.ravel(plates),
            r,
            np.ravel(x),
        ].astype(np.float64)
        buf = self.lib.proofs(raw.size)
        if not buf:
            raise ValueError("input too large")
        np.ctypeslib.as_array(buf, shape=raw.shape)[:] = raw
        out = self.lib.refine(len(r), b, len(plates), steps)
        if not out:
            raise ValueError("invalid outline or settings")
        y = np.ctypeslib.as_array(out, shape=(x.size + len(FIELDS),)).copy()
        return dict(zip(FIELDS, y[: len(FIELDS)].tolist(), strict=True)), y[len(FIELDS) :].reshape(
            x.shape
        )


# 128/96/64 are the smallest pixel sizes on the design grid, not claims
# that text remains legible or all counters remain open at that size.
BOOK = [plate(weight=6), plate(96, weight=2)]
TEXT = BOOK + [plate(64), plate(64, 0.34, -0.31), plate(64, -0.22, 0.38)]


def trial(plates, margin, width, limit, *, retry=True):
    return dict(
        plates=plates,
        margin=margin,
        radius=4.0,
        damping=0.012,
        limit=limit,
        steps=9,
        width=width,
        retry=retry,
        guard=0.21 if retry else 0.0,
    )


PLANS = {
    "one": trial(CENTER, 0.11, 0.0, 1.0, retry=False),
    "five": trial(TEXT, 0.12, 0.0, 1.25, retry=False),
    "display": trial(CENTER, 0.11, 1.2, 1.0),
    "book": trial(BOOK, 0.12, 1.62, 1.05),
    "fine": trial(TEXT, 0.12, 2.27, 1.25),
}
