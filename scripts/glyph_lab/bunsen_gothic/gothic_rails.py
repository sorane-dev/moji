"""Use a level side of a stem to fit the opposite edge without moving its centre far."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np

if __package__:
    from . import gothic_boxes as boxes
    from . import gothic_fair as fair
    from . import gothic_projection as projection
    from . import gothic_turns as turns
    from .gothic_challenger import contacts_match, improvement
    from .gothic_crisp import Letter, safe_outline, screen, similar
    from .gothic_geometry import Outline
    from .gothic_optical import candidate_faces, fonts
    from .gothic_priors import style
    from .gothic_quality import render
    from .gothic_repair import expanded
    from .gothic_screen import WEIGHTS
    from .gothic_splice import retain, rings
else:
    import gothic_boxes as boxes
    import gothic_fair as fair
    import gothic_projection as projection
    import gothic_turns as turns
    from gothic_challenger import contacts_match, improvement
    from gothic_crisp import Letter, safe_outline, screen, similar
    from gothic_geometry import Outline
    from gothic_optical import candidate_faces, fonts
    from gothic_priors import style
    from gothic_quality import render
    from gothic_repair import expanded
    from gothic_screen import WEIGHTS
    from gothic_splice import retain, rings


@dataclass(frozen=True)
class Profile:
    """Bounds in a 256px em. A steeper tangent requirement protects diagonals."""

    span: int
    radius: float
    extend: float
    deviation: float
    step: float
    tangent: float = 0.0
    tolerance: bool = False


PROFILES = (
    Profile(7, 3.0, 2.0, 1.4, 2.75, 2),
    Profile(5, 3.7, 2.8, 1.8, 2.75, 0.55),
    Profile(10, 4.0, 4.8, 2.3, 3.5, 0.55),
    Profile(6, 4.7, 5.5, 2.25, 4.0, 0.55),
    Profile(9, 4.2, 3.8, 1.85, 3.0, 0.55, True),
    Profile(6, 4.9, 5.5, 2.25, 4.0, 2),
)


def scan(mask):
    """Pair the two edges of each horizontal run, including fractional coverage."""
    if mask.shape != (256, 256) or mask.dtype != np.uint8:
        raise ValueError("Expected a grayscale 256px em")
    binary = (mask >= 128).astype(np.uint8)
    y, x = np.nonzero(np.diff(np.pad(binary, ((0, 0), (1, 1))), axis=1))
    row, left, right = y[::2], x[::2], x[1::2]
    width = right - left
    keep = (left > 0) & (right < 256) & (width >= 5) & (width <= 26)
    row, left, right = (v[keep] for v in (row, left, right))
    a = left + 1 - (mask[row, left].astype(float) + mask[row, left - 1]) / 255.0
    b = right - 1 + (mask[row, right - 1].astype(float) + mask[row, right]) / 255.0
    return row, left, right, a, b


def clusters(row, at, tolerance):
    """Label consecutive scanlines anchored to a particular edge.

    When rounding changes a nominally straight edge by one pixel, prefer the
    same column and only then link to an immediately adjacent column.
    """
    if not tolerance:
        return at
    index = np.full((257, 258), -1)
    index[row, at + 1] = np.arange(len(row))
    prev = index[row[:, None] - 1, at[:, None] + [1, 0, 2]]
    match = prev[np.arange(len(prev)), np.argmax(prev >= 0, axis=1)]
    parent = np.where(match < 0, np.arange(len(row)), match)
    for _ in range(8):
        parent = parent[parent]
    return parent


def lines(runs, c):
    """Infer supports for the opposite side only when the ink is continuous."""
    y, left, right, a, b = runs
    spans = []
    for edge, target, anchor, sign in ((left, b, a, 1), (right, a, b, -1)):
        group = clusters(y, edge, c.tolerance)
        order = np.lexsort((y, group))
        ends = np.flatnonzero(
            np.r_[
                True,
                (np.diff(group[order]) != 0)
                | (np.diff(y[order]) != 1)
                | (abs(np.diff(target[order])) > c.step),
                True,
            ]
        )
        for j in np.flatnonzero(np.diff(ends) >= c.span):
            ids = order[ends[j] : ends[j + 1]]
            pos = target[ids]
            if np.ptp(pos) < 0.22:
                continue
            scatter = pos.std()
            if scatter > c.deviation or (c.tolerance and anchor[ids].std() > 0.91):
                continue
            mean = (pos.mean() + np.median(pos)) * 0.5
            if max(pos.max() - mean, mean - pos.min()) > c.radius + 0.75:
                continue
            lo, hi = y[ids[0]], y[ids[-1]] + 1
            spans.append([lo, hi, mean, sign, scatter])
            if c.tolerance and np.ptp(anchor[ids]) > 0.28:
                spans.append([lo, hi, anchor[ids].mean(), -sign, 0.3])
    return np.asarray(spans, float).reshape(-1, 5)


def align(points, prev, nxt, v, group, spans, c):
    """Apply an edge only to oriented knots, then tie whole collinear chains."""
    if not len(spans):
        return np.zeros(len(points))
    low, high, dest, sign, dev = spans.T
    a, b = points[:, 1 - v], points[:, v]
    cover = np.maximum(0, np.maximum(low - a[:, None], a[:, None] - high))
    offset = dest - b[:, None]
    # In bitmap coordinates the right edge of a clockwise TrueType stroke
    # points downwards, its bottom edge to the left. This also covers counters.
    direction = sign * (1 - 2 * v)
    backwards = (a - a[prev])[:, None] * direction > c.tangent * abs(b - b[prev])[
        :, None
    ]
    forwards = (a[nxt] - a)[:, None] * direction > c.tangent * abs(b[nxt] - b)[:, None]
    near = (cover <= c.extend) & (abs(offset) <= c.radius) & (backwards | forwards)
    rank = np.log(high - low + 2) - 0.30 * dev - abs(offset) * 0.23 - cover * 0.42
    priority = np.where(near, rank, -100)
    choice = priority.argmax(1)
    active = priority[np.arange(len(points)), choice] > 0
    delta = dest[choice] - b
    observed = np.bincount(group, active)
    fixed = observed[group] < np.bincount(group)[group] * 0.7
    # Only active points vote. No division by zero for a frozen chain.
    denom = np.maximum(observed[group], 1)
    return np.where(fixed, 0, np.bincount(group, delta * active)[group] / denom)


class Supports:
    def __init__(self, g, mask):
        self.xy = np.asarray(g.coordinates, dtype=float) / 8 * [1, -1] + [0, 226]
        self.nxt = projection.links(g.endPtsOfContours)
        self.prev = self.nxt.argsort()
        self.groups = [
            projection.groups(self.nxt, col == col[self.nxt]) for col in self.xy.T
        ]
        self.runs = [scan(mask), scan(mask.T)]

    def move(self, c):
        delta = np.column_stack(
            [
                align(self.xy, self.prev, self.nxt, v, self.groups[v], lines(ray, c), c)
                for v, ray in enumerate(self.runs)
            ]
        )
        return np.rint(delta * [8, -8]).astype(int)


def compact(entry):
    """Coincident knots can pull apart as soon as wght leaves Regular.

    Prefer an existing on-curve endpoint. Re-evaluate the result as a new
    outline, since deleting controls can change an implied midpoint.
    """
    g = entry.glyph
    p = np.asarray(g.coordinates)
    flags = np.asarray(g.flags)
    nxt = projection.links(g.endPtsOfContours)
    same = np.all(p == p[nxt], axis=1)
    if not same.any():
        return entry
    if any(same[sl].all() for sl in rings(g)):
        return None
    ids = projection.groups(nxt, same)
    remove = np.zeros(len(ids), bool)
    for last in np.unique(ids[same]):
        group = np.flatnonzero(ids == last)
        anchors = group[(flags[group] & 1) != 0]
        if not len(anchors):
            return None
        remove[group] = True
        remove[anchors[0]] = False
    kept = [np.flatnonzero(~remove[sl]) + sl.start for sl in rings(g)]
    if any(len(k) < 3 for k in kept):
        return None
    candidate = retain(entry, kept)
    if not safe_outline(g, candidate.glyph):
        return None
    return candidate


def stable(entry):
    shape = Outline(entry.glyph)
    for v in entry.moves:
        direction = int(v.axes["wght"][1] > 0)
        if shape.protect(expanded(entry.glyph, v), direction, 8) < 0:
            return False
    return True


def rank(before, after, expected):
    """Demand more even widths, but cap drift from the estimated axial proportion."""
    gain = improvement(before, after, expected)
    if gain is None or gain < 0.05:
        return None
    d = after - before
    lost = abs(after[0] - expected[0]) - abs(before[0] - expected[0])
    if lost > 0.012 or d[3] > -0.003:
        return None
    shape = d[0] / 0.055 + d[1] * 0.45 + d[2] * 0.22 - d[3] / 0.033 - abs(d[4]) * 0.45
    value = gain + 0.28 * shape - 38 * max(lost, 0.0)
    return float(value) if value > 0.10 else None


def proposals(x):
    grid = Supports(x.e.glyph, x.base[400][64:-64, 64:-64])
    seen = set()
    for k, c in enumerate(PROFILES):
        delta = grid.move(c)
        key = delta.tobytes()
        if key in seen:
            continue
        seen.add(key)
        entry = projection.translate(x.e, x.shifts, delta)
        if entry:
            entry = compact(entry)
        if entry:
            yield k, entry


def process(proto, font, rows, mode):
    propose, score_trial = {
        "sides": (proposals, rank),
        "boxes": (lambda x: x.plan.proposals(x), None),
        "turns": (lambda x: turns.Turns(x).proposals(x), turns.rank),
        "curves": (lambda x: x.plan.proposals(x), None),
    }[mode]
    mj, src, fs = fonts(proto, font)
    letters = []
    options = []
    for gid, mask, expected in rows:
        x = Letter(mj, src, fs, gid, mask)
        base = x.base[400][64:-64, 64:-64]
        x.expected = expected
        x.before = style(base)
        if mode == "boxes":
            x.plan = boxes.Boxes(x)
        elif mode == "curves":
            x.plan = fair.Fair(x)
        letters.append(x)
        options.extend(((x, k), entry) for k, entry in propose(x))
    for retry in range(3):
        if not options:
            break
        for x in letters:
            x.proposals = []
        faces = candidate_faces(src, options)
        for j, ((x, k), e) in enumerate(options, 1):
            actual = render(faces[400], j, pad=64)
            after = style(actual[64:-64, 64:-64])
            if mode == "boxes":
                value = x.plan.rank(x, after, actual)
            elif mode == "curves":
                value = x.plan.rank(x, after, k)
            else:
                value = score_trial(x.before, after, x.expected)
            if value is None:
                x.reasons["style"] += 1
                continue
            x.proposals.append((value, j, k, e, after, actual))
        options = []
        for x in letters:
            for score, j, k, e, after, actual in sorted(x.proposals, reverse=True):
                if x.chosen and x.chosen[1]["score"] >= score:
                    break
                if not stable(e):
                    x.reasons["motion"] += 1
                    continue
                trial = {
                    w: actual if w == 400 else render(faces[w], j, pad=64)
                    for w in WEIGHTS
                }
                info = similar(x.base, trial, x.original, x.target)
                if info is None or not contacts_match(x.original, x.base, trial):
                    x.reasons["fit"] += 1
                    continue
                if mode in ("boxes", "curves") and not x.plan.retained(x, trial):
                    x.reasons["counters"] += 1
                    continue
                total, bad = screen(x.ref, fs, x.gid, faces, j, x.cache)
                if bad.any() or (total > 0).any():
                    x.reasons["screen"] += 1
                    if mode == "boxes" and retry < 2:
                        proposal = x.plan.retry(x, k, bad)
                        if proposal:
                            new_k, entry = proposal
                            options.append(((x, new_k), entry))
                    continue
                info.update(
                    score=score,
                    profile=k,
                    before=x.before.tolist(),
                    after=after.tolist(),
                    expected=x.expected.tolist(),
                    screen_delta=total.tolist(),
                )
                if mode == "curves":
                    info["tangents"] = x.plan.stats[k]
                x.chosen = e, info
                break
    return [(x.gid, x.chosen, Counter(x.reasons)) for x in letters]
