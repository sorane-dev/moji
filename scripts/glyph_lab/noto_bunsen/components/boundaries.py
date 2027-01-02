"""Alternative left/right partitions for recognition, never outline donors.

A short side-stroke may touch a radical in the right child. Rather than
assign an entire connected component to one side, use a second instance
of the same left component and find a low-cost path between the two.
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from dataclasses import dataclass

import cv2
import numpy as np

from . import recognizer


@dataclass
class Split:
    method: str
    right: np.ndarray
    anchor: str = ""
    deviation: int = 0
    contact: int = 0

    @property
    def penalty(self):
        return self.deviation + 2 * self.contact


def compact(mask, obs):
    """Reject, among other things, an upright of 亻 carried over into 礻."""
    x, _, w, h = cv2.boundingRect((mask >= 80).astype(np.uint8))
    end = obs.stem[1]
    return (
        h >= 110
        and w >= 30
        and x + w <= end + 40
        and (obs.shape.left == "示" or (mask[125:, end + 3 :] >= 140).sum() <= 30)
    )


def islands(image, threshold=68):
    """Propose groups of whole islands ordered by horizontal centre."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        (image >= threshold).astype(np.uint8), connectivity=8
    )
    centres = stats[1:, 0] * 2 + stats[1:, 2]
    order = np.argsort(centres, kind="stable")
    seen = np.zeros(count, dtype=bool)
    for j, next_id in itertools.pairwise(order):
        seen[j + 1] = True
        if centres[j] == centres[next_id]:
            continue
        yield np.where(seen[labels], image, 0)


def anchors(info):
    """A candidate anchor must itself be legible without the right side."""
    groups = defaultdict(list)
    for k, (image, obs) in info.items():
        for left in islands(image):
            if not compact(left, obs):
                continue
            reading = recognizer.read(left, isolated=True)
            if reading and reading.shape == obs.shape:
                groups[obs.shape].append((k, left))
    return groups


def neighbours(info, wanted):
    """Find detached examples in this face. Never use the item itself."""

    def features(images):
        return (
            np.stack([a[:, :100] >= 112 for a in images])
            .reshape(len(images), -1)
            .astype(np.float32)
        )

    for shape, pool in anchors(info).items():
        group = [
            k for k, (_, obs) in info.items() if k in wanted and obs.shape == shape
        ]
        refs = features([m for _, m in pool])
        mass = refs.sum(1, dtype=np.int32)
        x = np.tile(np.arange(100), 168)
        for i in range(0, len(group), 64):
            keys = group[i : i + 64]
            full = features([info[k][0] for k in keys])
            ends = np.array([info[k][1].stem[1] + 6 for k in keys])
            prefix = full * (x[None, :] < ends[:, None])
            # Near the stem count excess ink too. Further out there is a
            # legitimate right child, so only count missing reference ink.
            lost = mass[None, :] - (full @ refs.T).astype(np.int32)
            extra = prefix.sum(1, dtype=np.int32)[:, None] - (prefix @ refs.T).astype(
                np.int32
            )
            scores = (10000 * (lost + extra)) // mass[None, :]
            for key, score in zip(keys, scores, strict=True):
                used = set()
                for j in np.argsort(score, kind="stable"):
                    other, mask = pool[j]
                    if other == key:
                        continue
                    signature = mask.tobytes()
                    if signature in used:
                        continue
                    yield key, other, mask
                    used.add(signature)
                    if len(used) == 2:
                        break


def seams(images, models):
    """Minimize left disagreement, severed connections and total travel.

    A state in each row is a boundary x. Depositing the pixels strictly
    before x on the left costs a prefix sum (up to a row constant).
    Charge for BOTH horizontal and vertical ink connections cut, including
    during lateral motion. Prefer no motion, then steps of one, then two.
    """
    n, height, _ = images.shape
    columns = np.arange(32, 95)
    w = len(columns)
    fg = (images >= 112).astype(np.int32)
    ref = models >= 112
    mismatch = np.where(ref, -fg, fg)
    cost = 5 * np.cumsum(mismatch, 2, dtype=np.int32)[:, :, columns - 1]
    cost += 12 * (fg[:, :, columns - 1] & fg[:, :, columns])
    # Keep the faint fringe with its own ink when the path is otherwise free.
    fringe = (images >= 32).astype(np.int32)
    cost += fringe[:, :, columns - 1] & fringe[:, :, columns]
    bridges = fg[:, 1:, :] & fg[:, :-1, :]
    sums = np.cumsum(bridges, 2, dtype=np.int32)[:, :, columns - 1]
    near = 12 * np.abs(np.diff(sums, axis=2)) + 1
    far = 12 * np.abs(sums[:, :, 2:] - sums[:, :, :-2]) + 2
    moves = np.array([0, -1, 1, -2, 2], np.int8)
    parent = np.zeros((height, n, w), np.int8)
    last = cost[:, 0, :]
    for y in range(1, height):
        options = np.full((len(moves), n, w), 10**7, np.int32)
        options[0] = last
        options[1, :, 1:] = last[:, :-1] + near[:, y - 1]
        options[2, :, :-1] = last[:, 1:] + near[:, y - 1]
        options[3, :, 2:] = last[:, :-2] + far[:, y - 1]
        options[4, :, :-2] = last[:, 2:] + far[:, y - 1]
        parent[y] = moves[options.argmin(0)]
        last = options.min(0) + cost[:, y, :]
    rows = np.arange(n)
    path = np.zeros((n, height), np.int16)
    path[:, -1] = last.argmin(1)
    for y in range(height - 1, 0, -1):
        path[:, y - 1] = path[:, y] + parent[y, rows, path[:, y]]
    return columns[path]


def infer(info, wanted):
    """Return competing cuts. A cut that changes the left reading is invalid."""
    if not wanted:
        return
    cases = list(neighbours(info, wanted))
    for start in range(0, len(cases), 80):
        batch = cases[start : start + 80]
        paths = seams(
            np.stack([info[k][0] for k, _, _ in batch]),
            np.stack([v for _, _, v in batch]),
        )
        seen = set()
        for (k, other, ref), path in zip(batch, paths, strict=True):
            im, obs = info[k]
            left = np.where(np.arange(168)[None, :] < path[:, None], im, 0)
            right = im - left
            if not compact(left, obs) or not (right >= 112).any():
                continue
            voted = recognizer.read(left, isolated=True)
            if not voted or voted.shape != obs.shape:
                continue
            a = left >= 112
            missing = int((a ^ (ref >= 112)).sum() * 1000 // a.sum())
            # Measure contact in pixels, not the number of connected components.
            at_edge = cv2.dilate(
                (right >= 112).astype(np.uint8), np.ones((3, 3), np.uint8)
            )
            touches = int((a & (at_edge > 0)).sum())
            token = (k, missing, touches, right.tobytes())
            if token not in seen:
                seen.add(token)
                yield k, Split("path", right, other, missing, touches)
