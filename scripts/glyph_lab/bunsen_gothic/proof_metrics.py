"""Compare two static Gothic OTCs using the same glyph IDs, sizes and origins."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations

import cv2
import freetype as ft
import numpy as np

from .gothic_contacts import assign, pairs
from .gothic_quality import compare_components, components, render, soft_iou
from .gothic_screen import MIN_OVERLAP, changes
from .gothic_style import measure
from .gothic_variants import grouped

SIZES = (9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 24, 32, 48, 64, 128, 256)
TEXT = (16, 24, 32, 48, 64, 96, 128, 256)


def jis_kanji():
    for row in range(16, 85):
        for col in range(1, 95):
            try:
                char = bytes((row + 160, col + 160)).decode("euc_jp")
            except UnicodeDecodeError:
                continue
            yield char


def jis(before, after, ipaex):
    """Exact unhinted masks at eight sizes. Report intentional shape differences too."""
    results = []
    for char in jis_kanji():
        gid = before.get_char_index(ord(char))
        ref_id = ipaex.get_char_index(ord(char))
        if not gid or not ref_id or after.get_char_index(ord(char)) != gid:
            raise ValueError(f"Missing JIS glyph {char}")
        scores = [[], []]
        for size in (12, 14, 16, 20, 24, 32, 64, 256):
            opts = {"size": size, "pad": size // 4, "baseline": round(size * 226 / 256)}
            ref = render(ipaex, ref_id, **opts)
            for out, face in zip(scores, (before, after), strict=True):
                out.append(np.array_equal(render(face, gid, **opts), ref))
        results.append((char, gid, all(scores[0]), all(scores[1])))
    return results


def connections(face, gid, anchors):
    """Check the same two interior ink points under ten rasterisation conditions."""
    joined = missing = 0
    for size in (256, 512, 1024, 2048):
        mask = render(face, gid, size, baseline=round(size * 1802 / 2048))
        high = size == 2048
        for cut in (128,) if high else (64, 128, 192):
            _, labels = cv2.connectedComponents(
                (mask >= cut).astype(np.uint8), connectivity=4 if high else 8
            )
            for point in anchors:
                x, y, u, v = (int(size * coord) for coord in point)
                a, b = labels[y, x], labels[v, u]
                if not a or not b:
                    missing += 1
                elif a == b:
                    joined += 1
    return joined, missing


def shifted(face, gid, size, phase):
    if phase == (0, 0):
        return render(face, gid, size, pad=size // 4)
    matrix = ft.Matrix(65536, 0, 0, 65536)
    face.set_transform(matrix, ft.Vector(*phase))
    try:
        return render(face, gid, size, pad=size // 4)
    finally:
        face.set_transform(matrix, ft.Vector(0, 0))


def variant_pairs(font):
    return sorted(
        {pair for group in grouped(font).values() for pair in combinations(group, 2)}
    )


def similar_pairs(face, gids, edits):
    """Find visually similar GJ forms, independently of their encoded sequences."""
    ids = sorted(gids)
    masks = np.asarray([render(face, k, 32) for k in ids], np.float32)
    unit = masks.reshape(len(ids), -1)
    lengths = np.linalg.norm(unit, axis=1)
    if not np.all(lengths):
        raise ValueError("Empty GJ glyph at 32px")
    unit /= lengths[:, None]
    subset = [i for i, k in enumerate(ids) if k in edits]
    result = set()
    for start in range(0, len(subset), 128):
        batch = subset[start : start + 128]
        # The 32px cosine match is only a prefilter. Retain pairs with
        # substantial common ink in a separate 256px rendering.
        scores = unit[batch] @ unit.T
        for n, i in enumerate(batch):
            a = ids[i]
            for j in np.flatnonzero(scores[n] > 0.86):
                b = ids[j]
                if a == b or (b in edits and b < a):
                    continue
                if soft_iou(render(face, a), render(face, b)) > 0.70:
                    result.add((min(a, b), max(a, b)))
    return result


def tied_pairs(face, gids, edits, phases):
    """Include every binary tie involving an edit, even outside the similarity filter.

    Identical grayscale renderings necessarily have identical binary masks.
    Only the edited glyphs need to be indexed, even at the two largest sizes.
    """
    found = set()
    changed = sorted(edits)
    rest = sorted(set(gids).difference(edits))
    for size in SIZES:
        for phase in phases if size <= 64 else [(0, 0)]:
            seen = defaultdict(list)
            cuts = (96, 128, 160) if size <= 64 else (128,)
            for k in changed + rest:
                mask = shifted(face, k, size, phase)
                for cut in cuts:
                    key = (cut, np.packbits(mask >= cut).tobytes())
                    for i in seen.get(key, ()):
                        found.add((min(i, k), max(i, k)))
                    if k in edits:
                        seen[key].append(k)
    return found


def variants(all_pairs, before, after, edits, phases):
    """Count identical rasters. Count a regression even if other pairs improved."""
    scores = defaultdict(Counter)
    new = []
    for i, j in all_pairs:
        affected = i in edits or j in edits
        for size in SIZES:
            stress = affected and size <= 64
            for phase in phases if stress else [(0, 0)]:
                orig = [shifted(before, k, size, phase) for k in (i, j)]
                result = [
                    shifted(after, k, size, phase)
                    if phase == (0, 0) or k in edits
                    else orig[n]
                    for n, k in enumerate((i, j))
                ]
                cuts = (0, 96, 128, 160) if stress else (0, 128)
                for cut in cuts:
                    a, b = (
                        np.array_equal(u >= cut, v >= cut)
                        if cut
                        else np.array_equal(u, v)
                        for u, v in (orig, result)
                    )
                    keys = []
                    if stress:
                        keys.append(("edited", size, cut))
                    if phase == (0, 0) and cut in (0, 128):
                        keys.append(("all", size, cut))
                    for key in keys:
                        scores[key].update(
                            tested=1, before=int(a), after=int(b), new=int(b and not a)
                        )
                    if b and not a:
                        new.append((i, j, size, *phase, cut))
    return scores, new


def screen_flags(ref, mask, baseline, size, phase, *, cut=128):
    """Split missing counters into low white coverage and unbounded or split white.

    Use the same overlap threshold as Enclosures.projected. Missing a closed
    component alone does not establish that a counter has filled with ink.
    """
    if not ref.count:
        return 0, 0, 0
    x, y = ref.positions(baseline, size, *phase)
    valid = (x >= 0) & (y >= 0) & (x < mask.shape[1]) & (y < mask.shape[0])
    if not np.all(valid):
        raise ValueError("Reference counter exceeds the padded raster")
    if cut != 128:
        mask = (mask >= cut).astype(np.uint8) * 255
    labels, _ = components(mask, True)
    matches = ref.projected(labels, x, y)
    white = np.bincount(ref.ids[mask[y, x] < 128], minlength=ref.count)
    filled = int(np.count_nonzero(white < MIN_OVERLAP * ref.areas))
    missing, merged = changes(matches)
    return filled, missing - filled, merged


def screen_trials(ref, face, gid, size, phases):
    for phase in phases:
        if not ref.count:
            yield (0, 0, 0)
            continue
        mask = shifted(face, gid, size, phase)
        baseline = round(face.size.ascender / 64) + size // 4
        yield screen_flags(ref, mask, baseline, size, phase)


def retained(mask, ref, ink, face, gid, phases, *, details=None):
    assigned = assign(ink, mask)
    out = [int(np.count_nonzero(assigned == 0)), pairs(assigned)]
    for size in TEXT:
        trials = list(screen_trials(ref, face, gid, size, phases))
        if details is not None:
            details[size] = trials
        out.append(sum(sum(row) for row in trials))
    return out


def aligned(raw, mask):
    """Up to 1/16 em translation. Colour and scaling are never fitted."""
    radius = (raw.shape[0] * 2 // 3) // 16
    field = cv2.copyMakeBorder(
        mask, radius, radius, radius, radius, cv2.BORDER_CONSTANT, value=0
    )
    scores = cv2.matchTemplate(field, raw, cv2.TM_CCORR_NORMED)
    x, y = cv2.minMaxLoc(scores)[3]
    return field[y : y + raw.shape[0], x : x + raw.shape[1]]


def confirmed_joins(raw, mask):
    """Count source pairs assigned to one ink region both before and after alignment.

    A shared label must refer to the same pair of source components in both
    trials. Ink with no match is counted separately in the retention test.
    """
    ink = components(raw, False)
    a = assign(ink, mask)
    b = assign(ink, aligned(raw, mask))
    keep = (a > 0) & (b > 0)
    return pairs(a[keep].astype(np.int64) * (int(b.max(initial=0)) + 1) + b[keep])


def stroke_runs(mask, axis, position, start, stop):
    """Count separate ink runs across one segment on a 200-unit em grid."""
    if axis not in ("x", "y") or not (0 <= position < 200 and 0 <= start < stop <= 200):
        raise ValueError("Invalid stroke probe")
    if axis == "y":
        mask = mask.T
    size = len(mask)
    line = mask[
        position * size // 200, round(start * size / 200) : round(stop * size / 200)
    ]
    if not len(line):
        raise ValueError("Empty stroke segment")
    ink = line.astype(bool)
    return int(ink[0]) + int(np.count_nonzero(ink[1:] & ~ink[:-1]))


def stroke_distance(raw, mask):
    """One-sided ink distance at 256 ppem, after translation.

    An abbreviated stroke can leave the number of components unchanged.
    Return the worst distance (pixels) and the percentage of source ink
    farther than ten pixels from the redraw. This is a review signal.
    """
    if raw.shape != (256, 256) or raw.shape != mask.shape:
        raise ValueError("Expected a pair of 256 px masks")
    binary = aligned(raw, mask) >= 128
    if not binary.any() or not (raw >= 128).any():
        raise ValueError("Empty mask in stroke comparison")
    distances = cv2.distanceTransform((~binary).astype(np.uint8), cv2.DIST_L2, 5)
    sample = distances[raw >= 128]
    return round(float(sample.max()), 3), round(float((sample > 10).mean()) * 100, 3)


def losses(raw, mask):
    black, white = (
        compare_components(components(raw, holes), components(mask, holes), holes)
        for holes in (False, True)
    )
    return black.lost, white.lost, white.merged


def source_check(source, rid, face, gid):
    results = []
    for size in (256, 384, 512):
        raw = render(source, rid, size, pad=size // 4)
        mask = render(face, gid, size, pad=size // 4)
        for position, image in (("original", mask), ("aligned", aligned(raw, mask))):
            lost, white, merged = losses(raw, image)
            results.append(
                (size, position, lost, white, merged, round(soft_iou(raw, image), 6))
            )
    return results


def style(face, gid):
    mask = render(face, gid)
    width, tight = measure(mask)[-2:]
    return (
        float(width),
        round(float(mask.mean()) / 2.55, 4),
        round(float(tight) * 100, 4),
    )


def verify_geometry(glyph):
    """Check actual quadratic curves before testing the nesting of disjoint rings."""
    import pathops

    from .gothic_geometry import Outline
    from .gothic_spikes import indices

    outline = Outline(glyph)
    if outline.hits() or indices(outline.xy, outline.ends):
        raise ValueError("Intersection, degenerate contour or spike")
    path = pathops.Path()
    glyph.draw(path.getPen(), None)
    rings = list(path.contours)
    if len(rings) != glyph.numberOfContours:
        raise ValueError("Missing TrueType contour")
    for ring in rings:
        sample = ring.points[0]
        depth = sum(other.contains(sample) for other in rings if other is not ring)
        if not ring.area or ring.clockwise != (depth % 2 == 0):
            raise ValueError("Wrong TrueType winding")


def gj_status(source, face, gid):
    """Count source regions missed with and without translation. Keep each size separate."""
    trials = source_check(source, gid, face, gid)
    black = [bool(row[2]) for row in trials]
    white = [bool(row[3] or row[4]) for row in trials]
    return (
        sum(black),
        sum(white),
        sum(a and b for a, b in zip(black, white, strict=True)),
    )
