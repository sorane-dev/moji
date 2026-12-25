"""Rendered metrics: ink agreement, missing details and matched connected regions."""

import numpy as np
from metrics import components, iou, summary
from scipy import ndimage as ndi

SIZES = (24, 48, 128, 256)


def contact(labels, other):
    """Number of foreground components on the left not overlapping a right component."""
    touched = np.bincount(labels[other > 0], minlength=int(labels.max()) + 1)
    return int(np.count_nonzero(touched[1:] == 0))


def matches(a, b):
    """Check one-to-one overlap, including defects that cancel in global counts."""
    na, nb = int(a.max()), int(b.max())
    if na != nb:
        return False
    if na == 0:
        return True
    table = np.bincount(
        (a * (nb + 1) + b).ravel(), minlength=(na + 1) * (nb + 1)
    ).reshape(na + 1, nb + 1)
    counts = table[1:, 1:]
    # Require >50% of each region to overlap its partner in both directions.
    mutual = (counts * 2 > table[1:].sum(axis=1, keepdims=True)) & (
        counts * 2 > table[:, 1:].sum(axis=0, keepdims=True)
    )
    return int(mutual.sum()) == na


def holes(ink):
    labels, _ = ndi.label(~np.pad(ink >= 128, 1))
    return np.maximum(labels[1:-1, 1:-1] - 1, 0)


def metrics(y, x):
    if y.shape != x.shape or x.ndim != 2:
        raise ValueError("invalid dimensions")
    a, n, h = components(y)
    b, m, k = components(x)
    count_error = n != m or h != k
    matched = (
        not count_error and matches(a, b) and (not h or matches(holes(y), holes(x)))
    )
    return {
        "iou": iou(y, x),
        "topology": int(count_error),
        "lost": int(contact(a, b) > 0),
        "changed": int(not matched),
        "components_delta": m - n,
        "holes_delta": k - h,
    }


def aggregate(rows):
    return {
        **summary(rows),
        "changed": sum(r["changed"] for r in rows),
        "joined": sum(r["components_delta"] < 0 for r in rows),
        "split": sum(r["components_delta"] > 0 for r in rows),
        "filled": sum(r["holes_delta"] < 0 for r in rows),
        "extra_holes": sum(r["holes_delta"] > 0 for r in rows),
    }


def compare(refs, outputs, overflow, ids):
    result = {"sizes": {}, "rows": [{"id": name, "pass": True} for name in ids]}
    for s, target in refs.items():
        if len(ids) != len(target):
            raise ValueError("wrong reference count")
        ms = [metrics(a, b) for a, b in zip(target, outputs[s], strict=True)]
        result["sizes"][str(s)] = {**aggregate(ms), "overflow": len(overflow[s])}
        for gid, (r, m) in enumerate(zip(result["rows"], ms, strict=True), 1):
            r[str(s)] = m
            m["overflow"] = gid in overflow[s]
            r["pass"] &= not (m["changed"] or m["overflow"])
    result["passed"] = sum(r["pass"] for r in result["rows"])
    return result
