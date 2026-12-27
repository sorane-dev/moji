"""Fit only candidates whose serialized TrueType rendering preserves the source structure."""

from __future__ import annotations

import copy
from functools import lru_cache

import cv2
import freetype as ft
import numpy as np
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import ttProgram

if __package__:
    from .gothic_fit import Result, candidate, compile_face, frame, guide, resolve
    from .gothic_geometry import Outline
    from .gothic_quality import (
        compare_components,
        components,
        distant_ink,
        fit_error,
        ink,
        render,
        soft_iou,
        structure_error,
    )
    from .gothic_sources import Sources, accent
else:
    from gothic_fit import Result, candidate, compile_face, frame, guide, resolve
    from gothic_geometry import Outline
    from gothic_quality import (
        compare_components,
        components,
        distant_ink,
        fit_error,
        ink,
        render,
        soft_iou,
        structure_error,
    )
    from gothic_sources import Sources, accent


@lru_cache(maxsize=1)
def fonts(proto):
    cv2.setNumThreads(1)
    src = Sources(proto)
    return ft.Face(str(src.mj)), TTFont(src.ipa("g")), ft.Face(str(src.ipa("g")))


def validate(source, trial):
    error = structure_error(source, trial)
    if error:
        return error
    if compare_components(
        components(source, True), components(trial, True), True
    ).merged:
        return "merged"
    if distant_ink(source, trial) >= 128:
        return "distant"
    return None


def exact(teacher, face, name):
    glyph = copy.deepcopy(teacher["glyf"][name])
    if glyph.isComposite() or not glyph.numberOfContours or Outline(glyph).hits():
        raise ValueError(f"Cannot borrow {name}")
    glyph.program = ttProgram.Program()
    target = render(face, teacher.getGlyphID(name))
    actual = render(compile_face([glyph]), 1)
    if not ink(target) or not np.array_equal(target, actual):
        raise ValueError(f"IPAex outline for {name} did not survive serialization")
    return Result(glyph, target, 1.0, {"image": "ipa"})


def put_mark(body, original, box, zoom, separate=False):
    """Draw the IPAex mark in the bounding box of the original, retaining quadratics."""
    x, y, w, h = box
    scale = (
        zoom
        * 8.0
        * min(w / (original.xMax - original.xMin), h / (original.yMax - original.yMin))
    )
    # A dakuten can have flatter spacing than the paired IPAex mark. Preserve
    # each stroke's curvature and move their centres independently in that case.
    if separate:
        original = copy.deepcopy(original)
        span = (w * 8 / scale - (original.xMax - original.xMin)) / 2
        first, _ = original.endPtsOfContours
        if np.mean([x for x, _ in original.coordinates[: first + 1]]) < np.mean(
            [x for x, _ in original.coordinates[first + 1 :]]
        ):
            span *= -1
        for i, (u, v) in enumerate(original.coordinates):
            original.coordinates[i] = (u + (span if i <= first else -span), v)
    tx = (x + w / 2) * 8 - scale * (original.xMin + original.xMax) / 2
    ty = (226 - y - h / 2) * 8 - scale * (original.yMin + original.yMax) / 2
    pen = TTGlyphPen(None)
    if body is not None:
        body.draw(pen, None)
    original.draw(TransformPen(pen, (scale, 0, 0, scale, tx, ty)), None)
    glyph = pen.glyph()
    glyph.recalcBounds(None)
    return glyph


def attach(result, source, mark, box):
    face = compile_face([result.glyph])
    body = render(face, 1)
    fringe = cv2.dilate(body, np.ones((3, 3), np.uint8))
    for zoom, separate in (
        (1.0, False),
        (0.96, False),
        (1.0, True),
        (0.92, False),
        (0.88, False),
    ):
        if separate and box[2] <= box[3] * 1.15:
            continue
        symbol = put_mark(None, mark, box, zoom, separate)
        ink_mark = render(compile_face([symbol]), 1)
        if ((fringe >= 96) & (ink_mark >= 96)).any():
            continue
        glyph = put_mark(result.glyph, mark, box, zoom, separate)
        if Outline(glyph).hits():
            continue
        target = np.maximum(
            result.target, np.where(ink_mark >= 128, 255, 0).astype(np.uint8)
        )
        actual = render(compile_face([glyph]), 1)
        if not (fit_error(target, actual) or validate(source, actual)):
            result.params.update(mark=zoom, spaced=separate)
            result.glyph, result.target = glyph, target
            result.score = soft_iou(target, actual)
            return True
    return False


def alternatives(body, prediction, padded):
    initial = candidate(body, prediction, padded=padded)
    yield initial
    if initial.glyph is not None:
        # A local repair can separate two counters that survived but became one.
        raw = frame(prediction, padded).clip(0, 255).astype(np.uint8)
        if not padded:
            for level in (120, 140):
                corrected = guide(body, raw, level, 1.7)
                if 0.93 <= soft_iou(raw, corrected.astype(np.uint8)) < 1.0:
                    retry = candidate(body, corrected.astype(np.uint8), cut=level)
                    retry.params["local"] = True
                    yield retry
        for level in (120, 142, 160, 103):
            yield resolve(body, prediction, padded=padded, cut=level)


def fit_record(job):
    proto, gid, domain, name, prediction, padded = job
    face, gothic, teacher = fonts(proto)
    if domain == "ipa":
        return exact(gothic, teacher, name)
    source = render(face, gid)
    # U+02DA / U+030A is a ring above. Keep its original size and location.
    if name == "aj133" and gid == face.get_char_index(0x02DA):
        box = cv2.boundingRect((source >= 128).astype(np.uint8))
        mark = gothic["glyf"][gothic.getBestCmap()[0x00B0]]
        glyph = put_mark(None, mark, box, 1.0)
        target = render(compile_face([glyph]), 1)
        if not Outline(glyph).hits() and not validate(source, target):
            return Result(glyph, target, 1.0, {"image": "ring"})
    separated = accent(name, source)
    body = source if separated is None else separated[0]
    failures = Result()
    for result in alternatives(body, prediction, padded):
        failures.trials += result.trials
        failures.failures.update(result.failures)
        failures.rings.extend(result.rings[: max(0, 8 - len(failures.rings))])
        if result.glyph is None:
            continue
        actual = render(compile_face([result.glyph]), 1)
        reason = validate(body, actual)
        if reason:
            failures.failures[reason] += 1
            continue
        if separated:
            _, cp, box = separated
            mark = gothic["glyf"][gothic.getBestCmap()[cp]]
            if not attach(result, source, mark, box):
                failures.failures["accent"] += 1
                continue
        result.trials = failures.trials
        result.failures = failures.failures
        result.rings = failures.rings
        return result
    return failures
