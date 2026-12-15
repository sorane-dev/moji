"""Native and Wasm entry points for regulated changes of enclosed white."""

from argparse import ArgumentParser
from ctypes import CDLL, POINTER, c_double, c_size_t
from pathlib import Path
from subprocess import run

import numpy as np

from kana_fit import Composer, FOLDER, KANA
from kana_lens import Lens, stamps
from kana_data import index
from panel_context import write
from sources import ROOT, hash_of

SOURCE = Path(__file__).with_name("kana_space.rs")


def version():
    return {**stamps(), SOURCE.name: hash_of(SOURCE)}


def compile_library(folder):
    for wasm in [False, True]:
        out = folder / ("space.wasm" if wasm else "space.so")
        flags = (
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
        run(
            [
                "rustc",
                "--edition=2024",
                "-D",
                "warnings",
                "--crate-type=cdylib",
                "-O",
                *flags,
                str(SOURCE),
                "-o",
                str(out),
            ],
            check=True,
        )


class Space:
    def __init__(self, folder):
        self.mod = CDLL(str((folder / "space.so").resolve()))
        self.mod.chamber.argtypes = [c_size_t]
        self.mod.chamber.restype = POINTER(c_double)
        self.mod.widen.argtypes = [c_size_t] * 4
        self.mod.widen.restype = POINTER(c_double)

    def invoke(self, x, rings, black, extra=(), steps=0):
        data = np.r_[rings, x.ravel(), extra]
        ptr = self.mod.chamber(len(data))
        if not ptr:
            raise ValueError("too many controls")
        np.ctypeslib.as_array(ptr, shape=(len(data),))[:] = data
        value = self.mod.widen(len(rings), black, steps, int(bool(len(extra))))
        if not value:
            raise ValueError("invalid counter")
        return np.ctypeslib.as_array(value, shape=(x.size + (32 if len(extra) else 1),)).copy()

    def area(self, x, rings, black):
        r = self.invoke(x, rings, black)
        return r[0], r[1:].reshape(x.shape)

    def apply(
        self, x, rings, black, target, tolerance=0.065, hold=1.0, local=1.8, radial=0.2, steps=3
    ):
        v = self.invoke(x, rings, black, (target, tolerance, hold, local, radial), steps)
        return v[32:].reshape(x.shape), v[:5], v[5:32]


def verify(root):
    folder = root / FOLDER
    field = Space(folder)
    comp = Composer(root)
    lens = Lens(folder)
    rng = np.random.default_rng(3281)
    errors = []
    trials = []
    for c in KANA:
        goal = comp.rule.mean[index(c)[0]]
        for item in comp.library.forms[c]:
            b, q = item["signature"]
            if not q:
                continue
            x = comp.library.draft(item, item["neutral"], goal)
            rings = item["lengths"]
            area, gradient = field.area(x, rings, b)
            for _ in range(5):
                v = rng.standard_normal(x.shape)
                left, right = [field.area(x + side * v * 1e-4, rings, b)[0] for side in [-1, 1]]
                errors.append(abs((right - left) * 5000.0 - (v * gradient).sum()))
            ref = lens.scan(x, rings)[0]
            scale = np.log(area / 128**2) - ref[3:5].sum()
            for shift in [-0.25, 0.25]:
                out, details, f = field.apply(x, rings, b, scale + shift)
                assert details[-1] and comp.press.apply(out, rings, b, mode=6)
                achieved = f[-1] - scale
                trials.append(
                    [achieved / shift, abs(np.exp(ref[0]) - np.exp(f[0])) * 100, details[2]]
                )
    tests = np.array(trials)
    assert max(errors) < 3e-6
    print(len(trials), max(errors), np.percentile(tests, [0, 10, 50, 90, 100], axis=0), flush=True)
    write(
        folder / "space-check.json",
        dict(
            drawing=comp.library.stamp,
            engine=version(),
            directions=len(errors),
            error=float(max(errors)),
            trials=len(trials),
            increased=int((tests[:, 0] > 0).sum()),
            pass_fraction=float((tests[:, 0] > 0).mean()),
            average=tests.mean(0).tolist(),
            percentiles=np.percentile(tests, [0, 10, 50, 90, 100], axis=0).tolist(),
        ),
    )


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--compile", action="store_true")
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if a.compile:
        compile_library(a.root / FOLDER)
    if a.verify:
        verify(a.root)
