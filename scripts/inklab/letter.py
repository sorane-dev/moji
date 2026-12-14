"""Read quadratic, composite and cubic font contours in the same design square."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

from cubic import build_otf
from print_data import Face, ascent


class Reader(BasePen):
    def __init__(self, glyph_set, unit, asc):
        super().__init__(glyph_set)
        self.unit = unit
        self.asc = asc
        self.paths = []
        self.ops = []
        self.points = []

    def _moveTo(self, p):
        if self.points:
            raise ValueError("open contour")
        self.ops = ["moveTo"]
        self.points = [p]

    def _lineTo(self, p):
        self.ops.append("lineTo")
        self.points.append(p)

    def _curveToOne(self, p1, p2, p3):
        self.ops.append("curveTo")
        self.points.extend([p1, p2, p3])

    # BasePen handles implied on-curve points and exact degree elevation.
    def _closePath(self):
        if len(self.points) > 1:
            pts = np.array(self.points, "float64") / self.unit
            pts[:, 1] = self.asc - pts[:, 1]
            self.paths.append((tuple([*self.ops, "closePath"]), (pts * 128).astype("float32")))
        self.ops = []
        self.points = []

    _endPath = _closePath


class Letters:
    def __init__(self, path, index=0, weight=None):
        self.font = TTFont(path, fontNumber=index)
        self.scale = self.font["head"].unitsPerEm
        self.asc = ascent(self.font)
        self.glyphs = self.font.getGlyphSet(location=None if weight is None else {"wght": weight})
        self.cmap = self.font.getBestCmap()
        self.cache = {}

    def close(self):
        self.font.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def read(self, ch):
        if ch not in self.cache:
            if ord(ch) not in self.cmap:
                raise ValueError(f"書体に {ch} U+{ord(ch):04X} がありません")
            pen = Reader(self.glyphs, self.scale, self.asc)
            self.glyphs[self.cmap[ord(ch)]].draw(pen)
            if not pen.paths:
                raise ValueError(f"墨のない文字です。{ch}")
            self.cache[ch] = pen.paths
        return self.cache[ch]


@contextmanager
def temporary_font(blob):
    with TemporaryDirectory() as folder:
        path = Path(folder) / "draft.otf"
        path.write_bytes(blob)
        yield path


def raster(loops, size=128):
    with temporary_font(build_otf({0xE000 + i: p for i, p in enumerate(loops)})) as file:
        face = Face(file, size)
        result = []
        for i in range(len(loops)):
            mask = face.draw(chr(0xE000 + i))
            result.append(np.zeros((size, size), "uint8") if mask is None else mask)
        return np.stack(result)
