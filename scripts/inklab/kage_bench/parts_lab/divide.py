"""Infer two nonempty typesetting regions and return their visible ink bounds."""

import cv2
import numpy as np

from .pairs import bounds, trim


def evidence(pic):
    return cv2.resize(pic, (64, 64), interpolation=cv2.INTER_AREA)


def cut_component(pic, prob):
    # A black stroke should not end at a noisy 64 px upsampling boundary.
    # Small, disconnected components vote as a unit. A large component
    # spanning both sides may include a real contact, so allow a split.
    height, width = pic.shape
    field = cv2.resize(prob, (width, height), interpolation=cv2.INTER_LINEAR)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(
        (pic >= 64).astype("uint8"), 8
    )
    masses = np.bincount(labels.ravel(), pic.ravel(), minlength=n)
    votes = np.bincount(
        labels.ravel(), (field * pic).ravel(), minlength=n
    ) / np.maximum(masses, 1)
    firm = (
        (votes < 0.2) | (votes > 0.8) | (stats[:, -1] < int((pic >= 64).sum() * 0.21))
    )
    firm[0] = False
    seg = np.where(firm[labels], votes[labels], field) >= 0.5
    return pic * seg, pic * (~seg)


def split_boxes(pic, prob):
    first, second = cut_component(pic, prob)
    return pack_crops(first, second)


def pack_crops(first, second):
    a, b = bounds(first), bounds(second)
    return np.array((a, b)), np.stack([trim(first, a), trim(second, b)])


def straight(pic, axis):
    # Unlearned split. Find the least-ink interior line, allowing for
    # variations in component widths. An even split only breaks ties.
    start = bounds(pic)
    n = pic.shape[axis ^ 1]
    mass = pic.sum(axis=axis, dtype=np.float64) / 255
    inner = (np.arange(n) - start[axis]) / max(start[axis + 2], 1)
    line = np.convolve(mass, [0.25, 0.5, 0.25], mode="same") / n
    line += np.abs(inner - 0.5) * 0.048
    line[(inner < 0.165) | (inner > 0.835)] = np.inf
    k = np.argmin(line)
    return line[k], k


def gutter(pic):
    choices = [straight(pic, a) for a in range(2)]
    side = int(choices[1][0] < choices[0][0])
    n = pic.shape[1 - side]
    mask = np.arange(n) < choices[side][1]
    select = mask[:, None] if side else mask[None, :]
    return side, pack_crops(pic * select, pic * (~select))


def both(pic, prob):
    for axis in (0, 1):
        box, views = split_boxes(pic, prob[axis])
        if (box[:, 2:] < 4).any():
            _, k = straight(pic, axis)
            select = np.arange(pic.shape[1 - axis]) < k
            if axis:
                select = select[:, None]
            box, views = pack_crops(pic * select, pic * (~select))
        yield box, views
