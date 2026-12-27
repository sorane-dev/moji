"""Find short reversals and retract overextended knots in the saved MJ/GJ outlines."""

from __future__ import annotations

import ctypes
from copy import deepcopy

import freetype as ft
import numpy as np

if __package__:
    from .gothic_fit import compile_face
    from .gothic_geometry import Outline
    from .gothic_quality import fit_error, render, soft_iou
else:
    from gothic_fit import compile_face
    from gothic_geometry import Outline
    from gothic_quality import fit_error, render, soft_iou


def indices(xy, ends):
    """Use the same 24 FUnit short segment and angle as the release tests."""
    after = np.arange(1, len(xy) + 1)
    after[ends] = np.r_[0, ends[:-1] + 1]
    ab = xy[after] - xy
    bc = ab[after]
    dot = (ab * bc).sum(axis=1)
    length = (ab * ab).sum(axis=1)
    other = length[after]
    hits = (np.minimum(length, other) <= 24**2) & (
        dot < -0.995 * np.sqrt(length * other)
    )
    return after[hits].tolist()


def find(path, index):
    """Read native FUnits. FreeType may reuse the coordinate buffers on each load."""
    face = ft.Face(str(path), index=index)
    flags = ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP
    marked = {}
    for gid in range(face.num_glyphs):
        face.load_glyph(gid, flags)
        outline = face.glyph.outline._FT_Outline
        if not outline.n_points:
            continue
        points = np.frombuffer(
            ctypes.string_at(
                outline.points, outline.n_points * ctypes.sizeof(ft.FT_Vector)
            ),
            dtype=ctypes.c_long,
        ).reshape(-1, 2)
        ends = np.frombuffer(
            ctypes.string_at(
                outline.contours, outline.n_contours * ctypes.sizeof(ctypes.c_short)
            ),
            dtype=ctypes.c_short,
        )
        bad = indices(points.astype(np.float64), ends.astype(np.int32))
        if bad:
            marked[gid] = bad
    return marked


def marks(g):
    return indices(
        np.asarray(g.coordinates, dtype=np.float64),
        np.asarray(g.endPtsOfContours, dtype=np.int32),
    )


def neighbours(g, i):
    ends = g.endPtsOfContours
    k = next(j for j, end in enumerate(ends) if end >= i)
    start = ends[k - 1] + 1 if k else 0
    end = ends[k]
    return end if i == start else i - 1, start if i == end else i + 1


def moves(g, i):
    """Slide the on-curve knot along its long arm to meet the short handle.
    Do not send a knot halfway down a long straight stem for a tiny reversal.
    """
    xy = np.asarray(g.coordinates, dtype=np.float64)
    p, r = neighbours(g, i)
    if np.linalg.norm(xy[p] - xy[i]) < np.linalg.norm(xy[r] - xy[i]):
        p, r = r, p
    long, short = xy[p] - xy[i], xy[r] - xy[i]
    unit = long / np.linalg.norm(long)
    distance = short @ unit
    for extra in (1, 2, 4, 6):
        offset = min(distance + extra, np.linalg.norm(long) - 1)
        if offset < distance:
            continue
        trial = deepcopy(g)
        trial.coordinates[i] = tuple(map(int, np.rint(xy[i] + unit * offset)))
        trial.recalcBounds(None)
        yield trial, (i, r)
    if g.flags[r] & 1:
        return
    # A cusp between two short handles can be too tight to slide. Pull the
    # shorter handle in towards the next point on its own side instead.
    j = next((k for k in neighbours(g, r) if k != i), None)
    if j is None:
        return
    for fraction in (0.35, 0.5, 0.65, 0.8, 1.0):
        mid = xy[i] + fraction * short
        for length in (1, 3, 6):
            trial = deepcopy(g)
            trial.coordinates[i] = tuple(map(int, np.rint(mid)))
            direction = xy[j] - mid
            h = mid + direction * min(0.5, length / max(1, np.linalg.norm(direction)))
            trial.coordinates[r] = tuple(map(int, np.rint(h)))
            trial.recalcBounds(None)
            yield trial, (i, r)


def retract(g):
    before = deepcopy(g)
    pairs = []
    todo = set(marks(g))
    while todo:
        i = min(todo)
        ref = compile_face([g])
        images = {px: render(ref, 1, px, pad=px // 4) for px in (32, 64, 256, 512)}
        best = None
        for trial, pair in moves(g, i):
            if (
                (trial.xMin, trial.yMax) != (g.xMin, g.yMax)
                or set(marks(trial)) != todo - {i}
                or Outline(trial).hits()
            ):
                continue
            current = compile_face([trial])
            vals = {
                px: soft_iou(image, render(current, 1, px, pad=px // 4))
                for px, image in images.items()
            }
            if best is None or sum(vals.values()) > best[0]:
                best = (sum(vals.values()), trial, pair)
        if best is None:
            raise ValueError(f"Could not retract knot {i}")
        _, g, pair = best
        pairs.append(pair)
        todo.remove(i)
    original = compile_face([before])
    current = compile_face([g])
    scores = {}
    for px in (16, 32, 64, 256, 512):
        a, b = (render(f, 1, px, pad=px // 4) for f in (original, current))
        scores[px] = soft_iou(a, b)
        if px == 256 and (fit_error(a, b) or fit_error(b, a)):
            raise ValueError("Changed topology during knot repair")
    if min(scores.values()) < 0.9995 or scores[256] < 0.9998:
        raise ValueError("Visible change during knot repair")
    return g, pairs, scores
