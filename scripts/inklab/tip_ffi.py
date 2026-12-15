"""Numerically exercise the same compact model as the browser.

Loads only a Rust library built from this source in a fresh temporary
directory. Both neural stages use the same quantized arrays as on the web.
"""

import ctypes as ct
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from base64 import b64decode
import zlib

import numpy as np

from sources import HERE
from tip_web import parameters


class Runtime:
    def __init__(self, root, method="echo-long"):
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "curves.so"
            subprocess.run(
                [
                    "rustc",
                    "--edition=2024",
                    "--crate-type=cdylib",
                    "-O",
                    "-Cpanic=abort",
                    str(HERE / "tip_browser.rs"),
                    "-o",
                    str(f),
                ],
                check=True,
            )
            self.s = ct.CDLL(str(f))
        word = ct.c_size_t
        ptr = ct.POINTER(ct.c_float)
        for name, args, out in [
            ("buffer", [word], ptr),
            ("register", [word, word, word], None),
            ("supply", [], None),
            ("draw", [word], ptr),
            ("polish", [ct.c_float, word], ptr),
            ("count", [], word),
        ]:
            fun = getattr(self.s, name)
            fun.argtypes = args
            fun.restype = out
        weights = parameters(root / "nibs" / method)
        packed = np.frombuffer(zlib.decompress(b64decode(weights["data"])), dtype="<i2")
        i = 0
        for name, rows, cols, scale in weights["spec"]:
            n = (rows or 1) * cols
            x = np.asarray(packed[i : i + n], dtype=np.float64) * scale
            self.send(np.r_[np.frombuffer(name.encode("ascii"), dtype="u1"), x])
            self.s.register(len(name), rows, cols)
            i += n
        assert i == len(packed)

    def send(self, data):
        buf = np.ctypeslib.as_array(self.s.buffer(data.size), shape=(data.size,))
        buf[:] = data.ravel()

    def received(self, ptr):
        return np.ctypeslib.as_array(ptr, shape=(self.s.count(),)).copy()

    def set_examples(self, q, y):
        self.send(np.column_stack([q, y]))
        self.s.supply()

    def draw(self, q, context, noise=None, steps=8):
        n = len(q)
        if noise is None:
            noise = np.zeros((n, 40))
            steps = 0
        self.send(np.column_stack((q, context, noise)))
        return self.received(self.s.draw(steps)).reshape(n, 40)

    def finish(self, y, f, k, signature, level=0.57, raw=False):
        allrows = []
        for i in range(0, len(f), 120):
            v = slice(i, i + 120)
            self.send(
                np.column_stack(
                    (
                        k[v],
                        f[v],
                        y[v].reshape(len(f[v]), -1),
                        signature[k[v]].reshape(len(f[v]), -1),
                    )
                )
            )
            out = self.received(self.s.polish(level, int(raw)))
            if raw:
                allrows.extend(out.reshape(-1, 97, 16))
                continue
            j = 0
            while j < len(out):
                n, ok, count, segs = map(int, out[j : j + 4])
                end = j + n + 1
                a = j + 4
                b = a + 3 * count
                allrows.append((ok, segs, out[a:b].reshape(-1, 3), out[b:end]))
                j = end
            assert j == len(out)
        return np.stack(allrows) if raw else allrows


def cubics(path):
    p = path[:2].astype(float)
    i = 2
    data = []
    lines = []
    while i < len(path):
        op = int(path[i])
        if op == 1:
            q = path[i + 1 : i + 3]
            controls = [p, (2 * p + q) / 3.0, (p + 2 * q) / 3.0, q]
        elif op == 3:
            controls = [p, *path[i + 1 : i + 7].reshape(3, 2)]
        else:
            raise ValueError(op)
        data.append(controls)
        lines.append(op == 1)
        p = controls[-1].astype(float)
        i += 1 + 2 * op
    if i != len(path):
        raise ValueError("missing coordinates")
    return np.asarray(data), np.asarray(lines)
