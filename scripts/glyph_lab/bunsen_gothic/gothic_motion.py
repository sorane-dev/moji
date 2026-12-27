"""Project predicted movements onto safe TrueType Light and Bold deltas."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib import iup
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

if __package__:
    from ..motion_regularize import Profile, links
    from .gothic_geometry import Outline
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from motion_regularize import Profile, links

    from gothic_geometry import Outline

REGIONS = ((-1.0, -1.0, 0.0), (0.0, 1.0, 1.0))
# Fit on the review set to match the established Regular:Bold ink ratio.
GAIN = 0.35


def canonical_guide(guide, xy, ends):
    """Swap the direction cues if the largest ring opposes the motion teacher.

    Coordinates use the top-down training frame. Preserve the actual point order, the
    positions of off-curve controls and the winding *relationship* of holes and outers.
    """
    area = 0.0
    start = 0
    for end in ends:
        x, y = xy[start : end + 1].T
        signed = np.diff(x, append=x[0]) @ (y + np.roll(y, -1))
        if abs(signed) > abs(area):
            area = signed
        start = end + 1
    if area >= 0:
        return guide
    return guide[:, [0, 1, 4, 5, 2, 3, 7, 6, 9, 8, 10, 13, 14, 11, 12, 15]]


def smooth(outline, raw):
    """Regularize aligned, nearby and neighbouring controls separately on x and y."""
    if raw.shape != (len(outline.xy), 3, 2) or not np.isfinite(raw).all():
        raise ValueError("Unpaired or non-finite motion")
    xy = outline.xy * (1000.0 / 2048)
    adj = np.arange(len(xy)) + 1
    adj[outline.ends] = np.r_[0, outline.ends[:-1] + 1]
    # The middle axis is interpolated via avar, only Light and Bold are independent.
    offsets = raw[:, [0, 2], :] * np.array([2.048, -2.048])
    profile = Profile(0.42, 90.0, 8.0, 0.18)
    return np.stack(
        [
            spsolve(links(xy, adj, axis, profile), offsets[:, :, axis]).T
            for axis in range(2)
        ],
        axis=2,
    )


def compact(g, outline, d, side, steps):
    """Check the *expanded* movements. IUP is lossy even for integer input."""
    dense = [(int(x), int(y)) for x, y in d] + [(0, 0)] * 4
    coords = list(g.coordinates) + [(0, 0)] * 4
    ends = list(g.endPtsOfContours)
    for tol in (8.0, 4.0, 2.0):
        packed = iup.iup_delta_optimize(dense, coords, ends, tolerance=tol)
        if sum(p is not None for p in packed) > int(len(dense) * 0.65):
            break
        restored = np.ascontiguousarray(
            iup.iup_delta(packed, coords, ends), dtype=np.float64
        )
        if (
            not np.any(restored[-4:])
            and outline.protect(restored[:-4], side, steps) == 0
        ):
            return packed, tol
    return dense, 0.0


def variations(glyph, raw, *, gain=GAIN, steps=32):
    """Scale and constrain each side independently, keeping failed sides explicit."""
    outline = Outline(glyph)
    predicted = smooth(outline, raw) * gain
    result = []
    stats = []
    for side, v in enumerate(predicted):
        for scale in (1.0, 0.9, 0.75, 0.6, 0.5, 0.33, 0.2, 0.1):
            d = np.ascontiguousarray(np.rint(v * scale), dtype=np.float64)
            edits = outline.protect(d, side, steps, edit=True)
            if edits >= 0:
                packed, tol = compact(glyph, outline, d, side, steps)
                result.append(TupleVariation({"wght": REGIONS[side]}, packed))
                stats.append({"scale": scale, "iterations": edits, "tolerance": tol})
                break
        else:
            stats.append({"scale": 0.0, "iterations": -1, "tolerance": 0.0})
    return result, stats


def damp_near(glyph, delta, region, halo, *, upem=2048, baseline=226):
    """Ease only the controls near a disappearing counter or stroke toward Regular."""
    if not region.any() or halo <= 0:
        raise ValueError("Expected an affected region and a positive halo")
    pts = np.array(glyph.coordinates, dtype=np.float64) * (region.shape[0] / upem)
    pts[:, 1] = baseline - pts[:, 1]
    adj = np.arange(len(pts)) + 1
    adj[glyph.endPtsOfContours] = np.r_[0, np.asarray(glyph.endPtsOfContours[:-1]) + 1]
    # Include long edges with both endpoints outside the aperture.
    t = np.linspace(0.0, 1.0, 41)[None, :, None]
    samples = pts[:, None, :] * (1.0 - t) + pts[adj, None, :] * t
    tree = cKDTree(np.argwhere(region)[:, ::-1] + 0.5)
    dist = tree.query(samples)[0].min(axis=1)
    near = np.minimum(dist, dist[np.argsort(adj)])
    weight = np.clip((near - halo * 0.35) / (halo * 0.65), 0.0, 1.0)
    return np.ascontiguousarray(
        np.rint(delta * (weight**2 * (3.0 - 2.0 * weight))[:, None])
    )
