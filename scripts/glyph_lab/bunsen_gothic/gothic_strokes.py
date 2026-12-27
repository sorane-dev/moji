"""Reconstruct straight stems and flat terminals in generated quadratic outlines."""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass

import cv2
import numpy as np
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates


@dataclass(frozen=True)
class Profile:
    """All distances use a 256px em. Slopes and the terminal cosine are dimensionless."""

    slope: float = 0.13
    span: float = 6.5
    drift: float = 1.7
    longer: float = 4.4
    along: float = 10.0
    bend: float = 4.1
    cap: float = 24.0
    inset: float = 0.9
    extension: float = 10.0
    join: float = 2.3
    diagonal: float = 0.84
    slide: float = 11.0
    radius: float = 8.5
    align: float = 2.1
    ribbon: float = 0.815


@dataclass
class Line:
    a: int
    b: int
    u: int
    at: float
    length: float
    sign: int
    dev: float


class Ring:
    def __init__(self, points, flags, d, c, fixed):
        self.n = len(points)
        self.ids = np.flatnonzero(np.asarray(flags) & 1)
        self.p = points.copy()
        self.orig = np.tile(points, (2, 1))
        self.fixed = np.tile(fixed, 2) if fixed.any() else None
        self.taken = np.zeros(self.n, bool)
        self.moves = d.copy()
        self.c = c
        self.log = [0] * 5
        self.runs = self.lines()

    def span(self, i, j):
        return slice(i, j + (self.n if j < i else 0) + 1)

    def cut(self, i, j):
        if i < j:
            self.taken[i + 1 : j] = True
        else:
            self.taken[i + 1 :] = True
            self.taken[:j] = True

    def lines(self):
        """Longest near-axis spans first. Include off-curve controls in every error bound."""
        ids = self.ids
        m = len(ids)
        if m < 4:
            return []
        w = min(9, m - 2)
        a = np.repeat(ids, w)
        b = ids[(np.arange(m)[:, None] + np.arange(1, w + 1)) % m].ravel()
        x = self.orig
        d = x[b] - x[a]
        c = self.c
        axis = np.argmax(abs(d), 1)
        lengths = np.abs(d).max(1)
        drift = np.minimum(
            c.drift + c.longer * np.clip((lengths - 23) / 58, 0, 1), c.drift + c.longer
        )
        good = (lengths >= c.span) & (
            np.abs(d).min(1) <= np.minimum(drift * 1.65, c.slope * lengths + 0.12)
        )
        edges = []
        for k in np.flatnonzero(good):
            i, j = int(a[k]), int(b[k])
            if self.fixed is not None and self.fixed[self.span(i, j)].any():
                continue
            u = int(axis[k])
            v = 1 - u
            sign = 1 if d[k, u] > 0 else -1
            seq = x[self.span(i, j)]
            ds = np.diff(seq[:, u]) * sign
            if ds.min() < -1.25:
                continue
            sub = seq[:, v]
            at = 0.5 * (ds @ (sub[1:] + sub[:-1])) / lengths[k]
            dev = np.max(np.abs(sub - at))
            if dev > drift[k]:
                continue
            # Keep a long stroke end when the measured contour bends there.
            score = lengths[k] - 0.55 * dev - 0.04 * lengths[k] * dev
            edges.append((score, Line(i, j, u, at, lengths[k], sign, dev)))
        cover = np.zeros(self.n, bool)
        out = []
        for _, line in sorted(edges, key=lambda t: -t[0]):
            i, j = line.a, line.b
            where = [slice(i, j)] if i < j else [slice(i, None), slice(None, j)]
            if any(cover[s].any() for s in where):
                continue
            for s in where:
                cover[s] = True
            out.append(line)
        return sorted(out, key=lambda line: line.a)

    def flatten(self):
        """Replace runs, intersect their supports, and recover horizontal or vertical caps."""
        runs = self.runs
        c = self.c
        if not runs:
            return
        p = self.p
        moves = self.moves
        for run in runs:
            a, b, u = run.a, run.b, run.u
            v = 1 - u
            # Support both masters on the same line.
            ids = np.arange(a, a + (b - a) % self.n + 1) % self.n
            shift = moves[:, ids, v].mean(1)
            p[[a, b], v] = run.at
            moves[:, [a, b], v] = shift[:, None]
            self.cut(a, b)
            self.log[0] += 1
        if len(runs) < 2:
            return
        for e, f in zip(runs, runs[1:] + runs[:1]):
            a, b, u, v = e.b, f.a, e.u, f.u
            sg, tg = e.sign, f.sign
            if a == b or (self.fixed is not None and self.fixed[self.span(a, b)].any()):
                continue
            arc = self.orig[self.span(a, b)]
            if len(arc) > 24:
                continue
            width = abs(e.at - f.at)
            if u != v:
                cross = p[a].copy()
                cross[u] = p[b, u]
                d = (cross[u] - p[a, u]) * sg
                h = (p[b, v] - cross[v]) * tg
                if (
                    min(d, h) < -1.5
                    or max(d, h) > c.along
                    or d + h <= -0.25
                    or np.max(np.min(np.abs(arc - cross), axis=1)) > c.bend
                    or np.ptp(arc, axis=0).max() > c.along + 1.5
                ):
                    continue
                p[b] = cross
                moves[:, b, v] = moves[:, a, v]
                self.cut(a, b)
                self.taken[a] = True
                self.log[1] += 1
            elif sg != tg:
                if width < 5 or width > c.cap:
                    continue
                tip = arc[:, u] * sg
                top = tip.max()
                if (
                    top - min(tip[0], tip[-1]) > c.extension
                    or np.ptp(arc[:, 1 - u]) > width + 3.5
                ):
                    continue
                if np.min(np.diff(arc[:, 1 - u]) * np.sign(f.at - e.at)) < -1.5:
                    continue
                point = max(tip[0], tip[-1], top - c.inset) * sg
                p[a, u] = p[b, u] = point
                ref = (np.flatnonzero(tip >= top - 1.25) + a) % self.n
                moves[:, [a, b], u] = moves[:, ref, u].mean(1, keepdims=True)
                self.cut(a, b)
                self.log[2] += 1
            elif width <= c.join and np.ptp(arc[:, 1 - u]) <= c.join * 1.5:
                if (
                    np.min(np.diff(arc[:, u]) * sg) < -1.0
                    or (p[b, u] - p[a, u]) * sg < 0
                ):
                    continue
                # Fold the two line segments into a single edge.
                left = e.a
                right = f.b
                if self.taken[left] or self.taken[right] or left == right:
                    continue
                v = 1 - u
                frac = e.length / (e.length + f.length)
                p[[left, right], v] = p[a, v] * frac + p[b, v] * (1 - frac)
                moves[:, [left, right], v] = (
                    moves[:, a, v] * frac + moves[:, b, v] * (1 - frac)
                )[:, None]
                self.cut(left, right)
                self.log[3] += 1

    def caps(self):
        """Flatten a terminal only where two opposed tangents flank a short turn."""
        # Disjoint pairs of locally parallel edges bound potential flat diagonal terminals.
        ids = self.ids[~self.taken[self.ids]]
        m = len(ids)
        p = self.p
        if m < 5:
            return
        c = self.c
        k = p[ids]
        before = k - np.roll(k, 1, axis=0)
        length = np.linalg.norm(before, axis=1)
        direct = before / np.maximum(length, 1e-4)[:, None]
        width_max = min(m - 3, 7)
        a = np.repeat(np.arange(m), width_max)
        b = ((np.arange(m)[:, None] + np.arange(1, width_max + 1)) % m).ravel()
        ab = (b + 1) % m
        span = k[b] - k[a]
        along = direct[a] - direct[ab]
        along /= np.maximum(np.linalg.norm(along, axis=1), 1e-4)[:, None]
        right = np.column_stack((along[:, 1], -along[:, 0]))
        width = (right * span).sum(1)
        sim = -(direct[a] * direct[ab]).sum(1)
        depth = np.abs((span * along).sum(1))
        usable = (
            (sim >= c.diagonal)
            & (width >= 7)
            & (width <= c.cap)
            & (depth <= c.slide)
            & (length[a] >= c.radius)
            & (length[ab] >= c.radius)
        )
        choices = []
        for j in np.flatnonzero(usable):
            i, last = a[j], b[j]
            start, end = int(ids[i]), int(ids[last])
            if self.fixed is not None and self.fixed[self.span(start, end)].any():
                continue
            arc = self.orig[self.span(start, end)]
            if len(arc) < 3 or len(arc) > 24:
                continue
            u = along[j].copy()
            if abs(u).min() < 0.14:
                u[np.argmin(abs(u))] = 0.0
                u = np.sign(u)
            v = np.array([u[1], -u[0]])
            if (
                abs(direct[i]).min() == 0 or abs(direct[(last + 1) % m]).min() == 0
            ) and abs(u).min() > 0.01:
                continue
            proj = arc @ u
            tip = proj.max()
            limits = k[[i, last]] @ u
            dist = tip - limits
            across = arc @ v
            if (
                dist.max() > c.slide
                or dist.min() < -1.5
                or np.ptp(across) > width[j] + 3.5
            ):
                continue
            if np.diff(across).min() < -1.4 or np.abs(np.diff(proj)).max() > width[j]:
                continue
            if proj.min() < min(limits) - 1.5:
                continue
            at = max(tip - c.inset, max(limits) - 0.35)
            # Measure the change to the filled corners and avoid natural round strokes.
            curve = max(
                np.minimum(
                    abs(at - proj),
                    np.minimum(abs(across - across[0]), abs(across - across[-1])),
                )
            )
            if curve > c.bend + 0.55:
                continue
            score = (
                sim[j] * 10
                - 0.24 * curve
                - 0.15 * abs(dist[0] - dist[1])
                - 0.1 * depth[j]
                + min(28, length[i], length[(last + 1) % m]) * 0.06
            )
            choices.append((score, start, end, u, at, tip, proj))
        locked = set()
        for _, a, b, u, at, tip, proj in sorted(choices, key=lambda z: -z[0]):
            path = (np.arange(len(proj)) + a) % self.n
            if locked.intersection(path) or self.taken[a] or self.taken[b]:
                continue
            delta = at - p[[a, b]] @ u
            p[[a, b]] += delta[:, None] * u
            mv = self.moves
            refs = path[proj >= tip - 1.25]
            focus = mv[:, refs].mean(1) @ u
            mv[:, [a, b]] += (focus[:, None] - mv[:, [a, b]] @ u)[:, :, None] * u
            self.cut(a, b)
            self.log[4] += 1
            locked.update(path)

    def finish(self):
        self.flatten()
        if self.c.diagonal <= 1:
            self.caps()
        return np.flatnonzero(~self.taken)


def supported(obj, line, lines):
    """Allow a visibly bowed long edge to straighten only next to a second side."""
    if line.dev <= 3.25:
        return True
    u = line.u
    low, high = sorted(obj.p[[line.a, line.b], u])
    for other, side in lines:
        if side.u != u or side.sign == line.sign:
            continue
        width = (side.at - line.at) * line.sign * (2 * u - 1)
        if not 5.5 <= width <= 27:
            continue
        lower, h = sorted(other.p[[side.a, side.b], u])
        if min(h, high) - max(lower, low) >= min(19, line.length * 0.42):
            return True
    return False


def align(lines, c):
    """Relate segments of a stem split by another stroke or a short gap."""
    if not c.align:
        return
    for axis in (0, 1):
        keys = sorted(
            [r for r in lines if r[1].u == axis and r[1].length >= 9],
            key=lambda t: -t[1].length,
        )
        fixed = set()
        for j, (obj, r) in enumerate(keys):
            if j in fixed or r.length < 13:
                continue
            members = [(obj, r)]
            low, high = sorted(obj.p[[r.a, r.b], axis])
            for k in range(j + 1, len(keys)):
                if k in fixed:
                    continue
                other, t = keys[k]
                if t.sign != r.sign or abs(t.at - r.at) > c.align:
                    continue
                lower, h = sorted(other.p[[t.a, t.b], axis])
                if not -2 <= max(lower, low) - min(h, high) <= 38:
                    continue
                members.append((other, t))
                fixed.add(k)
            if len(members) == 1:
                continue
            weights = sum(r.length for obj, r in members)
            mean = sum(r.length * r.at for obj, r in members) / weights
            for _, r in members:
                r.at = mean


T = np.linspace(-0.36, 0.36, 9)
POLY = np.stack([np.ones_like(T), T, T**2]).T
FIT = np.linalg.pinv(POLY)
LOC = np.array([-0.5, 0, 0.5])


def narrow(points, motion, level):
    """Fit one gently curved centreline to an isolated, unbranched stroke.
    Compare local masks at twice the working resolution before accepting the
    two quadratic sides. Native geometry and actual renders are checked later.
    """
    n = len(points)
    if n < 5 or n > 66:
        return
    src = points.astype(np.float32)
    area = -cv2.contourArea(src, oriented=True)
    if not 135 < area < 3000:
        return
    m = cv2.moments(src)
    sx, sy, off = m["mu20"], m["mu02"], m["mu11"]
    disc = np.hypot(sx - sy, 2 * off)
    if disc < 0.54 * (sx + sy):
        return
    theta = 0.5 * np.arctan2(2 * off, sx - sy)
    u = np.array([np.cos(theta), np.sin(theta)])
    if np.min(abs(u)) < 0.064:
        u[np.argmin(abs(u))] = 0
        u = np.sign(u)
    v = np.array([u[1], -u[0]])
    x = points @ u
    y = points @ v
    length = np.ptp(x)
    if length < 19 or length > 165:
        return
    middle = (x.min() + x.max()) * 0.5
    x0 = middle + T * length
    adj = np.arange(n) - 1
    a = x[adj, None] < x0
    intersect = a != (x[:, None] < x0)
    if np.any(intersect.sum(0) != 2):
        return
    dx = x[adj] - x
    slope = (y[adj] - y) / np.where(abs(dx) > 1e-8, dx, 1.0)
    side = y[:, None] + slope[:, None] * (x0 - x[:, None])
    lo = np.where(intersect, side, np.inf).min(0)
    hi = np.where(intersect, side, -np.inf).max(0)
    widths = hi - lo
    wd = widths.mean()
    if (
        not 7 < wd < 26
        or widths.min() < 0.65 * wd
        or widths.max() > 1.4 * wd
        or length < 1.85 * wd
    ):
        return
    line = (lo + hi) * 0.5
    beta = FIT @ line
    if np.max(np.abs(line - POLY @ beta)) > 2.6:
        return
    # Preserve a single continuous bend, discard the local waviness.
    if abs(beta[2]) < 3.3:
        beta[2] = 0.0
    beta[2] *= 0.90
    if abs(u).min() == 0 and abs(beta[1]) / length < 0.1:
        beta[1] = 0.0
    if max(abs(beta[1] - beta[2]), abs(beta[1] + beta[2])) / length > 0.81:
        return
    usable = length - 1.7
    half = 0.5 * np.clip(
        area / (usable * (1 + (beta[2] / usable) ** 2 / 6.0)), wd * 0.85, wd
    )
    if max(abs(beta[1]), abs(beta[2])) < 1.0:
        beta[1:] = 0.0
    offset = beta[0] + LOC * beta[1] + (LOC**2) * beta[2]
    centres = (middle + LOC * usable)[:, None] * u + offset[:, None] * v
    dv = (beta[1] + 2 * LOC * beta[2]) / usable
    normals = (v - dv[:, None] * u) / np.sqrt(1 + dv[:, None] ** 2)
    edges = np.stack([centres - half * normals, centres + half * normals])
    coords = edges.copy()
    coords[:, 1] = 2 * edges[:, 1] - 0.5 * (edges[:, 0] + edges[:, 2])
    coords[1] = coords[1, ::-1]
    flags = [1, 0, 1, 1, 0, 1]
    # Keep the approximation local even in a large and complex character.
    t = np.linspace(0, 1, 13)
    path = (np.stack([(1 - t) ** 2, 2 * (1 - t) * t, t**2], axis=1) @ coords).reshape(
        -1, 2
    )
    origin = np.minimum(points.min(0), path.min(0)) - 1
    span = (
        np.ceil((np.maximum(points.max(0), path.max(0)) - origin) * 2).astype(int) + 3
    )
    masks = [
        cv2.fillPoly(
            np.zeros(span[::-1], np.uint8),
            [np.rint((p - origin) * 2).astype(np.int32)],
            1,
        )
        for p in (points, path)
    ]
    if (masks[0] & masks[1]).sum() < level * (masks[0] | masks[1]).sum():
        return
    # Endpoint movement comes from the extremes of the old cap. The widths come
    # from interior sides, where the motion predictor was not averaging the corners.
    along = motion @ u
    tip = np.stack(
        [along[:, x <= x.min() + 3].mean(1), along[:, x >= x.max() - 3].mean(1)], 1
    )
    mid = (x - middle) / length
    y0 = beta[0] + mid * beta[1] + mid**2 * beta[2]
    across = motion @ v
    shift = np.empty((len(motion), 2, 3, 2))
    for j, sign in enumerate((-1.0, 1.0)):
        ids = (y - y0) * sign > half * 0.6
        if not ids.any():
            return
        shear = across[:, ids].mean(1)
        shift[:, j, 0] = tip[:, j, None] * u + shear[:, None] * v
        shift[:, j, 2] = tip[:, 1 - j, None] * u + shear[:, None] * v
        shift[:, j, 1] = (shift[:, j, 0] + shift[:, j, 2]) * 0.5
    take = [0, 1, 2, 3, 4, 5] if abs(beta[2]) > 0.1 else [0, 2, 3, 5]
    return (
        coords.reshape(-1, 2)[take],
        np.array(flags, dtype=np.uint8)[take],
        shift.reshape(len(motion), 6, 2)[:, take],
    )


@dataclass
class Part:
    points: np.ndarray
    flags: np.ndarray
    shifts: np.ndarray


class Plan:
    """Keep the old contours available for selective rollback, including their IUP motion."""

    def __init__(self, g, deltas, c=Profile(), fixed=None):
        self.glyph = g
        xy = np.asarray(g.coordinates, dtype=np.float64) / 8
        flags = np.asarray(g.flags)
        if fixed is None:
            fixed = np.zeros(len(flags), bool)
        if (
            g.numberOfContours <= 0
            or g.isComposite()
            or len(flags) != len(xy)
            or fixed.shape != (len(flags),)
            or deltas.ndim != 3
            or deltas.shape[1:] != xy.shape
            or not np.isfinite(deltas).all()
        ):
            raise ValueError("Expected a simple generated outline and expanded deltas")
        self.original = []
        self.changed = {}
        self.stats = {}
        start = 0
        pending = {}
        lines = []
        for k, stop in enumerate(g.endPtsOfContours):
            sl = slice(start, stop + 1)
            start = stop + 1
            before = Part(xy[sl], flags[sl], deltas[:, sl])
            self.original.append(before)
            if not before.flags[0] & 1 or len(before.points) < 4:
                continue
            trial = (
                narrow(before.points, before.shifts, c.ribbon)
                if c.ribbon and not fixed[sl].any()
                else None
            )
            if trial is not None:
                self.changed[k] = Part(*trial)
                self.stats[k] = [0, 0, 0, 0, 0, 1]
                continue
            obj = Ring(before.points, before.flags, before.shifts, c, fixed[sl])
            pending[k] = obj
            lines.extend((obj, r) for r in obj.runs)
        for obj in pending.values():
            obj.runs = [r for r in obj.runs if supported(obj, r, lines)]
        align([(obj, r) for obj in pending.values() for r in obj.runs], c)
        for k, obj in pending.items():
            keep = obj.finish()
            if len(keep) < 3 or not any(obj.log):
                continue
            pts = obj.p[keep]
            old = self.original[k]
            if len(keep) == len(old.points) and np.array_equal(
                np.rint(pts * 8), old.points * 8
            ):
                continue
            self.changed[k] = Part(pts, old.flags[keep], obj.moves[:, keep])
            self.stats[k] = [*obj.log, 0]

    def assemble(self, use):
        if not set(use) <= self.changed.keys():
            raise ValueError("Unexpected contour selection")
        parts = [
            self.changed[k] if k in use else part
            for k, part in enumerate(self.original)
        ]
        g = copy(self.glyph)
        g.coordinates = GlyphCoordinates(
            np.rint(np.concatenate([p.points for p in parts]) * 8).astype(int).tolist()
        )
        g.endPtsOfContours = (np.cumsum([len(p.points) for p in parts]) - 1).tolist()
        g.flags = bytearray(np.concatenate([p.flags for p in parts]))
        g.recalcBounds(None)
        return g, np.concatenate([p.shifts for p in parts], axis=1)
