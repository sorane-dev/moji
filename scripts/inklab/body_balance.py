"""Reconsider missing, merged, and overly compressed outline proposals.

Use an independent prediction of the space and amount of ink needed by
each part to assess the candidates, not just resemblance to a predicted
whole. This is especially useful when an operator is poorly sampled.
"""

from functools import lru_cache
import numpy as np

from body_model import Context
from elastic_axes import contact
from ids_tree import OPS, parse, write
from loop_lend import bounds, expected, fit_box, polish
from loop_flex import loss, mask_of, residual


@lru_cache(maxsize=2)
def advisor(root, lib, stamp):
    return Context(root, lib)


def query(lib, units):
    root = lib.corpus.folder.parent
    net = advisor(root, lib, (root / "body-model/config.json").stat().st_mtime_ns)
    info = []
    lookup = []
    for j, node in enumerate(units):
        q = parse(node.recipe)
        if isinstance(q, str) or q[0] not in OPS:
            continue
        keys = [(q[0], i, write(x)) for i, x in enumerate(q[1])]
        lookup.append(j)
        info.append(keys)
    values = net.batch(info)
    return {j: (keys, b, h) for j, keys, (b, h) in zip(lookup, info, values, strict=True)}


def breathing(paths, target):
    """Re-space columns or rows, absorbing more change in open areas."""
    mask = mask_of(paths)
    box = bounds(mask)
    axis = []
    for d in range(2):
        # Density along this axis, then a bounded monotone stretch.
        start, end = box[d], box[d + 2]
        w = mask.mean(d)
        mean = np.convolve(w, np.array([1.0, 2.0, 4.0, 2.0, 1.0]) * 0.1, "same")
        mass = mean.clip(0.0, 0.5)
        flex = 0.24 + np.exp(-5.5 * mass)
        interval = flex[int(start) : int(end)]
        distance = target[d + 2] - target[d]
        interior = 1.0 + (distance - end + start) * interval / max(interval.sum(), 0.01)
        rates = np.ones_like(flex)
        rates[int(start) : int(end)] = interior.clip(0.44, 2.3)
        positions = np.r_[0.0, rates.cumsum()]
        offset = (target[d] + target[d + 2] - positions[int(start)] - positions[int(end)]) * 0.5
        positions += offset
        axis.append(positions - np.arange(129))

    def apply(p):
        return p + np.column_stack(
            [np.interp(p[:, j], np.arange(129), v) for j, v in enumerate(axis)]
        )

    return [(cmd, apply(p)) for cmd, p in paths]


def guard(v, box):
    a = v[:4].copy() * 128.0
    if not np.all(np.isfinite(a)) or min(a[2:] - a[:2]) < 5.0 or min(a) < -9.0 or max(a) > 137.0:
        a = box.copy()
    return a.clip(0.0, 128.0)


def assessment(x, prior, table):
    """Errors are in approximate black pixels on the 128 design sheet."""
    n = x.sum()
    coordinates = (np.arange(128) + 0.5) / 128.0
    center = np.array([x.sum(k) @ coordinates for k in range(2)]) / max(n, 1.0)
    box = bounds(x) / 128.0
    profile = x.reshape(8, 16, 8, 16).mean((1, 3))
    mismatch = np.abs(profile - table).sum() * 256.0
    mass = abs(n - 16384.0 * np.clip(prior[6], 0.0005, 0.74))
    border = np.minimum(abs(box - prior[:4]), 0.4).sum()
    center = np.minimum(abs(center - prior[4:6]), 0.30).sum()
    return float(0.19 * mismatch + 0.31 * mass + 590.0 * border + 620.0 * center)


def retouch(lib, forms, info, guide, model, weight=0.63, counts=None):
    from loop_totals import mismatch

    keys, pred, density = model
    if len(keys) != len(forms):
        return forms, info
    fields = guide.astype("float32") / 255.0
    surface = contact(guide)
    shapes = list(forms)
    maps = list(map(mask_of, forms))
    copies = [dict(v) for v in info]
    for j in sorted(range(len(keys)), key=lambda r: -info[r]["count"]):
        key = keys[j]
        meta = copies[j]
        other = residual(maps, j)
        prior = pred[j]
        stats = density[j]
        ref = lib.boxes.get(key[:2])
        if ref is None:
            continue
        goal = guard(prior, ref)
        requested = expected(fields, other, ref)
        meta["predicted"] = np.round(prior.astype(float) * 1000.0, 2).tolist()
        estimate = counts.guess(key[2]) if counts and meta["kind"] != "nested" else None
        original, rec = mismatch(estimate, shapes[j])
        if rec:
            meta["totals"] = rec
        if meta["count"] >= 12 and meta["kind"] == "role":
            continue
        x = maps[j]
        err0 = loss(fields, x, other)
        err1 = assessment(x, prior, stats)
        if original < 130 and err0 < 210 and err1 < 500:
            continue
        if original < 130 and meta["count"] >= 4 and err1 < 710 and err0 < 530:
            continue
        priority = weight
        best = err0 + priority * err1 + original

        def score(y):
            return loss(fields, y, other) + priority * assessment(y, prior, stats)

        target = goal * 0.74 + requested * 0.26
        options = [(shapes[j], meta)]
        if meta["kind"] != "nested":
            for item in lib.peers(key, limit=8, include=True):
                record = dict(
                    kind="reused" if item.group >= 0 else "whole",
                    key=key[2],
                    group=item.group,
                    count=item.count,
                    examples=item.source,
                    predicted=meta["predicted"],
                )
                options.append((item.paths, record))
        top = []
        for paths, candidate in options:
            choices = [paths, fit_box(paths, goal), fit_box(paths, target), breathing(paths, goal)]
            quick, id = min((score(mask_of(v)), k) for k, v in enumerate(choices))
            cost = 0.0 if meta is candidate else 24.0 + 14.0 * np.log1p(meta["count"])
            if estimate:
                charge, status = mismatch(estimate, paths)
                candidate["totals"] = status
                cost += charge
            top.append((quick + cost, choices[id], candidate, cost))
        selected = None
        for before, pair, record, price in sorted(top, key=lambda a: a[0])[:4]:
            if before > best * 1.65 + 230:
                break
            z = polish(pair, other, fields, surface, key[0])
            for candidate in [z, pair]:
                im = mask_of(candidate)
                after = score(im) + price
                if after + 5.0 < best:
                    best = after
                    selected = (candidate, im, record)
        meta["layout_cost"] = float(err1)
        if selected is not None:
            h, m, r = selected
            shapes[j], maps[j] = h, m
            copies[j] = r | dict(refit=True, layout_cost=assessment(m, prior, stats))
    return shapes, copies
