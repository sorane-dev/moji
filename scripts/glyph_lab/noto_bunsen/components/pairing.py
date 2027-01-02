"""Search for corresponding components on either side of a binary split.

A reading is a location in a Noto reference character. It need not have a
Unicode name. No stroke from the specimen belongs to the resulting recipe.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import cv2
import numpy as np
from noto_parts import check

from . import boundaries, orientation, profiles

AXES = ("⿰", "⿱")
RETRIEVE = 32
# Here we compare one compressed part with another, not an uncompressed
# character in the same typeface as in the name recognition benchmark.
LIMIT = 32_000


def box(im):
    return cv2.boundingRect((im >= 112).astype(np.uint8))


def segments(image, axis):
    """Propose pairs of disconnected groups, in visual reading order.

    Thresholding is for discovery only. No clipping or image tracing is
    allowed in the source font: verify the actual CFF contours afterwards.
    """
    check(axis in AXES, "Expected a left/right or top/bottom arrangement")
    vertical = axis == "⿱"
    bitmap = image.T if vertical else image
    for a in boundaries.islands(bitmap, 70):
        x, _, w, h = box(a)
        if x + w > 129:
            break
        if x > 42 or w < 13 or h < 63:
            continue
        b = bitmap - a
        start, _, u, v = box(b)
        if (
            27 <= start <= 128
            and u >= 21
            and v >= 68
            and start + u >= 123
            and -32 <= start - x - w <= 41
        ):
            yield (a.T, b.T) if vertical else (a, b)


@dataclass(frozen=True, order=True)
class Location:
    gid: int
    split: int

    def read(self, render, axis):
        return list(segments(render(self.gid), axis))[self.split]


@dataclass(frozen=True, order=True)
class Match:
    cost: int
    location: Location


@dataclass
class Dictionary:
    locations: list[Location]
    features: np.ndarray

    @classmethod
    def collect(cls, ids, render, axis):
        locations = []
        batch = []
        features = []
        for gid in ids:
            for j, pair in enumerate(segments(render(gid), axis)):
                locations.append(Location(gid, j))
                batch.extend(profiles.crop(image) for image in pair)
                if len(batch) == 192:
                    features.append(orientation.encode(np.stack(batch)))
                    batch = []
        if batch:
            features.append(orientation.encode(np.stack(batch)))
        if not locations:
            return cls([], np.empty((0, 2, 512), np.float32))
        return cls(locations, np.vstack(features).reshape(len(locations), 2, 512))

    def match(self, queries, side):
        check(
            len(self.locations) and side in (0, 1), "Empty or invalid part dictionary"
        )
        matrix = self.features[:, side].copy()
        norm = (matrix**2).sum(1)
        for start in range(0, len(queries.locations), 96):
            costs = profiles.distances(
                queries.features[start : start + 96, side].copy(), matrix, norm
            )
            for row in costs:
                if row.min() > LIMIT:
                    yield ()
                    continue
                order = profiles.lowest(row, RETRIEVE)
                yield tuple(
                    Match(int(row[j]), self.locations[j])
                    for j in order[np.lexsort((order, row[order]))]
                    if row[j] <= LIMIT
                )


@dataclass(frozen=True)
class Reading:
    axis: str
    subject: Location
    matches: tuple[tuple[Match, ...], tuple[Match, ...]]

    @property
    def quality(self):
        a, b = (matches[0].cost for matches in self.matches)
        return (max(a, b), a + b, self.axis, self.subject.split)


def analyze(noto, glyphs, specimen, reference):
    """Find paired nominations, retaining holds even when only one side fits."""
    readings = defaultdict(list)
    seen = set()
    counts = {}
    for axis in AXES:
        bank = Dictionary.collect(glyphs, noto, axis)
        probes = Dictionary.collect(specimen, reference, axis)
        seen.update(key.gid for key in probes.locations)
        pairs = 0
        for key, a, b in zip(
            probes.locations, bank.match(probes, 0), bank.match(probes, 1), strict=True
        ):
            if a and b:
                readings[key.gid].append(Reading(axis, key, (a, b)))
                pairs += 1
        counts[axis] = {
            "bank": len(bank.locations),
            "cuts": len(probes.locations),
            "pairs": pairs,
        }
        print(axis, counts[axis], flush=True)
    return (
        {k: sorted(items, key=lambda s: s.quality) for k, items in readings.items()},
        seen,
        counts,
    )
