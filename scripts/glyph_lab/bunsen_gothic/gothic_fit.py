"""Shared regular and rescue fitting. A failed ring must never silently remove a stroke."""

from __future__ import annotations

import io
from collections import Counter
from dataclasses import dataclass, field

import cv2
import freetype as ft
import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.roundingPen import RoundingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

if __package__:
    from .gothic_geometry import Outline
    from .gothic_quality import (
        fit_error,
        ink,
        missing_region,
        render,
        soft_iou,
        structure_error,
    )
else:
    from gothic_geometry import Outline
    from gothic_quality import (
        fit_error,
        ink,
        missing_region,
        render,
        soft_iou,
        structure_error,
    )


def unit(x):
    return x / np.maximum(1.0e-6, np.linalg.norm(x, axis=1, keepdims=True))


def portion(k, raw):
    order = {int(p[0]) * 4096 + int(p[1]): i for i, p in enumerate(raw)}
    v = np.array([order[int(p[0]) * 4096 + int(p[1])] for p in k])
    length = (np.roll(v, -1) - v) % len(raw)
    if (length < 1).any() or length.sum() != len(raw):
        raise ValueError("retraced or degenerate ring")
    a = np.repeat(np.arange(len(k)), length)
    start = np.cumsum(length) - length
    t = (np.arange(len(a)) - start[a]) / length[a]
    return a, t, np.roll(raw, -v[0], axis=0)


def ring(raw, size, eps, axis):
    scale = 1000.0 / size
    pts = cv2.approxPolyDP(raw, eps / scale, True).reshape(-1, 2)
    if len(pts) < 3:
        raise ValueError("lost component")
    idx, t, all_xy = portion(pts, raw[:, 0])
    p = (pts + 0.5) * scale
    sample = (all_xy + 0.5) * scale
    mid = (t > 0.14) & (t < 0.86)
    chord = np.roll(p, -1, axis=0) - p
    n = len(p)
    length = np.linalg.norm(chord, axis=1)
    a = idx[mid]
    u = sample[mid]
    count = np.bincount(a, minlength=n)
    avg = np.stack(
        [np.bincount(a, weights=col, minlength=n) for col in u.T], axis=1
    ) / np.maximum(count[:, None], 1)
    avg[count < 2] = (p + 0.5 * chord)[count < 2]
    v = u - avg[a]
    along = (v * chord[a]).sum(1)
    tangent = np.stack(
        [np.bincount(a, weights=col * along, minlength=n) for col in v.T], axis=1
    )
    tangent[count < 4] = chord[count < 4]
    direction = unit(tangent)
    wrong = (unit(chord) * direction).sum(1) < 0.94
    direction[wrong] = unit(chord)[wrong]
    follow = np.abs(direction) < axis + np.minimum(
        0.055, 2.4 / np.maximum(1, length[:, None])
    )
    align = follow.any(1) & (length > 10.0)
    direction[follow & align[:, None]] = 0
    direction = unit(direction)
    before = np.roll(direction, 1, axis=0)
    dot = (direction * before).sum(1)
    tangent = unit(direction + before)
    smooth = dot > 0.70
    prev = np.roll(avg, 1, axis=0)
    normal = np.column_stack((-direction[:, 1], direction[:, 0]))
    left = np.roll(normal, 1, axis=0)
    denom = (left * direction).sum(axis=1)
    shift = ((prev - avg) * left).sum(axis=1) / np.where(abs(denom) > 0.38, denom, 1.0)
    joint = avg + shift[:, None] * direction
    move = np.linalg.norm(joint - p, axis=1)
    ok = (~smooth) & (abs(denom) > 0.38) & (move < 2.35 * eps)
    p[ok] = joint[ok]
    straight = align & (length > 30.0)
    at = np.roll(straight, 1)
    tangent[at] = before[at]
    tangent[straight] = direction[straight]
    for j in (0, 1):
        keep = follow[:, j] & align
        p[keep, j] = avg[keep, j]
        p[(np.flatnonzero(keep) + 1) % n, j] = avg[keep, j]
    outgoing = np.where(smooth[:, None], tangent, direction)
    incoming = np.where(smooth[:, None], tangent, before)
    endpoint = np.roll(p, -1, axis=0)
    delta = endpoint - p
    span = np.linalg.norm(delta, axis=1)
    curved = (smooth | np.roll(smooth, -1)) & ~straight & (span > eps)
    a_c = p + outgoing * span[:, None] * 0.335
    b_c = endpoint - np.roll(incoming, -1, axis=0) * span[:, None] * 0.335
    widths = 1 + 2 * curved.astype(np.int64)
    starts = np.cumsum(widths) - widths
    xy = np.empty((int(widths.sum()), 2))
    tags = np.full(len(xy), 2, dtype=np.uint8)
    tags[starts] = 1
    xy[starts] = p
    xy[starts[curved] + 1] = a_c[curved]
    xy[starts[curved] + 2] = b_c[curved]
    return tags, xy


class LostRing(ValueError):
    def __init__(self, hole, area, reason):
        self.kind = "inner" if hole else "outer"
        self.area = round(area / 9.0, 3)
        self.reason = str(reason)
        super().__init__(f"{self.kind} ring ({self.area}px²): {reason}")


def trace(smooth, cut, eps, axis, padded=False, ascender=1802):
    """Trace all contours together or reject the candidate. The input is already at 3x."""
    contours, hierarchy = cv2.findContours(
        (smooth >= cut).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE
    )
    if hierarchy is None:
        return None
    pen = TTGlyphPen(None)
    cu = Cu2QuPen(RoundingPen(pen), max_err=2.0, reverse_direction=False)
    kept = set()
    for i, poly in enumerate(contours):
        parent = hierarchy[0, i, 3]
        hole = parent != -1
        area = abs(cv2.contourArea(poly))
        if area < 7 or (hole and parent not in kept):
            # RETR_CCOMP returns the parent first. An ignored speck cannot leave a black orphan.
            if area >= 108:
                raise LostRing(hole, area, "missing outer")
            continue
        try:
            try:
                tags, xy = ring(poly, 768, eps, axis)
            except ValueError as error:
                if str(error) != "lost component" or area < 108:
                    raise
                # A thin but long stroke can collapse to two vertices at the global tolerance.
                tags, xy = ring(poly, 768, min(1.5, eps / 2), axis)
            if padded:
                xy = (xy - 500.0) * 1.25 + 500.0
            xy = xy * (2048.0 / 1000.0)
            xy[:, 1] = float(ascender) - xy[:, 1]
            on = xy[tags == 1]
            x, y = on.T
            signed = np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)
            if len(on) < 3 or not np.isfinite(signed) or signed == 0:
                raise ValueError("degenerate polygon")
        except ValueError as exc:
            if area >= 108:
                raise LostRing(hole, area, exc) from exc
            continue
        if (signed > 0) != hole:
            tags = np.concatenate((tags[:1], tags[1:][::-1]))
            xy = np.concatenate((xy[:1], xy[1:][::-1]))
        pts = xy.tolist()
        cu.moveTo(pts[0])
        j = 1
        while j < len(tags):
            if tags[j] == 1:
                cu.lineTo(pts[j])
                j += 1
            else:
                cu.curveTo(pts[j], pts[j + 1], pts[(j + 2) % len(pts)])
                j += 3
        cu.closePath()
        kept.add(i)
    glyph = pen.glyph()
    if not glyph.numberOfContours or glyph.numberOfContours != len(kept):
        return None
    glyph.recalcBounds(None)
    return glyph


def trial_font(glyphs):
    """Use the same em, baseline and bearings as the assembled MJ face."""
    letters = {
        ".notdef": TTGlyphPen(None).glyph(),
        **{f"g{i}": g for i, g in enumerate(glyphs)},
    }
    fb = FontBuilder(2048, isTTF=True)
    fb.setupGlyphOrder(list(letters))
    fb.setupCharacterMap({65: "g0"})
    fb.setupGlyf(letters)
    fb.setupHorizontalMetrics(
        {name: (2048, getattr(g, "xMin", 0)) for name, g in letters.items()}
    )
    fb.setupHorizontalHeader(ascent=1802, descent=-246)
    fb.setupNameTable({"familyName": "Gothic Fit", "styleName": "Regular"})
    fb.setupOS2(
        sTypoAscender=1802, sTypoDescender=-246, usWinAscent=1802, usWinDescent=246
    )
    fb.setupPost()
    return fb.font


def compile_face(glyphs):
    """Serialize the integer quadratics to a minimal TTF and read them through FreeType."""
    buf = io.BytesIO()
    trial_font(glyphs).save(buf)
    return ft.Face.from_bytes(buf.getvalue())


def frame(image, padded):
    if padded:
        return cv2.resize(
            image.astype(np.float32), (320, 320), interpolation=cv2.INTER_CUBIC
        )[32:288, 32:288]
    return image


def binary(image, cut, padded):
    return (frame(image, padded) >= cut).astype(np.uint8) * 255


def criteria(img, src):
    if np.any(img[[0, -1]] > 64) or np.any(img[:, [0, -1]] > 64):
        return "edge"
    if not 1.015 <= ink(img) / max(1, ink(src)) <= 2.15:
        return "weight"
    if soft_iou(img, src) < 0.48:
        return "placement"
    return structure_error(src, img)


def attempts(cut, eps, deep):
    for offset in (0, -1, 1, -2, 2, -4, 4, -7, 7):
        yield cut + offset, eps, 0.041, 0.0
    for tol in (4.1, 3.25):
        for offset in (0, -1, 1, -2, 2, -4, 4):
            yield cut + offset, tol, 0.027, 0.0
    if deep:
        for sigma in (0.0, 0.9, 1.4):
            for offset in (0, -1, 1, -3, 3, -6, 6, -9, 9, -12, 12, -15, 15):
                for tol, axis in ((4.4, 0.04), (3.15, 0.018), (2.25, 0.01)):
                    yield cut + offset, tol, axis, sigma


@dataclass
class Result:
    glyph: object | None = None
    target: np.ndarray | None = None
    score: float = 0.0
    params: dict = field(default_factory=dict)
    trials: int = 0
    failures: Counter = field(default_factory=Counter)
    rings: list = field(default_factory=list)

    def report(self):
        return {
            "passed": self.glyph is not None,
            "iou": self.score,
            "params": self.params,
            "trials": self.trials,
            "rejected": dict(self.failures),
            "rings": self.rings,
        }


def fit(
    source,
    image,
    *,
    padded=False,
    cut=127.5,
    eps=5.6,
    deep=False,
    minimum=0.0,
    reference=None,
):
    """Retry against a fixed reference, never changing the evaluation mask to match a retry."""
    result = Result()
    target = binary(image, cut, padded) if reference is None else reference
    if not ink(target) or not ink(source):
        result.failures["empty_input"] += 1
        return result
    last = None
    for value, tol, axis, sigma in attempts(cut, eps, deep):
        result.trials += 1
        if last != sigma:
            last = sigma
            smooth = cv2.GaussianBlur(image, (0, 0), sigma) if sigma else image
            scaled = cv2.resize(
                smooth.astype(np.float32), (768, 768), interpolation=cv2.INTER_CUBIC
            )
        try:
            glyph = trace(scaled, value, tol, axis, padded)
        except LostRing as exc:
            result.failures["ring"] += 1
            if len(result.rings) < 8:
                result.rings.append(
                    {
                        "attempt": result.trials,
                        "kind": exc.kind,
                        "area": exc.area,
                        "error": exc.reason,
                    }
                )
            continue
        if glyph is None:
            result.failures["empty_fit"] += 1
            continue
        if Outline(glyph).hits() != 0:
            result.failures["geometry"] += 1
            continue
        actual = render(compile_face([glyph]), 1)
        error = fit_error(target, actual) or structure_error(source, actual)
        if error:
            result.failures[error] += 1
            continue
        score = soft_iou(target, actual)
        if score < minimum:
            result.failures["below_baseline"] += 1
            continue
        result.glyph = glyph
        result.target = target
        result.score = score
        result.params = {
            "cut": float(value),
            "eps": float(tol),
            "axis": axis,
            "sigma": sigma,
        }
        break
    return result


def set_metrics(tt, name, glyph, source):
    """Keep the original advance and vertical origin even if the fitted bbox changed."""
    advance, tsb = source["vmtx"][name]
    old_ymax = getattr(source["glyf"][name], "yMax", 0)
    tt["vmtx"][name] = (advance, old_ymax + tsb - glyph.yMax)
    tt["hmtx"][name] = (source["hmtx"][name][0], glyph.xMin)


def edge(image):
    return bool(np.any(image[[0, -1]] > 64) or np.any(image[:, [0, -1]] > 64))


def padded_input(face, gid):
    return cv2.resize(
        render(face, gid, pad=32), (256, 256), interpolation=cv2.INTER_AREA
    )


def guide(source, prediction, cut, inset):
    """Restore only a missing interior or stroke. Leave the rest of the prediction untouched."""
    mask = binary(prediction, cut, False)
    fill = missing_region(source, mask, False)
    white = missing_region(source, mask, True)
    gap = np.zeros_like(white)
    if white.any():
        # Give each narrow counter its own inset, even when a wider neighbour is also lost.
        n, labels = cv2.connectedComponents(white, connectivity=4)
        distance = cv2.distanceTransform(white, cv2.DIST_L2, 5)
        for k in range(1, n):
            region = labels == k
            d = distance[region]
            gap[region] = np.clip(
                128 + (d - min(d.max() * 0.58, inset + 0.5)) * 100, 0, 255
            ).astype(np.uint8)
        rim = cv2.dilate(white, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
        fill = cv2.max(fill, cv2.min(rim, source))
    support = cv2.GaussianBlur(fill, (0, 0), 1.15)
    adjusted = np.minimum(
        np.maximum(prediction.astype(np.float32), support),
        255.0 - gap.astype(np.float32),
    )
    # Limit smoothing to the edited area, without changing the prediction's global contrast.
    delta = cv2.GaussianBlur(adjusted - prediction, (0, 0), 0.8)
    return np.clip(prediction + delta, 0.0, 255.0)


def proposals(source, pred, padded, cut, guidance):
    p = pred.astype(np.float32)
    sharp = np.clip(1.6 * p - 0.6 * cv2.GaussianBlur(p, (0, 0), 1.4), 0, 255)
    for img, kind in ((pred, "standard"), (sharp, "sharp")):
        for level in dict.fromkeys(
            (cut, 127.5, 142.0, 112.0, 156.0, 100.0, 170.0, 184.0)
        ):
            yield img, level, {"image": kind, "padded": padded}
    if guidance:
        # Apply local corrections in the original em, then project only the difference
        # back into the padded prediction. Ink outside the em remains untouched.
        restored = frame(pred, padded)
        for level in dict.fromkeys((cut, 120.0, 140.0, 155.0, 107.0, 164.0)):
            unedited = binary(restored, level, False)
            for inset in (1.7, 0.9, 2.6):
                img = guide(source, restored, level, inset)
                if padded:
                    change = np.pad(img - restored, 32)
                    img = np.clip(
                        p
                        + cv2.resize(change, (256, 256), interpolation=cv2.INTER_AREA),
                        0,
                        255,
                    )
                similarity = soft_iou(unedited, binary(img, level, padded))
                if not 0.93 <= similarity < 1.0:
                    continue
                yield (
                    img,
                    level,
                    {
                        "image": "guided",
                        "padded": padded,
                        "inset": inset,
                        "before_iou": similarity,
                    },
                )


def resolve(source, raw, *, padded=False, cut=127.5, deep=False, guidance=True):
    """Try alternative thresholds for a rescue. No path bypasses post-fit checks."""
    pred = cv2.GaussianBlur(raw, (0, 0), 0.75)
    result = Result()
    if edge(pred):
        result.failures["edge"] += 1
        return result
    restored = frame(pred, padded).clip(0, 255).astype(np.uint8)
    mass = max(1, ink(source))
    # A single horizontal, e.g. 一, more than doubles in thickness. For very sparse
    # glyphs require strong source coverage instead of treating this as misplacement.
    sparse = (
        mass < 0.06 * 255 * source.size and ink(cv2.min(restored, source)) / mass > 0.85
    )
    upper = 2.8 if sparse else 2.30
    if not 0.80 <= ink(restored) / mass <= upper or (
        not sparse and soft_iou(restored, source) < 0.38
    ):
        result.failures["placement"] += 1
        return result
    for img, level, settings in proposals(source, pred, padded, cut, guidance):
        target = binary(img, level, settings["padded"])
        why = structure_error(source, target)
        if why:
            result.failures[why] += 1
            continue
        if not 0.78 <= ink(target) / mass <= upper + 0.02:
            result.failures["mass"] += 1
            continue
        trial = fit(
            source,
            img,
            padded=settings["padded"],
            cut=level,
            deep=deep,
            reference=target,
        )
        result.rings.extend(trial.rings[: max(0, 8 - len(result.rings))])
        result.failures.update(trial.failures)
        result.trials += trial.trials
        if trial.glyph is not None:
            result.glyph = trial.glyph
            result.target = target
            result.score = trial.score
            result.params = {**trial.params, "target_cut": level, **settings}
            return result
    return result


def stabilize(source, prediction):
    """Smooth subpixel ripple. Reconnect portions where the source has substantial unsupported ink."""
    p = cv2.GaussianBlur(prediction, (0, 0), 2.0).astype(np.float32)
    brush = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 5))
    prior = cv2.GaussianBlur(cv2.dilate(source.astype(np.float32), brush), (0, 0), 2.0)
    p = 0.9 * p + 0.1 * prior
    halo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
    outside = (source >= 128) & (cv2.dilate(p, halo) < 120)
    if outside.any():
        _, labels, stats, _ = cv2.connectedComponentsWithStats(
            outside.astype(np.uint8), connectivity=8
        )
        keep = stats[:, 4] >= 48
        keep[0] = False
        if keep.any():
            region = keep[labels].astype(np.float32)
            border = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
            strength = cv2.GaussianBlur(cv2.dilate(region, border), (0, 0), 3.5)
            p += np.maximum(0.0, prior - p) * strength
    return np.clip(p, 0.0, 255.0).astype(np.uint8)


def candidate(source, raw, *, padded=False, cut=120.0, refine=True, deep=False):
    """Evaluate a prediction in its own frame before the regular/rescue fit."""
    if refine and not edge(cv2.GaussianBlur(raw, (0, 0), 0.75)):
        input_mask = source
        if padded:
            input_mask = cv2.resize(
                np.pad(source, 32), (256, 256), interpolation=cv2.INTER_AREA
            )
        result = resolve(
            source, stabilize(input_mask, raw), padded=padded, cut=cut, deep=deep
        )
        if result.glyph is not None:
            result.params["stabilized"] = True
            return result
    return resolve(source, raw, padded=padded, cut=cut, deep=deep)
