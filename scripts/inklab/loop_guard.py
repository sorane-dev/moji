"""Review weak proposals by part identity, spacing and continuity.

Rules are about unobserved roles, independent contours, and repeats.
No Unicode codepoint is inspected. The repeated-part prior is an
editable design preference, not a rule about what a character must be.
"""

from itertools import combinations
import numpy as np
import cv2

from body_balance import assessment, guard
from elastic_axes import contact
from loop_flex import mask_of, residual, loss
from loop_lend import fit_box, bounds, polish, expected
from loop_totals import mismatch


def box(paths):
    x = np.concatenate([v for _, v in paths])
    return np.r_[x.min(0), x.max(0)]


def center(rect):
    return 0.5 * (rect[2:] + rect[:2])


def size(rect):
    return (rect[2:] - rect[:2]).clip(1.0, 128.0)


def source(lib, h):
    if h["kind"] == "whole":
        from ids_tree import parse

        i = lib.reg.known(parse(h["key"]))
        if i >= 0:
            return lib.loops.paths(lib.loops.ids(i))
    if h["group"] >= 0:
        p = lib.book.get(h["group"])
        return p.paths(p.center)
    return None


def place(paths, where, scale):
    mid = center(box(paths))
    return [(cmd, (p - mid) * scale + where) for cmd, p in paths]


def origin(item, key, status, prior):
    return dict(
        kind="reused" if item.group >= 0 else "whole",
        key=key[2],
        group=item.group,
        count=item.count,
        examples=item.source,
        predicted=np.round(prior.astype(float) * 1000.0, 2).tolist(),
        totals=status,
    )


def replace(lib, keys, prior, density, guide, counts, shapes, info):
    field = guide.astype(np.float32) / 255.0
    surface = contact(guide)
    images = [mask_of(v) for v in shapes]
    for j, meta in enumerate(info):
        if meta["kind"] == "nested":
            continue
        fine = meta.get("totals", {}).get("penalty", 0.0)
        if fine < 163.0:
            continue
        key = keys[j]
        estimate = counts.guess(key[2])
        previous = images[j]
        other = residual(images, j)
        pred = prior[j]
        box0 = lib.boxes.get(key[:2], bounds(previous))
        rough = expected(field, other, box0)

        def err(x):
            return loss(field, x, other) + 0.55 * assessment(x, pred, density[j])

        target = guard(pred, box0)
        own = bounds(previous)
        if meta["totals"]["observed"][0] > meta["totals"]["expected"][0]:
            own = np.minimum(np.maximum(own, target - 13.0), target + 13.0)
        preferred = own * 0.22 + target * 0.52 + rough * 0.26
        positions = [own, target, preferred]
        candidates = []
        for item in lib.peers(key, limit=14, include=True, exclude=[meta["group"]]):
            cost, state = mismatch(estimate, item.paths)
            # Use an alternative only if the count evidence changes substantially.
            if cost > 0.36 * fine or cost > 127.0:
                continue
            for goal in positions:
                h = fit_box(item.paths, goal)
                score = err(mask_of(h))
                penalty = 1.75 * cost + 185.0 * (1.0 - item.quality)
                candidates.append((score + penalty, penalty, h, origin(item, key, state, pred)))
        best = err(previous) + min(fine * 2.25, 3000.0)
        for _, penalty, h, proposal in sorted(candidates, key=lambda x: x[0])[:6]:
            for trial in (h, polish(h, other, field, surface, key[0])):
                z = mask_of(trial)
                score = err(z) + penalty
                if score + 25.0 < best:
                    best = score
                    shapes[j], images[j] = trial, z
                    info[j] = proposal | dict(correction="complexity", previous=meta["examples"])


def repeated(lib, keys, prior, table, counts, shapes, info):
    if len(keys) < 2 or len(set(k[2] for k in keys)) != 1:
        return
    if keys[0][0] not in "⿲⿳⿰⿱" or any(m["kind"] == "nested" for m in info):
        return
    # The same modifier in two different expressions need not be the same
    # drawing. Only regularize repeats with missing evidence in this role.
    if any(m["kind"] == "role" and m["count"] >= 3 for m in info):
        return
    refs = [source(lib, m) for m in info]
    if not all(refs):
        return
    n = len(keys)
    axis = int(keys[0][0] in "⿳⿱")
    other = 1 - axis
    adequate = [m.get("totals", {}).get("penalty", 0.0) < 70.0 for m in info]
    if not any(adequate):
        return
    measures = np.array([box(t) for t in shapes])
    cross = np.asarray([size(v)[other] for v in measures])
    if cross.max() < 1.4 * cross.min() and all(adequate):
        return
    if len(keys) == 2 and all(adequate):
        return
    order = [
        (info[j].get("totals", {}).get("penalty", 0.0), -size(box(refs[j]))[other], j)
        for j in range(n)
        if adequate[j]
    ]
    k = min(order)[2]
    model = refs[k]
    shape = size(box(model))
    left, right = (
        np.clip(np.percentile(measures[:, other], 20), 3.5, 63.0),
        np.clip(np.percentile(measures[:, other + 2], 80), 65.0, 124.5),
    )
    # Estimate rhythm from the independent width prediction and the
    # space occupied by the other occurrences, within the same em.
    span = np.clip(max(shape[other] * 0.92, right - left), 8.0, 115.0)
    offset = np.clip(0.5 * (left + right), span * 0.5 + 4.0, 124.0 - span * 0.5)
    pitch = (128.0 - 8.0) / n
    width = np.clip(0.87 * shape[axis], pitch * 0.58, pitch * 0.89)
    for j in range(n):
        loc = np.empty(2, float)
        rate = loc.copy()
        loc[axis] = 4.0 + pitch * (j + 0.5)
        loc[other] = offset
        rate[axis] = width / shape[axis]
        rate[other] = span / shape[other]
        shapes[j] = place(model, loc, rate)
        info[j] = {
            k2: v for k2, v in info[k].items() if k2 not in ("layout_cost", "predicted", "refit")
        }
        if info[j]["kind"] == "role":
            info[j]["kind"] = "reused"
        info[j]["correction"] = "repeat"


def islands(paths):
    a = np.stack([box([v]) for v in paths])
    return np.stack([center(r) for r in a]), np.stack([size(r) for r in a])


def free_marks(lib, keys, shapes, info, guide):
    for j, (key, meta) in enumerate(zip(keys, info, strict=True)):
        if meta["kind"] not in ("reused", "whole") or not 2 <= len(shapes[j]) <= 4:
            continue
        original = source(lib, meta)
        if not original or len(original) != len(shapes[j]):
            continue
        a = meta.get("totals", {}).get("observed", ())
        if not a or a[-1] != 0 or a[0] > len(original) * 14:
            continue
        before, span = islands(original)
        if span.max() > 70.0 or span.min() < 6.0:
            continue
        now, moved = islands(shapes[j])
        ratio = moved / span
        if np.max(np.abs(np.log(ratio[:, 0] / ratio[:, 1]))) < 0.60 and key[0] != "⿻":
            continue
        shape = box(shapes[j])
        own = size(shape)
        target = center(shape)
        avg = np.exp(np.mean(np.log(ratio)))
        scale = min(np.clip(avg, 0.75, 1.03), 34.0 / float(np.max(span)))
        extent = np.median(span, axis=0) * scale
        if key[0] == "⿻":
            # Preserve individual marks. Seek room between the existing
            # strokes using distance to ink on each horizontal band.
            maps = list(map(mask_of, shapes))
            other = residual(maps, j)
            dist = cv2.distanceTransform((other < 0.23).astype(np.uint8), cv2.DIST_L2, 5)
            dist[:4] = 0
            dist[-4:] = 0
            dist[:, :4] = 0
            dist[:, -4:] = 0
            height, width = extent[1], extent[0]
            length = len(original)
            prior_center = 0.128 * np.array(meta["predicted"][4:6])
            area = bounds(other)
            area[0], area[2] = 3.0, 125.0
            loc = []
            for row in range(12, 117, 2):
                line = dist[row]
                solid = other[row] > 0.2
                edges = np.flatnonzero(np.diff(np.r_[0, solid, 0].astype(int)))
                start = np.r_[area[0], edges[1::2]].astype(int)
                end = np.r_[edges[::2], area[2]].astype(int)
                # Free horizontal intervals cannot hide the center stroke.
                possible = []
                for left, right in zip(start, end, strict=True):
                    if right - left < width * 0.53:
                        continue
                    m = np.arange(max(4, left), min(124, right))
                    if not len(m):
                        continue
                    r = np.minimum(line[m], min(height, width) * 0.52)
                    at = m[np.argmax(r - 0.14 * abs(m - 0.5 * (left + right)))]
                    if line[at] < min(4.0, width * 0.35):
                        continue
                    possible.append((at, line[at]))
                if not length <= len(possible) <= 9:
                    continue
                for picks in combinations(possible, length):
                    xx = np.array([m[0] for m in picks])
                    pts = np.stack([xx, np.full_like(xx, row)], axis=1)
                    # Prefer a counter enclosed on two sides when available.
                    # Preserve the rhythm of marks across several open bays.
                    near = min(np.min([m[1] for m in picks]), min(height, width) * 0.66)
                    votes = guide[row, xx].mean() / 255.0
                    closed = (
                        (other[:row, xx] > 0.5).any(0) & (other[row:, xx] > 0.5).any(0)
                    ).mean()
                    price = 0.12 * np.std(np.diff(xx)) + 0.20 * abs(xx.mean() - prior_center[0])
                    cost = (
                        0.152 * abs(row - prior_center[1])
                        + price
                        - near
                        - 8.5 * closed
                        - 2.2 * votes
                    )
                    loc.append((cost, pts))
            if not loc:
                continue
            centers = min(loc, key=lambda e: e[0])[1].astype(float)
            order = np.argsort(before[:, int(np.argmax(np.ptp(before, axis=0)))], kind="stable")
            centers = centers[np.argsort(order)]
            space = min(dist[int(y), int(x)] for x, y in centers)
            scale = min(scale, max(0.59, space * 1.74 / max(extent)))
        else:
            # A pair of dots may switch from a vertical to a horizontal
            # stack. Move the shapes without distorting their terminals.
            old = int(np.argmax(np.ptp(before, axis=0)))
            new = int(np.argmax(own))
            order = np.argsort(np.argsort(before[:, old], kind="stable"))
            distance = own[new] - 0.9 * extent[new]
            if distance < 0.62 * extent[new] * (len(original) - 1):
                continue
            centers = np.tile(target, (len(original), 1))
            centers[:, new] += (order / (len(original) - 1) - 0.5) * min(
                distance, 1.57 * extent[new] * (len(original) - 1)
            )
            delta = before[:, 1 - old] - before[:, 1 - old].mean()
            centers[:, 1 - new] += np.clip(delta, -3.0, 3.0) * scale
            if new == 0 and old == 1:
                centers[:, 1] -= np.clip((centers[:, 0] - target[0]) * 0.16, -6.0, 6.0)
        shapes[j] = [
            place([path], pos, scale)[0] for path, pos in zip(original, centers, strict=True)
        ]
        info[j] = meta | dict(correction="marks")


def enclose(shapes):
    # Retain a narrow white band when a synthesized subtree is wholly
    # inside a frame. Only trust a large, closed counter within the frame.
    mask = mask_of(shapes[0])
    n, labels, stats, _ = cv2.connectedComponentsWithStats((mask < 0.23).astype(np.uint8))
    if n < 3:
        return
    options = [
        tuple(row)
        for row in stats[1:]
        if row[4] > 0.14 * 128 * 128 and min(row[:2]) > 0 and max(row[:2] + row[2:4]) < 128
    ]
    if not options:
        return
    x, y, w, h, n = max(options, key=lambda u: u[-1])
    lo = np.array([x, y]) + 3.0
    hi = np.array([x + w, y + h]) - 3.0
    prev = box(shapes[1])
    target = np.r_[np.maximum(prev[:2], lo), np.minimum(prev[2:], hi)]
    if min(size(target) / size(prev)) < 0.60:
        target = np.r_[lo, hi]
    shapes[1] = place(shapes[1], center(target), size(target) / size(prev))


def review(lib, shapes, info, guide, model, counts):
    keys, prior, table = model
    if len(keys) != len(info):
        return shapes, info
    replace(lib, keys, prior, table, guide, counts, shapes, info)
    repeated(lib, keys, prior, table, counts, shapes, info)
    free_marks(lib, keys, shapes, info, guide)
    if keys[0][0] == "⿴" and info[1]["kind"] == "nested":
        enclose(shapes)
    return shapes, info
