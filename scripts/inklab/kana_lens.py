"""Differentiate the typographic plan with respect to every Bézier point."""

from argparse import ArgumentParser
from ctypes import CDLL, POINTER, c_size_t, c_double
from pathlib import Path
from subprocess import run
from time import monotonic
import numpy as np
from kana_fit import Composer, FOLDER, KANA
from kana_data import read, positions, properties, index
from kana_master import paths
from elastic_curves import Form
from panel_context import write
from sources import ROOT, hash_of

SRC = Path(__file__).with_name("kana_finish.rs")
D = 26


def compile_library(folder):
    for wasm in [False, True]:
        out = folder / ("finish.wasm" if wasm else "finish.so")
        params = (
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
                *params,
                str(SRC),
                "-o",
                str(out),
            ],
            check=True,
        )


def stamps():
    return {
        v.name: hash_of(v)
        for v in [
            SRC,
            *[
                SRC.with_name(k + ".rs")
                for k in ("kana_pressure", "kana_lens", "kana_solve", "kana_bands")
            ],
        ]
    }


class Lens:
    def __init__(self, folder):
        self.mod = CDLL(str((folder / "finish.so").resolve()))
        self.mod.plate.argtypes = [c_size_t]
        self.mod.plate.restype = POINTER(c_double)
        self.mod.develop.argtypes = [c_size_t] * 4
        self.mod.develop.restype = POINTER(c_double)

    def call(self, raw, size, method, n=0, black=0, steps=0):
        ptr = self.mod.plate(len(raw))
        if not ptr:
            raise ValueError("excessive outline")
        np.ctypeslib.as_array(ptr, shape=(len(raw),))[:] = raw
        ptr = self.mod.develop(n, method, black, steps)
        if not ptr:
            raise ValueError("degenerate plate")
        return np.ctypeslib.as_array(ptr, shape=(size,)).copy()

    def describe(self, x):
        return self.call(x.astype(float).ravel() / 255.0, D, 0)

    def solve(self, x, rings, black, goal, tolerance, local, pressure, axes=(), steps=4, bands=0.0):
        raw = np.concatenate(
            (rings, x.ravel(), goal, tolerance, [local, pressure, bands], np.asarray(axes).ravel())
        )
        y = self.call(raw, x.size + D + 4, 3, len(rings), black, steps)
        return y[4 + D :].reshape(x.shape), y[:4], y[4 : 4 + D]

    def scan(self, x, rings):
        raw = np.r_[rings, x.ravel()]
        v = self.call(raw, D + 128 * 128, 1, len(rings))
        return v[:D], v[D:].reshape(128, 128)

    def jacobian(self, x, rings):
        raw = np.r_[rings, x.ravel()]
        v = self.call(raw, D * (1 + x.size), 2, len(rings))
        return v[:D], v[D:].reshape(x.size, D).T


def inspect(root):
    start = monotonic()
    dest = root / FOLDER
    lens = Lens(dest)
    composer = Composer(root)
    images = read(root)[positions("val")][:, index(KANA)]
    bench = properties(images)
    full = np.array([[lens.describe(x) for x in rows] for rows in images])
    props = np.abs(bench - full)
    print("from byte plates", props.max(), flush=True)
    assert props.max() < 5.0e-6
    rng = np.random.default_rng(7188)
    extra = []
    pixel = []
    deriv = []
    moments = []
    for c, series in composer.library.forms.items():
        for form in series:
            goal = composer.rule.mean[index(c)[0]]
            x = composer.library.draft(form, form["neutral"], goal)
            rings = form["lengths"]
            v, img = lens.scan(x, rings)
            model = Form(paths(x, rings))
            y = model.ink(model.x).astype(float) / 255.0
            pixel.append(float(np.abs(img - y).mean()))
            exact = composer.press.apply(x, rings)
            moments.append(np.abs(v[:6] - exact[:6]))
            extra.append(
                np.max(np.abs(v - properties(np.rint(img * 255.0).astype("uint8")[None])[0]))
            )
            a, j = lens.jacobian(x, rings)
            assert np.max(np.abs(v - a)) < 1e-12
            for _ in range(2):
                direction = rng.normal(size=x.shape)
                eps = 1.0e-5
                plus = lens.scan(x + eps * direction, rings)[0]
                minus = lens.scan(x - eps * direction, rings)[0]
                estimate = (plus - minus) / 2.0 / eps
                deriv.append(np.abs(estimate - j @ direction.ravel()))
    delta = np.stack(deriv)
    offset = np.stack(moments)
    print(
        "directional",
        delta.shape,
        np.percentile(delta, [50, 95, 99, 100]),
        np.unravel_index(delta.argmax(), delta.shape),
    )
    print(
        "continuous vs exact",
        offset.max(0),
        "ft",
        np.mean(pixel),
        max(pixel),
        "u8",
        max(extra),
        monotonic() - start,
    )
    report = dict(
        engine=stamps(),
        drawings=composer.library.stamp,
        observed=int(images.size // 128**2),
        every=int(len(pixel)),
        byte_diff=float(props.max()),
        perturbations=len(delta),
        maximum=delta.max(0).tolist(),
        median=np.median(delta, 0).tolist(),
        moments=offset.max(0).tolist(),
        ft_mean=float(np.mean(pixel)),
        ft_max=max(pixel),
        round_max=max(extra),
    )
    assert delta.max() < 3.0e-5 and max(pixel) < 0.004
    write(dest / "lens.json", report)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--compile", action="store_true")
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if a.compile:
        compile_library(a.root / FOLDER)
    if a.verify:
        inspect(a.root)
