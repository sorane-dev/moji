"""Exact quadratic-to-cubic elevation, FreeType filling and contour quadrature.

The shapes passed to this module share the convention of cubic.py. Positions
are in a 128-unit body, y down. The continuous controls are rounded only at
the font writer or at FreeType's 1/64 pixel interface.
"""

from ctypes import POINTER, byref, c_ubyte, c_short, c_long

import freetype as ft
from fontTools.pens.basePen import BasePen
from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.ttLib import TTFont
import numpy as np
from scipy.sparse import csr_matrix

from print_data import ascent


class Convert(BasePen):
    def __init__(self, glyphs, factor, baseline):
        super().__init__(glyphs)
        self.factor = factor
        self.baseline = baseline
        self.loops = []
        self.rows = []
        self.cmd = []

    def _moveTo(self, p):
        if self.cmd:
            raise ValueError("expected closed path")
        self.rows = [p]
        self.cmd = ["moveTo"]

    def _lineTo(self, p):
        self.cmd.append("lineTo")
        self.rows.append(p)

    def _curveToOne(self, a, b, c):
        self.cmd.append("curveTo")
        self.rows.extend((a, b, c))

    def _qCurveToOne(self, b, c):
        a = self.rows[-1]
        # Degree elevation has no fitting step.
        p = tuple((u + 2 * v) / 3 for u, v in zip(a, b))
        q = tuple((u + 2 * v) / 3 for u, v in zip(c, b))
        self._curveToOne(p, q, c)

    def _closePath(self):
        if len(self.rows) > 1:
            v = np.array(self.rows, dtype="float64") * self.factor
            v[:, 1] = self.baseline - v[:, 1]
            self.loops.append((tuple(self.cmd + ["closePath"]), v))
        self.rows = []
        self.cmd = []

    def _endPath(self):
        self._closePath()


class Contours:
    def __init__(self, file, index=0):
        self.font = TTFont(file, fontNumber=index, lazy=True)
        self.scale = 128.0 / self.font["head"].unitsPerEm
        self.baseline = 128.0 * ascent(self.font)
        self.glyphs = self.font.getGlyphSet()
        self.map = self.font.getBestCmap()

    def get(self, ch):
        pen = Convert(self.glyphs, self.scale, self.baseline)
        if "glyf" in self.font:
            # Composite TT glyphs must be expanded before reversing the winding.
            from fontTools.pens.recordingPen import DecomposingRecordingPen

            rec = DecomposingRecordingPen(self.glyphs)
            self.glyphs[self.map[ord(ch)]].draw(rec)
            rec.replay(ReverseContourPen(pen))
        else:
            self.glyphs[self.map[ord(ch)]].draw(pen)
        if not pen.loops:
            raise ValueError("empty contour")
        return pen.loops

    def close(self):
        self.font.close()


def polygon(paths):
    # Remove redundant closing points from optimization. A final curve
    # returning to the first point shares exactly the same unknown.
    gather = []
    points = []
    ends = []
    tags = []
    starts = []
    edges = []
    for commands, v in paths:
        first = len(points)
        closed = np.linalg.norm(v[-1] - v[0]) < 1.0e-6
        p = v[:-1] if closed else v
        ids = list(range(first, first + len(p)))
        points.extend(p)
        starts.append(first)
        ends.append(first + len(p) - 1)
        if closed:
            ids.append(first)
        gather.append(np.array(ids, dtype=np.int32))
        flags = [1]
        i = 0
        for op in commands[1:-1]:
            if op == "lineTo":
                edges.append([ids[i], ids[i + 1]])
                flags.append(1)
                i += 1
            elif op == "curveTo":
                edges.append(ids[i : i + 4])
                flags.extend((2, 2, 1))
                i += 3
            else:
                raise ValueError(op)
        if not closed:
            edges.append([ids[-1], ids[0]])
        tags.extend(flags[: len(p)])
        assert i + 1 == len(ids)
    return (
        np.asarray(points),
        np.asarray(tags, np.uint8),
        np.asarray(ends, np.int16),
        np.array(starts),
        edges,
        gather,
    )


def render(x, tags, ends, n=128):
    if len(x) > 32760 or len(x) != len(tags) or ends[-1] != len(x) - 1 or not np.isfinite(x).all():
        raise ValueError("invalid outline")
    points = np.ascontiguousarray(
        np.rint((x * [1.0, -1.0] + [0.0, 128.0]) * (n * 0.5)), dtype=c_long
    )

    def ptr(z, t):
        return z.ctypes.data_as(POINTER(t))

    q = ft.FT_Outline(
        len(ends),
        len(points),
        ptr(points, ft.FT_Vector),
        ptr(tags, c_ubyte),
        ptr(ends, c_short),
        ft.FT_OUTLINE_REVERSE_FILL,
    )
    mask = np.zeros((n, n), np.uint8)
    bmp = ft.FT_Bitmap(n, n, n, ptr(mask, c_ubyte), 256, ft.FT_PIXEL_MODE_GRAY, 0, None)
    error = ft.FT_Outline_Get_Bitmap(ft.get_handle(), byref(q), byref(bmp))
    if error:
        raise ValueError("invalid cubic path " + str(error))
    return mask


def quadrature(x, edges):
    """Sparse Bernstein interpolation and derivatives including bin length."""
    matrices = []
    for kind in (2, 4):
        index = np.asarray([e for e in edges if len(e) == kind])
        if not len(index):
            continue
        lengths = np.linalg.norm(np.diff(x[index], axis=1), axis=2).sum(1)
        samples = np.ceil(lengths * 1.4).astype(int).clip(2 if kind == 2 else 5, 256)
        # Equal parameter bins, weighted by the speed on the curve.
        pos = np.repeat(np.cumsum(samples) - samples, samples)
        width = np.repeat(1.0 / samples, samples)
        t = (np.arange(len(pos)) + 0.5 - pos) * width
        s = 1.0 - t
        if kind == 2:
            q = np.stack([s, t], 1)
            d = np.stack([-width, width], 1)
        else:
            q = np.stack([s**3, 3 * s * s * t, 3 * s * t * t, t**3], 1)
            d = (
                3
                * width[:, None]
                * np.stack([-s * s, s * s - 2 * s * t, 2 * s * t - t * t, t * t], 1)
            )
        idx = np.repeat(index, samples, axis=0)

        def make(z):
            return csr_matrix(
                (z.ravel(), idx.ravel(), np.arange(0, z.size + 1, kind)), shape=(len(z), len(x))
            )

        matrices.append((make(q), make(d)))
    from scipy.sparse import vstack

    return tuple(vstack(group, format="csr") for group in zip(*matrices))


def turn(v):
    return np.stack([v[..., 1], -v[..., 0]], -1)


class Form:
    def __init__(self, paths):
        self.paths = paths
        self.x, self.tags, self.ends, self.starts, edges, self.gather = polygon(paths)
        self.M, self.D = quadrature(self.x, edges)
        self.sign = np.sign(((self.M @ self.x) * turn(self.D @ self.x)).sum())
        if self.sign == 0:
            raise ValueError("zero oriented area")
        self.next = np.arange(len(self.x)) + 1
        self.next[self.ends] = self.starts
        self.prev = np.argsort(self.next)

    def geometry(self, x):
        pos = self.M @ x
        vector = self.D @ x
        cross = turn(vector) * self.sign
        delta = np.linalg.norm(cross, axis=1).clip(1.0e-9)
        return pos, vector, cross / delta[:, None], delta

    def ink(self, x=None, n=128):
        return render(self.x if x is None else x, self.tags, self.ends, n)

    def write(self, x):
        return [
            (ops, np.array(x[ids])) for (ops, _), ids in zip(self.paths, self.gather, strict=True)
        ]
