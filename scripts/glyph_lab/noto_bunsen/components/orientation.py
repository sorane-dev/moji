"""Nearest glyphs by signed, interpolated gradient directions.

Keep all actual template GIDs. Only the margin between different *names*
ignores duplicate appearances of that name. A name never selects an MJ slot.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np
from noto_parts import check

from ..mincho import regional
from . import profiles
from .named import ideograph
from .profiles import Match

# Distances here use 512 cells at unit total energy 256000, not the
# sum of pixel, density and strip costs used by profiles.Index.
LIMIT = 52_000
MARGIN = 670
# Soft bilinear spatial pooling shrinks raw L2^2 by ~0.54x while sharpening d1/d2.
SOFT_LIMIT = 28_000
SOFT_MARGIN = 620
RETRIEVE = 24


def gradients(tiles):
    """Sample a signed, centred derivative after one binomial blur."""
    padded = np.pad(tiles.astype(np.int32), ((0, 0), (2, 2), (2, 2)))
    v = padded[:, :-2] + 2 * padded[:, 1:-1] + padded[:, 2:]
    z = v[:, :, :-2] + 2 * v[:, :, 1:-1] + v[:, :, 2:]
    return z[:, 1:-1, 2:] - z[:, 1:-1, :-2], z[:, 2:, 1:-1] - z[:, :-2, 1:-1]


def votes(x, y):
    """Decompose (x,y) into at most two adjacent compass directions.

    The diagonal uses 181/128 for sqrt(2). The channel order matches
    the diagnostic compass in explain. Positive y points down.
    """
    a, b = np.abs(x), np.abs(y)
    u, v = np.maximum(0, a - b), np.maximum(0, b - a)
    diagonal = (181 * np.minimum(a, b) + 64) // 128
    return (
        u * (x > 0),
        u * (x < 0),
        v * (y > 0),
        v * (y < 0),
        diagonal * ((x > 0) & (y > 0)),
        diagonal * ((x < 0) & (y < 0)),
        diagonal * ((x > 0) & (y < 0)),
        diagonal * ((x < 0) & (y > 0)),
    )


def _bilinear_weights(side=48, grid=8):
    """Exact integer bilinear spatial weights for 48 -> 8 cells (step=6, denom=12).

    Cell centers sit at 6*g + 2.5. Multiplying fractional offsets by 12 gives
    exact integers in 0..12 with column sums identically equal to 12, so 2D
    pooling uses int64 arithmetic with zero floating-point drift.
    """
    check(side == 48 and grid == 8, "Expected 48x48 -> 8x8 bilinear grid")
    w = np.zeros((grid, side), dtype=np.int64)
    for px in range(side):
        # 2 * px - 5 relative to cell 0 center (2.5); cell spacing is 12 in half-pixels
        pos = 2 * px - 5
        if pos <= 0:
            w[0, px] = 12
        elif pos >= 12 * (grid - 1):
            w[grid - 1, px] = 12
        else:
            lo, rem = divmod(pos, 12)
            w[lo, px] = 12 - rem
            w[lo + 1, px] = rem
    return w


_BILINEAR_8 = _bilinear_weights()


def histogram(equal):
    n = len(equal)
    cells = np.stack(
        [
            plane.reshape(n, 8, 6, 8, 6).sum((2, 4), dtype=np.int64)
            for plane in votes(*gradients(equal))
        ],
        axis=1,
    ).reshape(n, 512)
    mass = np.maximum(cells.sum(1, keepdims=True), 1)
    # Round to the nearest integer, keeping the subsequent dot products
    # exact regardless of accumulation order.
    return np.rint(np.sqrt((cells * 256000) / mass)).astype(np.float32)


def soft_histogram(equal):
    """8x8x8 signed orientation histogram with exact-integer bilinear spatial pooling."""
    n = len(equal)
    w = _BILINEAR_8
    wt = w.T
    pooled = []
    for plane in votes(*gradients(equal)):
        # (n, 48, 48) -> (n, 8, 48) -> (n, 8, 8) in exact int64
        p = plane.astype(np.int64)
        tmp = np.matmul(w[None, :, :], p)
        pooled.append(np.matmul(tmp, wt[None, :, :]))
    cells = np.stack(pooled, axis=1).reshape(n, 512)
    mass = np.maximum(cells.sum(1, keepdims=True), 1)
    return np.rint(np.sqrt((cells * 256000) / mass)).astype(np.float32)


def encode(tiles, *, soft=False):
    equal = profiles.balance(tiles)
    return soft_histogram(equal) if soft else histogram(equal)


def accepted(best, second, *, soft=False):
    limit = SOFT_LIMIT if soft else LIMIT
    margin = SOFT_MARGIN if soft else MARGIN
    return bool(
        second is not None
        and second.score > 0
        and best.score <= limit
        and best.score * 1000 <= margin * second.score
    )


def diverse(entries, row, limit=5):
    """Stable alphabet order for ties, including at the shortlist edge."""
    n = min(RETRIEVE, len(entries))
    while True:
        positions = profiles.lowest(row, n)
        keep = {}
        for j in positions[np.lexsort((positions, row[positions]))]:
            ch, gid = entries[j]
            if ch not in keep:
                keep[ch] = Match(ch, gid, int(row[j]))
                if len(keep) == limit:
                    break
        if len(keep) >= limit or n == len(entries):
            return tuple(keep.values())
        # A very large IVS family must not hide the actual second name.
        n = min(2 * n, len(entries))


class Index:
    def __init__(self, entries, descriptors, *, soft=False):
        check(
            len(entries) == len(descriptors) and len(entries) >= 2,
            "Incomplete angle alphabet",
        )
        self.entries = entries
        self.vectors = descriptors
        self.sums = (descriptors**2).sum(1)
        self.soft = soft
        check(self.sums.max() < 2**20, "Unexpected angular feature range")

    @classmethod
    def create(cls, entries, render, *, soft=False):
        batches = []
        for start in range(0, len(entries), 160):
            tiles = np.stack(
                [profiles.crop(render(gid)) for _, gid in entries[start : start + 160]]
            )
            batches.append(encode(tiles, soft=soft))
        check(batches, "Empty angle alphabet")
        return cls(entries, np.concatenate(batches), soft=soft)

    def search(self, tiles, *, prefix=None, limit=5):
        """An optional prefix selects only the native template inventory."""
        n = len(self.entries) if prefix is None else prefix
        check(2 <= n <= len(self.entries) and limit >= 2, "Bad angle search range")
        letters = self.entries[:n]
        for i in range(0, len(tiles), 64):
            q = encode(np.stack(tiles[i : i + 64]), soft=self.soft)
            costs = profiles.distances(q, self.vectors[:n], self.sums[:n])
            for row in costs:
                yield diverse(letters, row, limit)


def _canonical_choice(alias_list):
    """Prefer Unified CJK Ideographs over Compatibility Ideographs Supplement."""
    for ch, _ in alias_list:
        if not (0x2F800 <= ord(ch) <= 0x2FA1F):
            return ch
    return alias_list[0][0]


def expand(native, font, path, *, prefer_unified=False):
    """Add alternate CFF slots from all five faces and JP selectors once.

    Never change the native order or discard a cmap alias there. Keep the
    original name of the winning template and all ways to reach its GID.
    """
    aliases = defaultdict(list)
    for tag, cmap in regional.mappings(font, path).items():
        for cp, slot in cmap.items():
            if ideograph(chr(cp)):
                gid = font.getGlyphID(slot)
                aliases[gid].append((chr(cp), tag))
    used = {gid for _, gid in native}
    check(used <= aliases.keys(), "Unknown native CFF glyph")
    pick = _canonical_choice if prefer_unified else (lambda items: items[0][0])
    extended = [
        *native,
        *[(pick(aliases[gid]), gid) for gid in sorted(aliases.keys() - used)],
    ]
    return extended, dict(aliases)
