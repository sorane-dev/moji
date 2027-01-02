"""Find recurring left shapes without an IDS, labels or assumed radical.

A pool contains ink from this face only. Coordinates below refer to the
168 x 168 proof at 160 ppem. A raster partition can guide recognition,
but is never promoted to a vector component.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from noto_parts import check

from . import boundaries, profiles

WIDTH = 120
FULL = 168
BATCH = 64


def samples(image):
    for left in boundaries.islands(image, 64):
        x, _, w, h = cv2.boundingRect((left >= 64).astype(np.uint8))
        if x > 30 or not 19 <= w <= 84 or h < 53:
            continue
        right = image - left
        a, _, u, v = cv2.boundingRect((right >= 64).astype(np.uint8))
        if 23 <= a <= 96 and u >= 42 and a + u >= 122 and v >= 73 and a - x - w >= -33:
            yield left[:, :WIDTH]


def blocks(masks):
    """24 x 20 measurements on the left, quantized to integers in 0..15."""
    sums = masks.reshape(len(masks), 24, 7, 20, 6).sum((2, 4), dtype=np.int32)
    return np.rint(sums.reshape(len(masks), 480) / 714).astype(np.float32)


def frequency(vectors, mass):
    """Quality of other occurrences, without assigning a character name.

    The query itself contributes one zero. Only distances to neighbours
    3, 7 and 16 are used, so tied order at the cutoff is immaterial.
    """
    check(len(vectors) > 16 and np.all(mass > 0), "Insufficient left-side samples")
    ranks = (3, 7, 16)
    for start in range(0, len(vectors), BATCH):
        costs = profiles.distances(vectors[start : start + BATCH], vectors, mass)
        costs.partition(ranks, axis=1)
        near = costs[:, ranks].astype(np.int64)
        yield np.rint(near * 1000 / mass[start : start + BATCH, None]).astype(np.int32)


@dataclass
class Proposal:
    anchor: int
    error: int
    deviation: int
    contact: int
    tile: np.ndarray

    @property
    def cost(self):
        return 35 * self.error + 30 * (self.deviation + 2 * self.contact)


def separate(cases):
    images = np.stack([r[1] for r in cases])
    models = np.stack([r[3] for r in cases])
    masks = np.pad(models, ((0, 0), (0, 0), (0, FULL - WIDTH)))
    paths = boundaries.seams(images, masks)
    for (i, image, anchor, _, loss), mask, path in zip(
        cases, masks, paths, strict=True
    ):
        left = np.where(np.arange(FULL)[None, :] < path[:, None], image, 0)
        right = image - left
        ink = left >= 112
        if not ink.any() or not (right >= 112).any():
            continue
        diff = int(1000 * (ink ^ (mask >= 112)).sum() // ink.sum())
        edge = cv2.dilate((right >= 112).astype(np.uint8), np.ones((3, 3), np.uint8))
        contact = int((ink & (edge > 0)).sum())
        yield i, Proposal(anchor, loss, diff, contact, profiles.crop(right))


class Pool:
    def __init__(self, gids, vectors, packed):
        mass = (vectors * vectors).sum(1)
        freq = np.concatenate(list(frequency(vectors, mass)))
        keep = freq[:, 1] < 195
        check(np.any(keep), "No repeated left parts")
        self.gids = gids[keep]
        self.vectors = vectors[keep]
        self.mass = mass[keep].astype(np.int32)
        self.mask = packed[keep]
        self.penalty = freq[keep, 0] // 3 + freq[keep, 2] // 4
        # Compare the whole prefix up to 86% of the reference energy.
        # Further right charge only at cells actually occupied by this
        # model, to allow a legitimate neighbouring component.
        sq = (self.vectors**2).reshape(-1, 24, 20)
        partial = sq.sum(1).astype(np.int32).cumsum(1)
        self.ends = np.clip((partial * 100 <= self.mass[:, None] * 86).sum(1), 1, 19)
        prefix = np.tile(np.arange(20), 24)[None, :] <= self.ends[:, None]
        self.weight = (prefix | (self.vectors > 0)).astype(np.float32)

    @classmethod
    def create(cls, gids, render):
        ids, features, pack = [], [], []
        for i in range(0, len(gids), 256):
            samples_here = []
            for gid in gids[i : i + 256]:
                for left in samples(render(gid)):
                    ids.append(gid)
                    samples_here.append(left)
            if samples_here:
                batch = np.stack(samples_here)
                features.append(blocks(batch))
                pack.append(np.packbits(batch >= 112, axis=2))
        check(len(ids) > 16, "Too few split examples")
        return cls(np.array(ids), np.concatenate(features), np.concatenate(pack))

    def anchors(self, ids, render):
        """Never use a second alias of the query's own slot as its model."""
        for i in range(0, len(ids), BATCH):
            group = ids[i : i + BATCH]
            originals = [render(gid) for gid in group]
            data = blocks(np.stack([image[:, :WIDTH] for image in originals]))
            difference = (
                self.mass[None, :]
                + ((data**2) @ self.weight.T).astype(np.int32)
                - 2 * (data @ self.vectors.T).astype(np.int32)
            )
            scores = (1000 * difference) // self.mass[None, :] + self.penalty[None, :]
            for offset, (image, gid, cost) in enumerate(
                zip(originals, group, scores, strict=True)
            ):
                cost[self.gids == gid] = 10**9
                low = profiles.lowest(cost, 48)
                chosen = []
                for j in low[np.lexsort((low, cost[low]))]:
                    if self.gids[j] == gid:
                        continue
                    end, mass = int(self.ends[j]), int(self.mass[j])
                    if any(
                        abs(end - a) < 2 and 100 * abs(mass - b) < 18 * b
                        for a, b in chosen
                    ):
                        continue
                    chosen.append((end, mass))
                    ref = np.unpackbits(self.mask[j], axis=1) * 255
                    yield i + offset, image, int(self.gids[j]), ref, int(cost[j])
                    if len(chosen) == 3:
                        break

    def partitions(self, ids, render):
        batch = []
        for item in self.anchors(ids, render):
            batch.append(item)
            if len(batch) == BATCH:
                yield from separate(batch)
                batch = []
        if batch:
            yield from separate(batch)
