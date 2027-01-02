"""Split simple OFL outlines into reusable parts without tracing a raster.

A glyph is a sequence of original contours. Every local point and flag is
recorded once per distinct part. Slots in a layout restore contour order.
Where a contour runs across the two sides we keep it intact. An independent
head may still be used there, but the left side is never offered as a donor.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from fontTools.pens.ttGlyphPen import TTGlyphPen
from noto_parts import check

from ..mincho.crowns import contours, set_contours
from ..static import SCALE
from .model import Structure


def bounds(path):
    xs, ys = zip(*(point for point, _ in path), strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def envelope(paths):
    return bounds(p for path in paths for p in path)


def slots(paths, shape):
    """Locate whole closed contours, including the separate strokes of 示.

    Coordinates are in the 1000-unit design space. Do not make a cut along
    an arbitrary x: the two halves routinely interlock.
    """
    bodies, tops, dots, limbs = [], [], [], []
    for j, path in enumerate(paths):
        a, b, c, d = (round(value / SCALE) for value in bounds(path))
        w, h = c - a, d - b
        if a < 145 and c <= 540 and b < 56 and d > 500 and w > 195:
            bodies.append(j)
        if shape.left == "示":
            if b > 587 and a < 164 and c <= 524 and w > 180 and h < 173:
                tops.append(j)
            if c < 540 and 26 < w < 204 and 250 < d < 580 and h >= 192 and b <= 196:
                limbs.append((a, d, j))
        elif (
            shape.head == "dot"
            and a < 235
            and b > 585
            and 53 < w < 220
            and 72 < h < 235
        ):
            dots.append(j)
    if len(bodies) != 1 or len(dots) != int(shape.head == "dot"):
        return ()
    left = bodies + dots
    if shape.left == "示":
        # The two detached sides have the same upper level. Do not take a
        # third stroke of similar length from the neighbouring character.
        pairs = [
            (i, j)
            for x, top, i in limbs
            for y, other, j in limbs
            if x < 165 and y > 195 and y - x > 150 and abs(top - other) <= 36
        ]
        if len(pairs) != 1 or len(tops) != 1:
            return ()
        left += tops + list(pairs[0])
    return tuple(sorted(left)) if 0 < len(left) < len(paths) else ()


def digest(paths):
    payload = json.dumps(paths, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def glyph(paths):
    return set_contours(TTGlyphPen(None).glyph(), paths)


def subtract(paths, dx, dy):
    return [[((x - dx, y - dy), int(flag)) for (x, y), flag in path] for path in paths]


@dataclass(frozen=True)
class Piece:
    role: str
    slots: tuple[int, ...]
    offset: tuple[int, int]
    key: str

    @staticmethod
    def store(role, src, indices, library):
        selected = [src[i] for i in indices]
        x, y, *_ = envelope(selected)
        local = subtract(selected, x, y)
        key = digest(local)
        library.setdefault(key, local)
        return Piece(role, tuple(indices), (x, y), key)

    def placed(self, library, move=(0, 0)):
        dx, dy = self.offset
        check(self.key in library, "Missing vector part")
        return subtract(library[self.key], -dx - move[0], -dy - move[1])

    def record(self):
        return {
            "role": self.role,
            "indices": self.slots,
            "origin": self.offset,
            "part": self.key,
        }


@dataclass(frozen=True)
class Layout:
    shape: Structure
    pieces: tuple[Piece, ...]

    @property
    def split(self):
        return self.pieces[0].role == "left"

    def record(self):
        return {"tree": self.shape.tree(), "pieces": [p.record() for p in self.pieces]}

    @classmethod
    def parse(cls, record):
        shape = Structure.parse(record["tree"])
        parts = tuple(
            Piece(p["role"], tuple(p["indices"]), tuple(p["origin"]), p["part"])
            for p in record["pieces"]
        )
        roles = tuple(p.role for p in parts)
        check(
            roles in (("left", "right"), ("head", "rest"), ("whole",)),
            "Wrong part order",
        )
        return cls(shape, parts)


def split(source, shape, library, *, allow_left=True):
    """Preserve a freestanding dot even if the complete side cannot be split."""
    check(
        source.numberOfContours > 0 and not source.program.getBytecode(),
        "Expected simple unhinted glyph",
    )
    paths = list(contours(source))
    left = slots(paths, shape) if allow_left else ()

    def piece(role, indices):
        return Piece.store(role, paths, indices, library)

    if left:
        others = tuple(i for i in range(len(paths)) if i not in left)
        return Layout(shape, (piece("left", left), piece("right", others)))
    if shape.head == "dot":
        candidates = []
        for j, path in enumerate(paths):
            x, y, X, Y = (round(value / SCALE) for value in bounds(path))
            if x < 235 and y > 585 and 53 < X - x < 220 and 72 < Y - y < 235:
                candidates.append(j)
        if len(candidates) == 1 and len(paths) > 1:
            others = tuple(i for i in range(len(paths)) if i not in candidates)
            return Layout(shape, (piece("head", candidates), piece("rest", others)))
    return Layout(shape, (piece("whole", range(len(paths))),))


def restore(layout, library):
    result = {}
    for p in layout.pieces:
        for i, path in zip(p.slots, p.placed(library), strict=True):
            check(i not in result, "Repeated contour")
            result[i] = path
    check(result and sorted(result) == list(range(len(result))), "Missing contour")
    return glyph([result[i] for i in range(len(result))])
