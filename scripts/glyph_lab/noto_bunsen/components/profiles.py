"""Compare a compressed component with independent glyphs in the same face.

Use both the original proportions and ranks of ink along the axes. Directional
contrast plus ink density was inspired by Ye et al. (arXiv:2612.47867).
This is a direct, fixed-point template search. It has no fitted classifier,
word dictionary, IDS, glyph-name prior or cross-family identity lookup.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from noto_parts import check

SIDE = 48
GRID = 24
LIMIT = 30


def crop(image):
    x, y, w, h = cv2.boundingRect((image >= 80).astype(np.uint8))
    check(w and h, "No ink in comparison side")
    return cv2.resize(
        image[y : y + h, x : x + w], (SIDE, SIDE), interpolation=cv2.INTER_AREA
    )


def axes(mass):
    """Inverse of a monotone projection, with 38% uniform space for gaps."""
    total = mass.sum(axis=1, keepdims=True)
    widths = 31 * SIDE * mass + 19 * total
    centres = 2 * widths.cumsum(axis=1) - widths
    coords = np.arange(SIDE)
    targets = (2 * coords + 1) * 50 * total
    return np.array(
        [np.interp(t, c, coords) for t, c in zip(targets, centres, strict=True)],
        np.float32,
    )


def balance(tiles):
    # A narrow part still has stem widths typical of the complete glyph.
    # Compress dense columns less than blank margins.
    xs, ys = axes(tiles.sum(1, dtype=np.int64)), axes(tiles.sum(2, dtype=np.int64))
    return np.stack(
        [
            cv2.remap(
                tile,
                np.broadcast_to(x[None, :], tile.shape),
                np.broadcast_to(y[:, None], tile.shape),
                cv2.INTER_LINEAR,
            )
            for tile, x, y in zip(tiles, xs, ys, strict=True)
        ]
    )


def small(tiles):
    sums = tiles.reshape(len(tiles), GRID, 2, GRID, 2).sum((2, 4))
    return np.rint(sums / 48).reshape(len(tiles), -1).astype(np.float32)


def contrast(tiles):
    """8 x 8 cells of signed directional contrast, plus 12 x 12 ink cells.

    Smooth with integer [1, 2, 1] in each direction. The two oblique
    differences use 181/256 as the projection onto a unit diagonal.
    """
    n = len(tiles)
    halo = np.pad(tiles.astype(np.int16), ((0, 0), (2, 2), (2, 2)))
    y = halo[:, :-2] + 2 * halo[:, 1:-1] + halo[:, 2:]
    z = y[:, :, :-2] + 2 * y[:, :, 1:-1] + y[:, :, 2:]
    dx = z[:, 1:-1, 2:] - z[:, 1:-1, :-2]
    dy = z[:, 2:, 1:-1] - z[:, :-2, 1:-1]
    channels = []
    for d in (
        dx,
        dy,
        *(
            np.floor_divide(181 * s.astype(np.int32) + 128, 256)
            for s in (dx + dy, dx - dy)
        ),
    ):
        for signed in (d, -d):
            positive = np.maximum(signed, 0)
            channels.append(positive.reshape(n, 8, 6, 8, 6).sum((2, 4)))
    counts = np.stack(channels, 1).reshape(n, -1)
    density = tiles.reshape(n, 12, 4, 12, 4).sum((2, 4), dtype=np.int64).reshape(n, -1)

    def normalize(hist, weight):
        return np.rint(
            np.sqrt(hist * weight / np.maximum(1, hist.sum(1, keepdims=True)))
        )

    return np.hstack((normalize(counts, 256000), normalize(density**2, 64000))).astype(
        np.float32
    )


def encode(tiles):
    equal = balance(tiles)
    return np.hstack((small(tiles), small(equal), contrast(equal)))


def distances(q, bank, sums):
    # All features are integral. Even a full sum of squares stays below
    # 2**24, so the order of accumulation of the float32 dot is immaterial.
    return (q * q).sum(1)[:, None] + sums - 2 * (q @ bank.T)


def lowest(row, k):
    """Break ties by stable dictionary order, including at the cutoff."""
    if k >= len(row):
        return np.arange(len(row))
    cutoff = np.partition(row, k - 1)[k - 1]
    better, equal = np.flatnonzero(row < cutoff), np.flatnonzero(row == cutoff)
    return np.concatenate((better, equal[: k - len(better)]))


def local(query, options):
    """Compare rows and columns, tolerating two cells of local displacement."""
    a = query.astype(np.int16).reshape(2, GRID, GRID)
    b = options.astype(np.int16).reshape(-1, 2, GRID, GRID)

    def strips(template, images):
        d = np.abs(images - template).sum(-1, dtype=np.int32)
        for n in (1, 2):
            for first, last in (
                (slice(n, None), slice(None, -n)),
                (slice(None, -n), slice(n, None)),
            ):
                shifted = (
                    np.abs(images[:, :, first, :] - template[:, last, :]).sum(
                        -1, dtype=np.int32
                    )
                    + 6 * n
                )
                np.minimum(d[:, :, last], shifted, out=d[:, :, last])
        return d.sum((1, 2))

    return strips(a, b) + strips(a.swapaxes(-2, -1), b.swapaxes(-2, -1))


@dataclass(frozen=True)
class Match:
    char: str
    gid: int
    score: int


def ratio(best, second):
    # Tied zero distances are ambiguous, just as any other tie is.
    return 1000 if not second else best * 1000 // second


class Index:
    def __init__(self, entries, tiles):
        check(
            len(entries) == len(tiles) and len(tiles) >= 2,
            "Incomplete comparison alphabet",
        )
        self.entries = entries
        self.pixels = tiles[:, : 2 * GRID * GRID].copy()
        self.gradient = tiles[:, 2 * GRID * GRID :].copy()
        self.base = (self.pixels**2).sum(1)
        self.mass = (self.gradient**2).sum(1)
        check(np.max(self.base + self.mass) < 2**21, "Unexpected feature range")

    @classmethod
    def create(cls, entries, render):
        """entries is a list of (character, local GID). Neither is a query."""
        parts = []
        for i in range(0, len(entries), 192):
            batch = np.stack([crop(render(gid)) for _, gid in entries[i : i + 192]])
            parts.append(encode(batch))
        check(parts, "No complete characters for comparison")
        return cls(entries, np.concatenate(parts))

    def search(self, tiles, *, direction=True):
        for start in range(0, len(tiles), 48):
            x = encode(np.stack(tiles[start : start + 48]))
            p, g = x[:, : 2 * GRID * GRID], x[:, 2 * GRID * GRID :]
            raw = distances(p, self.pixels, self.base)
            grad = (
                distances(g, self.gradient, self.mass)
                if direction
                else np.zeros_like(raw)
            )
            short = 2 * raw + grad
            for i, query in enumerate(p):
                ids = lowest(short[i], LIMIT)
                cost = raw[i, ids] + grad[i, ids] + 33 * local(query, self.pixels[ids])
                distinct = {}
                for score, j in sorted(zip(cost, ids, strict=True)):
                    ch, gid = self.entries[j]
                    distinct.setdefault(ch, Match(ch, gid, int(score)))
                yield tuple(distinct.values())
