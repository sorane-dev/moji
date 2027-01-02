"""Read a left component from a 160 ppem grayscale impression.

The recognizer does not see the input string, registry, semantic label, source
font, expected IDS or contour ordering. These rules are for upright Mincho
forms with a full-height left side. They return no reading on uncertain ink.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .. import figure_left, figure_posts
from .model import Structure


@dataclass(frozen=True)
class Reading:
    """Only the structure travels between fonts. Keep evidence local."""

    shape: Structure
    bar: int
    stem: tuple[int, int]
    junction: int | None = None
    rise: int | None = None


def runs(vector):
    edges = np.diff(np.pad(vector.astype(np.uint8), (1, 1))).nonzero()[0]
    return edges.reshape(-1, 2).tolist()


def pillars(ink):
    """Find the sides of a long lower upright above the baseline."""
    solid = ink[108:145, 12:63].sum(axis=0) >= 33
    return [(a + 12, b + 12) for a, b in runs(solid) if 4 <= b - a <= 18]


def altar(ink, posts, line):
    """Two bars with clear air in between, a central post and two sides.

    A 月, 革, 予 or 足 can also have two long horizontals. Reject connecting
    strokes. A detached left sweep below the second bar also distinguishes 元.
    """
    row, left, _ = line
    upper = next(figure_posts.bars(ink, 34, 25), None)
    if upper is None:
        return None
    y, x, _ = upper
    if (ink[y:row, x:51].sum(1) == 0).sum() < 10:
        return None

    def support(pair):
        a, b = pair
        return int(ink[row:123, a:b].sum() // (b - a)), -a

    a, b = max(posts, key=support)
    if a < 21 or a > 48 or b > 60 or a - left < 12:
        return None
    if (
        ink[y + 8 : row - 5, 8 : a + 10].sum() > 14
        or ink[row + 17 : row + 54, a - 1].sum() > 4
    ):
        return None
    if not ink[row + 8 : 126, a:b].any(1).all() or not ink[146:148, a:b].any():
        return None
    if (
        not ink[row + 26 : row + 55, 4 : a - 1].any(1).all()
        or ink[row + 7 : row + 20, 4 : a - 3].any(1).all()
    ):
        return None
    if (
        ink[74:125, : a - 3].any(1).mean() < 0.63
        or ink[74:125, b + 2 : b + 28].any(1).mean() <= 0.5
    ):
        return None
    return Reading(Structure("示", "bars"), row, (a, b))


def branch(ink, edge, middle, junction):
    """Trace the upper edge of the right stroke away from the central post.

    In 衤 it splits and climbs before it leaves the radical. In 礻 it
    descends. A far rise can belong to a touching 亻 on the right of 祔.
    If the first cut hits the descending diagonal, try one further out.
    """
    for step in (2, 4):
        crop = ink[middle - 18 : junction + 36, edge + step : edge + 29].astype(
            np.uint8
        )
        _, labels = cv2.connectedComponents(crop, connectivity=8)
        y = 18 + junction - middle
        seeds = [
            labels[b - 1, 0]
            for a, b in runs(crop[:, 0])
            if -2 <= b - y <= 25 and a - y < 20
        ]
        if not seeds:
            continue
        mask = labels == seeds[-1]
        top = mask.argmax(0)[mask.any(0)] - y
        if len(top) < 10 or top[0] < -6:
            continue
        rise = np.maximum.accumulate(top) - top
        near = int(rise[: 17 - step].max())
        far = int(rise[: 20 - step].max())
        if far >= 10 and near >= 6:
            return "衤", near
        if near <= 4:
            return "礻", near
    return None


def classify(ink, head):
    posts = pillars(ink)
    lines = list(figure_posts.bars(ink, 34, 56 if head == "bars" else 48))
    if not posts or len(lines) != 1:
        return None
    row, start, end = lines[0]
    if start > 24 or end < 45:
        return None
    if head == "bars":
        return altar(ink, posts, lines[0])
    if len(posts) > 2:
        return None
    a, b = posts[0]
    if not (21 <= a <= 48 and b <= 60 and 6 <= b - a <= 16):
        return None
    # The left diagonal must continue down and out to the left of the
    # upright. Without this check, 黹 can be mistaken for a short 礻.
    reach = ink[row + 10 : row + 87, : a - 6].any(1).nonzero()[0]
    if not len(reach) or reach[-1] < 45 or reach[0] < 20:
        return None
    first = ink[row + 10 : row + 74].argmax(1)
    if (first == 0).any() or first[0] < a + 3 or first.min() > a - 11:
        return None
    middle = int(np.argmax(first <= (a + b) // 2)) + row + 10
    joint = int(np.argmax(first <= a)) + row + 10
    if not (row + 13 <= middle <= row + 43 and 3 <= joint - middle <= 14):
        return None
    if np.count_nonzero(np.diff(first[: joint - row - 3]) > 1) > 3:
        return None
    if (
        not ink[joint + 14 : 144, a:b].any(1).all()
        or ink[124:141, 2 : a - 3].mean() > 0.13
    ):
        return None
    if ink[joint + 9 : joint + 21, b : b + 24].sum() < 35:
        return None
    trace = branch(ink, b, middle, joint)
    if trace:
        part, rise = trace
        return Reading(Structure(part, head), row, (a, b), joint, rise)
    return None


def read(image, *, isolated=False):
    if image.shape != (168, 168) or image.dtype != np.uint8:
        raise ValueError("Expected 160 ppem with four pixels of padding, ink=255")
    if not isolated and not image[:, 95:165].any():
        return None
    head = figure_left.observe(image)
    if not head:
        # Only rescue an upright when the bar itself bleeds into the last
        # row. Require agreement again on two thresholds one row above.
        votes = [figure_left.classify(image >= v) for v in (100, 150)]
        if (
            "vertical" in votes
            and None in votes
            and all(
                figure_left.classify(image >= v, trim_join=True) == "vertical"
                for v in (100, 150)
            )
        ):
            head = "vertical"
    if head:
        a = classify(image >= 100, head)
        if a:
            b = classify(image >= 150, head)
            if b and a.shape == b.shape:
                return a
    return None
