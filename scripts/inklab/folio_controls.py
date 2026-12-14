"""Explicit slant/size/weight control and book-conditioned brush codes."""

from dataclasses import dataclass
import cv2
import numpy as np

from folio_style import FEATURES

cv2.setNumThreads(1)


@dataclass
class Treatment:
    estimator: str = "none"
    ratio: float = 0.0
    take: int = 16
    amount: float = 1.0
    geometric: bool = False


PRESETS = {
    "neutral": Treatment(),
    "geometry": Treatment(geometric=True),
    "palette": Treatment("palette"),
    "choice": Treatment("none", 1.0),
    "both": Treatment("palette", 1.0),
    "invert": Treatment("invert"),
    "fitted": Treatment("invert", 1.0),
    "single": Treatment("palette", 1.0, 1),
    "four": Treatment("palette", 1.0, 4),
    "panel": Treatment("trained"),
    "panel_pick": Treatment("trained", 1.0),
    "panel_one": Treatment("trained", 0.0, 1),
    "panel_four": Treatment("trained", 0.0, 4),
    "panel_less": Treatment("trained", 0.0, 16, 0.55),
    "panel_more": Treatment("trained", 0.0, 16, 1.5),
    "panel_null": Treatment("trained", 0.0, 16, 0.0),
}


def transforms(space, cue, labels):
    # A constant four-parameter correction per reference sheet. Work in
    # log scale for strictly positive quantities. Clamp small samples.
    def number(key, log=True):
        k = FEATURES.index(key)
        x = cue.obs[:, :, k]
        base = space.base[labels, k]
        if log:
            q = np.log((x + 0.001) / (base + 0.001))
        else:
            q = x - base
        return np.mean(q.clip(-0.6, 0.6), 1)

    sx = np.exp(0.75 * number("wx").clip(-0.19, 0.19))
    sy = np.exp(0.75 * number("wy").clip(-0.19, 0.19))
    slope = (0.72 * number("slant", False)).clip(-0.22, 0.22)
    ink = np.exp(0.9 * number("density").clip(-0.45, 0.45))
    return np.column_stack([sx, sy, slope, ink])


def warp(img, ctrl):
    a, b, s, amount = ctrl
    matrix = np.asarray([[a, s, 31.5 * (1.0 - a - s)], [0.0, b, 31.5 * (1.0 - b)]], np.float32)
    target = amount * float(img.sum())
    x = cv2.warpAffine(img, matrix, (64, 64), flags=cv2.INTER_LINEAR)
    z = float(x.sum())
    if abs(z - target) < 20:
        return x
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    effect = cv2.dilate(x, kernel) if target > z else cv2.erode(x, kernel)
    weight = min(0.88, abs(target - z) / max(1.0, abs(float(effect.sum()) - z)))
    return cv2.addWeighted(x, 1.0 - weight, effect, weight, 0.0)


def induced(brush, spec, ink, sy, rounds, network=None, stored=None):
    cue = brush.reference(ink, sy)
    net = brush.net
    if spec.estimator == "invert":
        delta = brush.invert(cue, ink, sy, rounds) if stored is None else stored
    elif spec.estimator == "palette":
        delta = cue.delta
    elif spec.estimator == "none":
        delta = np.zeros_like(cue.delta)
    elif spec.estimator == "trained":
        from folio_model import condition

        net = network.flow
        delta = condition(network, cue)
    else:
        raise ValueError(spec.estimator)
    target = transforms(brush.space, cue, sy)
    return net, dict(code=delta.astype("float32") * spec.amount, weight=cue.weight, controls=target)
