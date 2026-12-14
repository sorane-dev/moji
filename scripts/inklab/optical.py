"""Make a compatible optical-size master from a generated quadratic outline.

Estimate local black thickness and the white gap by sampling normals at the
middle of each segment, not by globally expanding a raster after typesetting.
Only intended for the all-off-curve outlines produced by sorts_font.shape.
"""

import numpy as np
import cv2
from fontTools.ttLib.tables.TupleVariation import TupleVariation

LIMIT = 1.0


def dimensions(points, ends):
    pos = np.arange(len(points))
    before = pos - 1
    after = pos + 1
    end = np.flatnonzero(ends)
    start = np.r_[0, end[:-1] + 1]
    before[start] = end
    after[end] = start
    left = points[before]
    right = points[after]
    # t=.5 on the segment controlled by the current point.
    mid = (left + 6 * points + right) / 8.0
    tangent = (right - left) * 0.5
    speed = np.linalg.norm(tangent, axis=1)
    normal = tangent[:, ::-1] * np.array([-1.0, 1.0]) / np.maximum(speed, 0.001)[:, None]
    return before, after, mid, normal, speed


def distance(mask, z, normal, scale, origin):
    # 2.5 units per sample. Probe black inwards and white outwards.
    rays = np.arange(4.0, 84.0, 2.5, dtype="float32")
    grid = ((z[:, None, :] + normal[:, None, :] * rays[None, :, None] - origin) * scale).astype(
        "float32"
    )
    ink = (
        cv2.remap(mask, grid, None, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        > 128
    )
    return ink, rays


def probe(points, ends):
    prev, next, mid, normal, speed = dimensions(points, ends)
    origin = points.min(0) - 100
    scale = 0.35
    dims = np.ceil((points.max(0) - origin + 100.0) * scale).astype(int)
    mask = np.zeros(dims[::-1], "uint8")
    # Sample each quadratic twice for width probes. The curves used for
    # typesetting remain actual quadratics with unmodified point flags.
    edge = np.stack([0.5 * (points[prev] + points), mid], 1)
    p = np.rint((edge - origin) * (scale * 16.0)).astype("int32").reshape(-1, 2)
    contours = np.split(p, 2 * (np.flatnonzero(ends)[:-1] + 1))
    cv2.fillPoly(mask, contours, 255, lineType=cv2.LINE_AA, shift=4)
    # Orient normals from the actual ink, including negative contours.
    plus, rays = distance(mask, mid, normal, scale, origin)
    minus, _ = distance(mask, mid, -normal, scale, origin)
    reverse = plus[:, 0] & ~minus[:, 0]
    normal[reverse] *= -1.0
    confident = plus[:, 0] != minus[:, 0]
    dark = np.where(reverse[:, None], plus, minus)
    light = ~np.where(reverse[:, None], minus, plus)

    def width(field):
        return np.argmax(np.c_[~field, np.ones(len(field), bool)], 1) * 2.5 + rays[0] - 1.25

    return prev, next, normal, speed, width(dark), width(light), confident


def integral(p, prev, nxt):
    a = (p + p[prev]) * 0.5
    c = (p + p[nxt]) * 0.5

    def cross(a, b):
        return float(np.sum(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]))

    return (2 * cross(a, p) + 2 * cross(p, c) + cross(a, c)) / 6.0


def master(nodes, kind="fine", gain=LIMIT, tiny=False, measure=None):
    p, on, ends = nodes
    if np.any(on) or not ends[-1]:
        raise ValueError("optical master requires closed off-curve loops")
    if kind not in ("fine", "uniform", "balanced"):
        raise ValueError(kind)
    prev, nxt, normal, speed, black, white, trust = probe(p, ends) if measure is None else measure
    # A 24-pixel em is 18 pt under a 96 dpi interpretation. Give high
    # priority to strokes whose width falls below about one screen pixel.
    target = 60.0 if tiny else 49.0
    ceiling = 22.0 if tiny else 18.0
    distance = (
        np.clip(0.52 * (target - black), 0.0, 20.0)
        if tiny
        else np.clip(0.52 * (target - black), 0.0, 14.0)
    )
    clearance = np.minimum(np.maximum((white - 12.0) * (0.35 if tiny else 0.32), 0.0), ceiling)
    amount = np.minimum(clearance, distance) * trust
    fine = amount.copy()
    if kind == "uniform":
        # Equal first-order area budget along the same usable contour, for
        # a comparison that does not reward the mode with more overall ink.
        goal = amount @ speed
        low, high = 0.0, ceiling
        for _ in range(14):
            m = 0.5 * (low + high)
            if (np.minimum(m, clearance) * trust) @ speed < goal:
                low = m
            else:
                high = m
        amount = np.minimum(high, clearance) * trust

    # Mirror the optical displacement over a short arc, not into neighboring
    # disconnected strokes. Damping the vector near a tip prevents spikes.
    def smooth(size):
        delta = size[:, None] * normal
        for _ in range(2):
            delta = 0.56 * delta + 0.22 * (delta[prev] + delta[nxt])
        delta *= float(gain)
        mag = np.linalg.norm(delta, axis=1)
        if tiny:
            # Extra room on long straight segments where successive normals
            # agree. Retain tighter bounds on loops and turns.
            straight = np.maximum(0, (normal[prev] * normal[nxt]).sum(1)) ** 2
            cap = np.minimum(0.36 * white, 0.52 * speed + 4.0 + 13.0 * straight)
        else:
            cap = np.minimum(0.34 * white, 0.54 * speed + 3.5)
        delta *= np.minimum(1.0, cap / (mag + 0.0001))[:, None]
        return delta

    delta = smooth(amount)
    if kind == "balanced":
        # Return most of the extra ink at broad parts of the same glyph,
        # where a move to the inside can also reopen a shrinking counter.
        spare = (
            np.clip((black - (66.0 if tiny else 57.0)) * 0.45, 0.0, 8.0 if tiny else 4.0) * trust
        )
        inward = smooth(spare)
        area = integral(p, prev, nxt)
        requested = integral(p + delta, prev, nxt) - area
        capacity = integral(p + delta, prev, nxt) - integral(p + delta - inward, prev, nxt)
        if abs(capacity) > 1:
            take = np.clip(0.72 * requested / capacity, 0.0, 1.0)
            delta -= take * inward
    if kind == "uniform":
        # Match the integrated quadratic area, including the smoothing step.
        a0 = integral(p, prev, nxt)
        target = integral(p + smooth(fine), prev, nxt) - a0
        f = 1.0
        for _ in range(3):
            actual = integral(p + delta * f, prev, nxt) - a0
            if abs(actual) > 0.001:
                f = np.clip(f * target / actual, 0.0, 1.5)
        delta *= f
    return (p + delta, on, ends)


def versions(nodes, kind, gain):
    measure = probe(nodes[0], nodes[2])
    small = master(nodes, kind, gain * 5.0 / 6.0, measure=measure)
    tiny = master(nodes, kind, gain, tiny=True, measure=measure)
    shifts = []
    for stop, variant in [((-1.0, -1.0, 0.0), tiny), ((0.0, 1.0, 1.0), nodes)]:
        delta = np.rint(variant[0]).astype("int32") - np.rint(small[0]).astype("int32")
        coords = [tuple(v) for v in delta.tolist()] + [(0, 0)] * 4
        shifts.append(TupleVariation({"opsz": stop}, coords))
    return small, shifts


def attach(builder, values):
    sizes = [(12, "Text"), (18, "Reading"), (48, "Display")]
    builder.setupFvar(
        [("opsz", 12, 18, 48, "Optical size")],
        [dict(location={"opsz": w}, stylename=t) for w, t in sizes],
    )
    builder.setupGvar(values)
    builder.setupStat(
        [
            dict(
                tag="opsz",
                name="Optical size",
                values=[dict(value=w, name=t, flags=2 if w == 18 else 0) for w, t in sizes],
            )
        ]
    )
