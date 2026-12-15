"""Optical controls for Japanese type, independent of a source pen grammar.

Run the same curve measurements and fitting code locally and in the browser.
Cache vertical and horizontal line weights only for the 40 training cuts.
"""

from argparse import ArgumentParser
from ctypes import CDLL, POINTER, c_size_t, c_double
from pathlib import Path
from subprocess import run
from time import monotonic

import numpy as np

from elastic_curves import Contours
from panel_context import read_json, write
from kana_atlas import compatible, load
from kana_data import HIRA, KATA, PANEL, files, index, properties
from kana_master import Library, FOLDER, paths
from kana_rules import weights
from sources import ROOT, hash_of

KANA = HIRA + KATA
SOURCE = Path(__file__).with_name("kana_pressure.rs")
METHODS = ("draft", "pose", "weight", "balance", "taper")
LIMIT = (1.0, 0.8, 0.58, 0.35, 0.12, 0.0)


def compile_library(folder, wasm=False):
    folder.mkdir(exist_ok=True, parents=True)
    out = folder / ("physics.wasm" if wasm else "physics.so")
    args = (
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
            "--crate-type=cdylib",
            "-D",
            "warnings",
            "-O",
            *args,
            str(SOURCE),
            "-o",
            str(out),
        ],
        check=True,
    )


def cubic(shape):
    result = []
    lengths = []
    for ops, v in shape:
        mark = len(result)
        i = 0
        for op in ops[1:]:
            if op == "curveTo":
                result.append(v[i : i + 3])
                i += 3
                continue
            assert op in ("lineTo", "closePath")
            j = i + 1 if op == "lineTo" else 0
            if not np.array_equal(v[i], v[j]):
                u = (v[j] - v[i]) / 3
                result.append(np.stack((v[i], v[i] + u, v[j] - u)))
            if j:
                i = j
        assert i + 1 == len(v)
        if len(result) > mark:
            lengths.append(len(result) - mark)
    return np.stack(result), lengths


class Press:
    def __init__(self, folder):
        self.mod = CDLL(str((folder / "physics.so").resolve()))
        self.mod.reserve.argtypes = [c_size_t]
        self.mod.reserve.restype = POINTER(c_double)
        self.mod.solve.argtypes = [c_size_t] * 4
        self.mod.solve.restype = POINTER(c_double)

    def apply(self, x, sizes, black=0, goal=None, balance=0.0, mode=5, steps=6):
        if goal is None:
            goal = np.zeros(6)
        data = np.concatenate((goal[:6], [balance], sizes, x.ravel()))
        ptr = self.mod.reserve(len(data))
        if not ptr:
            raise ValueError("excess control points")
        np.ctypeslib.as_array(ptr, shape=(len(data),))[:] = data
        ptr = self.mod.solve(len(sizes), black, mode, steps)
        if not ptr:
            raise ValueError("degenerate contours or impossible goal")
        n = 1 if mode == 6 else 9 if mode == 5 else 14 + x.size
        out = np.ctypeslib.as_array(ptr, shape=(n,)).copy()
        if mode == 6:
            return bool(out[0])
        if mode == 5:
            return out
        return out[14:].reshape(x.shape), out[:14]

    def measure(self, shape):
        return self.apply(*cubic(shape))


def profiles(root, folder):
    start = monotonic()
    library = Press(folder)
    labels = PANEL["train"]
    table = []
    source = files(root)
    for name in labels:
        f = Contours(source[name])
        try:
            values = np.stack([library.measure(f.get(c)) for c in KANA])
        finally:
            f.close()
        table.append(values)
        ratio = values[:, 6] - values[:, 7]
        print(
            name,
            round(ratio.mean(), 3),
            round(values[:, 8].mean(), 3),
            round(monotonic() - start, 1),
            flush=True,
        )
    np.save(folder / "width.npy", np.stack(table), allow_pickle=False)
    write(
        folder / "width.json",
        dict(
            files={name: hash_of(source[name]) for name in labels},
            letters=KANA,
            results=hash_of(folder / "width.npy"),
            rust=hash_of(SOURCE),
        ),
    )


def posterior(rule, seen, measurement):
    k = rule.basis.shape[-1]
    a = rule.basis[seen].reshape(-1, k)
    precision = np.tile(1 / rule.noise, len(seen))
    b = rule.whiten(measurement, seen).ravel()
    theta = np.linalg.solve(np.eye(k) + (a.T * precision) @ a, a.T @ (b * precision))
    prior = weights(PANEL["train"])
    distribution = prior + np.sqrt(prior) * theta[: len(prior)]
    goal = rule.mean + rule.scale * (rule.basis @ theta)
    return goal, distribution


class Composer:
    def __init__(self, root, folder=None):
        folder = folder or root / FOLDER
        self.library = Library(root, folder)
        self.atlas = load(root)
        self.rule = self.atlas.rules
        assert self.library.cfg["registration"] == self.atlas.version
        assert self.library.cfg["rules"] == hash_of(root / "kana/rules.npz")
        self.press = Press(folder)
        meta = read_json(folder / "width.json")
        assert meta["rust"] == hash_of(SOURCE) and meta["results"] == hash_of(folder / "width.npy")
        assert meta["letters"] == KANA and list(meta["files"]) == PANEL["train"]
        self.width = np.load(folder / "width.npy")
        self.contrast = self.width[:, :, 6] - self.width[:, :, 7]

    def plan(self, letters, images):
        assert len(set(letters)) == len(letters) and len(images) == len(letters)
        x = properties(images) if len(letters) else np.zeros((0, len(self.rule.noise)))
        goal, s = posterior(self.rule, index(letters), x)
        w = self.atlas.weights(self.atlas.design.likelihood(letters, images))
        return goal[index(KANA)], s @ self.contrast, w

    def start(self, c, goal, w, choice=None):
        row = self.library.forms[c]
        prob = np.array([w[r["sources"]].sum() for r in row])
        prob /= prob.sum()
        k = int(prob.argmax()) if choice is None else choice
        form = row[k]
        _, coeff = self.atlas.model(c, k, w, goal, 0.36)
        return form, k, prob, coeff

    def fit(self, c, goal, contrast, w, mode, choice=None, steps=6, change=None):
        form, k, prob, code = self.start(c, goal, w, choice)
        neutral = np.array(form["neutral"])
        sizes = form["lengths"]
        count = form["signature"][0]
        incumbent = None
        for fraction in LIMIT:
            z = neutral + fraction * (code - neutral)
            draft = self.library.draft(form, z, goal)
            if change is not None:
                draft = change(form, draft, fraction)
            rough = self.press.apply(draft, sizes, count, mode=6)
            if not rough and incumbent is not None and fraction > 0:
                continue
            x, record = self.press.apply(draft, sizes, count, goal, contrast, mode, steps)
            if incumbent is None or record[12]:
                incumbent = x, record, fraction, rough
            if record[12]:
                break
        x, r, fraction, rough = incumbent
        shape = paths(x, sizes)
        note = dict(
            char=c,
            mode=k + 1,
            probabilities=prob.tolist(),
            topology=form["signature"],
            code=code.tolist(),
            damping=fraction,
            draft_clean=rough,
            clean=bool(r[12]),
            valid=compatible(shape, form["signature"]),
            goal=goal[:6].tolist(),
            ratio=float(contrast),
            result=r[:9].tolist(),
            pressure=r[9:11].tolist(),
            taper=r[11],
            iterations=int(r[13]),
        )
        return shape, note


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--out", type=Path)
    p.add_argument("--compile", action="store_true")
    p.add_argument("--profile", action="store_true")
    a = p.parse_args()
    folder = a.out or a.root / FOLDER
    if a.compile:
        compile_library(folder)
        compile_library(folder, True)
    if a.profile:
        profiles(a.root, folder)
