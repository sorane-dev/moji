"""Compare a new prediction with the strokes measured on the current paths.

No target specimen is required for `draft`. Its inputs are the other
letters of the desired style and the proposed letter itself.
"""

from dataclasses import dataclass
from ctypes import CDLL, POINTER, c_double, c_size_t
from pathlib import Path
from subprocess import run

import numpy as np

from ribbon_eye import FOLDER
from ribbon_traits import interpret
from sources import hash_of

HERE = Path(__file__).parent
STRAIGHT = 0.58


@dataclass
class Request:
    mark: int
    axis: int
    certainty: float
    vote: float
    flat: bool
    original: np.ndarray
    proposed: np.ndarray
    square: float

    def export(self):
        return np.r_[
            self.axis, self.certainty, self.flat, self.square, self.original, self.proposed
        ]


def plain(x):
    return (
        (abs(x[..., 0]) < 0.011)
        & (abs(x[..., 1]) < 0.012)
        & (abs(x[..., 2]) < 0.012)
        & (np.linalg.norm(x[..., 7:9], axis=-1) < 0.14)
    )


def draft(f, refs, ref_traits, marks, rows, square=0.0):
    """The deployment interface takes only the explicitly supplied marks."""
    refs = np.asarray(refs, int)
    marks = np.asarray(marks, int)
    if len(marks) == 0 or not len(refs):
        return []
    if set(f.m.letter[refs]) & set(f.m.letter[marks]):
        raise ValueError("the predicted glyph occurs on the reference plate")
    z = ((ref_traits - f.mean[refs]) / f.sd[refs]).clip(-3.2, 3.2)
    latent, att = f.read(refs, marks, z)
    answer = f.mean[marks] + f.sd[marks] * latent.clip(-3.6, 3.6)
    vote = 0.5 * (att[:, 0] + att[:, 1]) @ plain(ref_traits)
    base = interpret(rows)
    result = []
    for j, r in enumerate(marks):
        old = base[j]
        prop = answer[j]
        a = rows[j]
        span = old[5]
        size = f.m.centre[r, 2]
        trust = np.clip((f.m.n[r] - 12) / 24, 0.18, 1.0)
        trust *= np.clip((min(size, span) - 14) / 29, 0.23, 1.0)
        trust *= np.clip((a[7] - 0.26) / 0.5, 0.34, 1.0)
        trust *= np.clip((a[4] - 0.58) / 0.3, 0.3, 1.0)
        # Large disagreements in both span and level usually mean that
        # this is an alternate construction, e.g. a join replaced by a lift.
        d = (prop - old) / np.maximum(
            f.sd[r], np.array([0.18, 0.105, 0.12, 6.0, 8.0, 0.25 * size, 0.42, 0.18, 0.2, 0.25])
        )
        cost = np.sqrt(np.dot(d[:7], d[:7]) / 7.0)
        trust *= np.clip(1.37 - 0.36 * cost, 0.12, 1.0)
        flat = (
            abs(prop[0]) < 0.055
            and abs(prop[1]) < 0.035
            and vote[j] >= STRAIGHT
            and trust > 0.48
            and abs(old[0]) < 0.18
            and abs(old[1]) < 0.16
            and span >= 32.0
        )
        if flat:
            prop = prop.copy()
            prop[:3] = 0.0
            prop[7:] = 0.0
        result.append(
            Request(
                int(r),
                int(f.m.axis[r]),
                float(trust),
                float(vote[j]),
                bool(flat),
                old,
                prop,
                float(square),
            )
        )
    return result


@dataclass
class Plan:
    angle: float = 0.67
    curve: float = 0.61
    position: float = 0.43
    length: float = 0.31
    weight: float = 0.56
    pressure: float = 0.40
    snap: float = 1.0
    smooth: float = 1.0
    conserve: float = 0.90
    balance: float = 0.55
    ruler: float = 1.0

    def settings(self):
        return np.array(
            [
                self.angle,
                self.curve,
                self.position,
                self.length,
                self.weight,
                self.pressure,
                self.snap,
                self.smooth,
                self.conserve,
                self.balance,
                self.ruler,
            ]
        )


def build(root):
    folder = root / FOLDER
    folder.mkdir(exist_ok=True, parents=True)
    src = HERE / "ribbon_warp.rs"
    run(
        [
            "rustc",
            "--edition=2024",
            "-D",
            "warnings",
            "-O",
            "--crate-type=cdylib",
            str(src),
            "-o",
            str(folder / "warp.so"),
        ],
        check=True,
    )
    return hash_of(src)


class Writer:
    def __init__(self, root, rebuild=False):
        if rebuild:
            build(root)
        lib = CDLL(str((root / FOLDER / "warp.so").resolve()))
        lib.request.argtypes = [c_size_t]
        lib.request.restype = POINTER(c_double)
        lib.draw.argtypes = [c_size_t, c_size_t]
        lib.draw.restype = POINTER(c_double)
        lib.shorten.restype = POINTER(c_double)
        lib.shorten.argtypes = [c_size_t]
        self.lib = lib

    def release(self, row, x, tip):
        if tip is None:
            return None
        data = np.r_[row["r"], x.ravel(), tip]
        buf = self.lib.request(len(data))
        if not buf:
            raise ValueError("bad length")
        np.ctypeslib.as_array(buf, shape=data.shape)[:] = data
        out = self.lib.shorten(len(row["r"]))
        return np.ctypeslib.as_array(out, shape=x.shape).copy() if out else None

    def __call__(self, row, x, marks, settings=Plan()):
        if not marks:
            return x.copy()
        opt = settings.settings()
        info = np.array([v.export() for v in marks])
        data = np.concatenate([opt, row["r"], x.ravel(), info.ravel()])
        p = self.lib.request(len(data))
        if not p:
            raise ValueError("large input")
        np.ctypeslib.as_array(p, shape=data.shape)[:] = data
        out = self.lib.draw(len(row["r"]), len(marks))
        if not out:
            raise ValueError("invalid mark or path")
        return np.ctypeslib.as_array(out, shape=x.shape).copy()
