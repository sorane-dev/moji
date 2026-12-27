"""Calibrate borrowed components by leaving each IPAex character out of the library."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTFont

if __package__:
    from . import gothic_parts as parts
    from .gothic_data import ROOT, digest, save
    from .gothic_fit import stabilize
    from .gothic_quality import soft_iou
    from .gothic_sources import Sources
    from .gothic_train import masks, read_split
else:
    import gothic_parts as parts
    from gothic_data import ROOT, digest, save
    from gothic_fit import stabilize
    from gothic_quality import soft_iou
    from gothic_sources import Sources
    from gothic_train import masks, read_split


def distance(m):
    return cv2.distanceTransform((m < 128).astype(np.uint8), cv2.DIST_L2, 5)


def divide(component, body):
    """Use only the Mincho outlines to partition a full prediction."""
    return distance(component) > distance(body)


def eligible(r):
    if r["same_base"] and r["iou"] >= 0.98 and not r["dx"] and not r["dy"]:
        return "variant"
    if r["iou"] >= 0.94 and r["agreement"] >= 0.85:
        return "shared"
    return None


def raw_mask(raw):
    return (cv2.GaussianBlur(raw, (0, 0), 0.75) >= 128).astype(np.uint8) * 255


def support(raw, target, keep, insert):
    """Independently check a borrowed part against the unstabilized prediction.

    A safeguard for missing Mincho strokes can reinsert a serif into an
    intentionally redesigned stroke. Accept a correction that restores
    agreement with the original prediction in that region.
    """
    query = raw * (~keep)
    similarity = soft_iou(query, insert)
    gain = similarity - soft_iou(query, target * (~keep))
    return {
        "raw_iou": similarity,
        "raw_gain": gain,
        "supported": similarity >= 0.85 or gain >= 0.02,
    }


def best_offset(raw, target, keep, insert):
    """Try integer registration only for otherwise unsupported components.

    The input is the pre-repair binary guide. Sum its overlap with the full
    donor alpha, using exact integer arithmetic for reproducible ties. Only
    shifts keeping a white border around the complete donor are considered.
    """
    if support(raw, target, keep, insert)["supported"]:
        return None
    if not np.all((raw == 0) | (raw == 255)):
        raise ValueError("Expected a binary Gothic guide")
    query = (raw > 0) & ~keep
    ys, xs = np.nonzero(insert)
    if len(xs) < 180 or not query.any():
        return None
    left, top, right, bottom = (
        int(xs.min()),
        int(ys.min()),
        int(xs.max()) + 1,
        int(ys.max()) + 1,
    )
    h, w = insert.shape
    if not (left > 0 and top > 0 and right < w and bottom < h):
        return None
    x0, y0 = max(1, left - 5), max(1, top - 5)
    template = insert[top:bottom, left:right]
    window = query[y0 : min(h - 1, bottom + 5), x0 : min(w - 1, right + 5)]
    views = np.lib.stride_tricks.sliding_window_view(window, template.shape)
    overlap = np.einsum("ijxy,xy->ij", views, template, dtype=np.int64)
    union = 255 * int(query.sum()) + int(template.sum()) - overlap
    iou = overlap / union
    y, x = np.indices(iou.shape)
    x += x0 - left
    y += y0 - top
    rank = iou - 0.0025 * (abs(x) + abs(y))
    best = np.unravel_index(rank.argmax(), rank.shape)
    if iou[best] < 0.90:
        return None
    return int(x[best]), int(y[best])


def register(raw, target, keep, insert, match):
    if match["side"] not in ("L", "R") or eligible(match) != "shared":
        return None
    return best_offset(raw, target, keep, insert)


def measure(before, trial, target):
    a = soft_iou(target, before)
    b = soft_iou(target, trial)
    return {"before": a, "after": b, "delta": b - a}


def summary(results):
    if not results:
        return {"count": 0}
    delta = np.array([r["delta"] for r in results])
    return {
        "count": len(results),
        "mean": float(delta.mean()),
        "improved": int((delta > 0).sum()),
        "drop_002": int((delta < -0.02).sum()),
        "component_iou": float(np.mean([r["component_iou"] for r in results])),
    }


def evaluate(args):
    version = parts.signature(args)
    src = Sources(args.proto)
    rows = read_split(args.data, "train")
    guide = args.guide / "coarse.raw"
    info = json.loads((args.guide / "coarse.json").read_text())
    if (
        info["split"] != "train"
        or info["data"] != digest(args.data / "manifest.json")
        or info["guide"] != digest(guide)
        or info["count"] != len(rows)
    ):
        raise ValueError("Expected matching IPAex training guide")
    base = masks(guide)
    serif = masks(args.data / "train" / "input.raw")
    targets = masks(args.data / "train" / "target.raw")
    index = {r["cp"]: j for j, r in enumerate(rows)}
    records = []
    with (
        TTFont(args.font, fontNumber=0, lazy=True) as proof,
        TTFont(src.ipa("m"), lazy=True) as m,
    ):
        cmap = m.getBestCmap()
        for side, library in parts.catalog(args, proof).items():
            bodies = parts.renders(
                [
                    parts.part(m["glyf"][cmap[item.cp]], item.before, other=True)
                    for item in library.items
                ]
            )
            for i, item in enumerate(library.items):
                found = library.match(
                    item.serif, library.sources[i], set(), exclude=item.cp
                )
                if not found:
                    continue
                j = index[item.cp]
                use = library.bycp[found["cp"]]
                component = library.targets[use]
                # This diagnostic isolates component selection. The frozen guide
                # has seen the training pairs and is not a held-out baseline.
                regular = (stabilize(serif[j], base[j]) >= 120).astype(np.uint8) * 255
                keep = divide(library.sources[i], bodies[i])
                guide_mask = raw_mask(base[j])
                offset = None
                if args.align_donor:
                    offset = register(
                        guide_mask, regular, keep, component, {**found, "side": side}
                    )
                    if offset is not None:
                        dx, dy = offset
                        component = np.roll(component, (dy, dx), axis=(0, 1))
                trial = cv2.max(regular * keep, component)
                fit = support(guide_mask, regular, keep, component)
                metrics = measure(regular, trial, targets[j])
                records.append(
                    {
                        **found,
                        **metrics,
                        **fit,
                        "offset": offset,
                        "source": item.cp,
                        "side": side,
                        "component_iou": soft_iou(component, library.targets[i]),
                        "accepted": eligible(found),
                    }
                )
            print(side, len(records), flush=True)
    if version != parts.signature(args):
        raise ValueError("Changed library inputs")
    selected = [r for r in records if r["accepted"]]
    return {
        "library": version,
        "guide": info,
        "description": "Training diagnostic, excluding the query from component retrieval only",
        "all": summary(records),
        "overlap": summary([r for r in records if r["iou"] >= 0.94]),
        "agreement": summary(selected),
        "selected": summary([v for v in selected if v["supported"]]),
        "translated": summary([v for v in selected if v["offset"]]),
        "align_donor": args.align_donor,
        "rows": records,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--guide", type=Path, required=True)
    p.add_argument("--proto", type=Path, default=ROOT)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--align-donor", action="store_true")
    args = p.parse_args()
    cv2.setNumThreads(1)
    result = evaluate(args)
    save(args.out, result)
    print(result["overlap"], result["selected"])


if __name__ == "__main__":
    main()
