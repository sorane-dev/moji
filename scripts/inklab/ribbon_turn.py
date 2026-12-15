"""Transfer evidence for a released terminal between homologous marks.

A negative detector response is insufficient. Ask whether the companion
stem actually has a free tip on the printed reference. Only an existing
return on a *separate* contour can be shortened. No letter IDs appear
in the eligibility tests.
"""

from dataclasses import dataclass
import numpy as np
from scipy.special import softmax
from scipy.optimize import linear_sum_assignment

from ribbon_shape import Shape, TIME


@dataclass
class Match:
    peer: str
    score: float
    partners: dict
    weights: dict


def partners(f, c, plate):
    m = f.m
    q = np.flatnonzero(m.group(c))
    r = np.flatnonzero(m.group(plate.replace(c, "")))
    if not len(q) or not len(r):
        return None
    a = softmax(f.attention(r, q)[0], -1).mean(1)
    best = None
    for d in dict.fromkeys(m.letter[r]):
        sel = np.flatnonzero(m.letter[r] == d)
        i, j = linear_sum_assignment(-a[:, sel])
        power = a[i, sel[j]]
        score = float(power.sum() / len(q))
        if best is None or score > best.score:
            best = Match(
                str(d),
                score,
                dict(zip(q[i], r[sel[j]], strict=True)),
                dict(zip(q[i], power, strict=True)),
            )
    return best


def evidence(ink, profile):
    """Find the end in pen coordinates. Return angle and local gauge."""
    bar = Shape.restore(profile)
    if bar.axis != 1:
        return None
    xu = bar.mid
    h = np.median(bar.thick[-8:-1])
    if bar.span < 2.75 * h or h < 2.75:
        return None
    pos = bar.pos[-9:-1]
    ys = pos - pos.mean()
    tilt = float(ys @ xu[-9:-1] / (ys @ ys))
    y = bar.start + bar.span
    x = float(xu[-9:-1].mean() + tilt * (y - pos.mean()))
    norm = np.hypot(tilt, 1.0)
    if not -0.12 < tilt < 1.09:
        return None
    h /= norm
    # Read an antialiased profile outward from the pen. Require a clean
    # white margin after the tip, and ink behind it rather than a stray dot.
    d = np.linspace(-h * 0.79, h * 0.88, 36)
    o = np.linspace(-0.38, 0.38, 9) * h
    u, v = np.meshgrid(d, o)
    a = x + (u * tilt + v) / norm
    b = y + (u - v * tilt) / norm
    p = (
        ink[np.floor(b).astype(int).clip(0, 127), np.floor(a).astype(int).clip(0, 127)].astype(
            float
        )
        / 255.0
    )
    if p[:, :4].mean() < 0.85 or p[:, -4:].mean() > 0.12:
        return None
    if (np.diff(p, axis=1) > 0.46).sum() > 4:
        return None
    end = d[0] + (p.sum(1) - 0.5) * (d[1] - d[0])
    slope = float((end @ o) / (o @ o))
    at = end.mean()
    # Look to the returning side. White here is positive evidence that
    # a folded-back terminal is absent, distinct from a lost detection.
    yy, xx = np.ogrid[:128, :128]
    back = ((xx + 0.5 - x) * tilt + (yy + 0.5 - y)) / norm - at
    across = ((xx + 0.5 - x) - tilt * (yy + 0.5 - y)) / norm
    region = (across < -0.75 * h) & (across > -1.7 * h) & (back > -0.77 * h) & (back < 0.28 * h)
    if region.sum() < 5 or np.mean(ink[region]) > 42:
        return None
    if abs(slope) > 0.65 or abs(at) > 0.76 * h:
        return None
    tangent = (slope - tilt) / (1.0 + slope * tilt)
    if abs(tangent) > 1.0:
        return None
    return np.array([x + at * tilt / norm, y + at / norm, tangent, h, tilt])


def proposal(f, plate, source, observations, requests, match=None):
    """Use a single reference glyph, its observed marks, and a draft."""
    if not requests:
        return None
    m = f.m
    peer = match or partners(f, m.letter[requests[0].mark], plate)
    if peer is None or peer.score < 0.46 or len(peer.partners) < 3:
        return None
    for turn in requests:
        t = turn.mark
        if turn.axis != 0 or peer.weights.get(t, 0.0) < 0.52:
            continue
        candidate = peer.partners[t]
        if m.axis[candidate] or candidate in observations:
            continue
        u = turn.original
        if u[5] > f.mean[t, 5] * 0.94 or abs(u[0]) > 0.28:
            continue
        for stem in requests:
            s = stem.mark
            item = peer.partners.get(s)
            if item not in observations or not stem.axis or not m.axis[item]:
                continue
            v = stem.original
            if v[5] < u[5] * 1.12 or abs(v[4] + 0.5 * v[5] - u[3]) > 1.3 * np.exp(v[6]):
                continue
            if not 0.11 < v[0] < 1.0:
                continue
            tip = evidence(source[peer.peer], observations[item])
            if tip is None:
                continue
            x, y, angle, h, tilt = tip
            x += f.mean[t, 4] - f.mean[candidate, 4]
            y += f.mean[t, 3] - f.mean[candidate, 3]
            if abs(y - u[3]) > 1.9 * h or abs(x - u[4]) > u[5] * 0.55:
                continue
            if abs(u[4] + 0.5 * u[5] - x) > 1.55 * h:
                continue
            info = np.array([x, y, angle, h, tilt, u[3], u[4], u[5], np.exp(u[6])])
            if turn.square < 0.52 or not any(
                t.flat and t.axis == 0 and t.original[3] < u[3] for t in requests
            ):
                return info
            delta = design_shift(m, s, item)
            if delta is None:
                return info
            parent = Shape.restore(observations[item])
            xx = parent.mid + delta[0]
            ww = parent.thick + delta[1].clip(-0.11 * parent.thick, 0.11 * parent.thick)
            core = slice(2, -2)
            mid, width = POLY @ xx[core], POLY @ ww[core]
            begin = parent.start + delta[2, 0]
            return np.r_[info, begin, mid, width]
    return None


POLY = np.linalg.pinv(np.column_stack([np.ones(len(TIME)), TIME, TIME**2])[2:-2])


def design_shift(m, stem, correspondence):
    """Normalised arclength correspondence learnt only across the training cuts."""
    hit = m.train[m.seen[m.train, stem] & m.seen[m.train, correspondence]]
    if len(hit) < 16:
        return None
    shift = np.median(m.raw[hit, stem] - m.raw[hit, correspondence], axis=0)
    body = shift[18:84].reshape(2, -1)
    return np.vstack([body, np.full_like(body[0], shift[1])])
