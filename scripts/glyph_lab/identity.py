"""Measure retention of small visual differences. No lookup is used for inference.

Search all GJ outlines for a rival at the test size. Sum ink within successively
finer cells to bound grayscale IoU from above. This avoids an approximate
nearest-neighbour search and retains genuine ties.
"""

import argparse
import time
from pathlib import Path

import freetype as ft
import numpy as np
from comparison import read
from highres import ACGJM
from metrics import iou, save_json
from outline import set_origin
from prepare import digest, render
from qa_data import load
from scipy.spatial.distance import cdist


def pool(x, stride):
    n, h, w = x.shape
    if h % stride or w % stride:
        raise ValueError("incompatible size")
    return (
        x.reshape(n, h // stride, stride, w // stride, stride)
        .sum(axis=(2, 4), dtype=np.int32)
        .reshape(n, -1)
    )


def similarity(total, distance):
    return (total - distance) / np.maximum(total + distance, 1)


def rivals(ref, queries, ids):
    """Best non-target match per query, resolving ties by reference order."""
    n, h, w = ref.shape
    if (
        n < 2
        or h != w
        or h % 8
        or queries.shape != (len(ids), h, w)
        or ref.dtype != np.uint8
        or queries.dtype != np.uint8
    ):
        raise ValueError("invalid reference inputs")
    ids = np.asarray(ids)
    if np.any((ids < 0) | (ids >= n)):
        raise ValueError("bad reference index")
    strides = (8, 4, 2, 1)
    arrays = [pool(ref, k) if k > 1 else ref.reshape(n, -1) for k in strides]
    totals = arrays[0].sum(axis=1)
    bank = arrays[0].astype(np.float64)
    for start in range(0, len(ids), 48):
        block = queries[start : start + 48]
        chunks = [
            pool(block, k) if k > 1 else block.reshape(len(block), -1) for k in strides
        ]
        sums = chunks[0].sum(axis=1)[:, None] + totals
        bound = similarity(sums, cdist(chunks[0], bank, metric="cityblock"))
        for j, z in enumerate(block):
            avoid = ids[start + j]
            bound[j, avoid] = -1
            winner = int(bound[j].argmax())
            best = iou(ref[winner], z)
            # L1 over cell sums is a lower bound on pixel L1. Refine only
            # potential improvements, always evaluating the initial rival.
            remaining = np.flatnonzero(bound[j] >= best)
            evaluated = 0
            for first in range(0, len(remaining), 256):
                possible = remaining[first : first + 256]
                for k in range(1, len(strides)):
                    if not len(possible):
                        break
                    pixels = arrays[k][possible]
                    delta = np.abs(
                        np.subtract(pixels, chunks[k][j], dtype=np.int32)
                    ).sum(axis=1)
                    scores = similarity(sums[j, possible], delta)
                    if k + 1 == len(strides):
                        evaluated += len(possible)
                        idx = int(scores.argmax())
                        other = int(possible[idx])
                        if (scores[idx], -other) > (best, -winner):
                            best = float(scores[idx])
                            winner = other
                    else:
                        possible = possible[scores >= best]
            yield winner, best, evaluated


def retention(truth, other, query):
    """Signed preference under L1 distance and accuracy on differing signs."""
    if not (truth.shape == other.shape == query.shape):
        raise ValueError("incompatible masks")
    a, b, c = (x.astype(np.int16) for x in (truth, other, query))
    denom = int(np.abs(a - b).sum())
    signs = (a >= 128) != (b >= 128)
    good = int(np.count_nonzero(signs & ((a >= 128) == (c >= 128))))
    score = int(np.abs(c - b).sum() - np.abs(c - a).sum())
    return {
        "margin": score / denom if denom else None,
        "different": int(signs.sum()),
        "retained": good,
        "variant_ink": int(np.count_nonzero(signs & (a >= 128))),
        "retained_ink": int(np.count_nonzero(signs & (a >= 128) & (c >= 128))),
    }


def reference(side):
    face = ft.Face(str(ACGJM))
    ids = []
    images = []
    clipped = []
    set_origin(face, side)
    for gid in range(1, face.num_glyphs):
        label = face.get_glyph_name(gid).decode()
        if not label.startswith("gj"):
            continue
        mask = render(face, gid, side, clipped)
        if not mask.any():
            raise ValueError(f"empty glyph {label}")
        ids.append(label)
        images.append(mask)
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate GJ ids")
    return ids, np.stack(images), [face.get_glyph_name(g).decode() for g in clipped]


def query(root, label, side, signature, n):
    if label == "catalogue":
        folder = root / "repair/gj"
        method = "catalogue"
    else:
        folder = root / label / "gj"
        method = read(folder.parent / "selection.json")["winner"]
    record = read(folder / f"{method}.json")
    if record.get("ordering", signature) != signature:
        raise ValueError("inconsistent reference set")
    file = folder / f"{method}-{side}.raw"
    return np.memmap(file, np.uint8, "r", shape=(n, side, side)), record, file


def audit(root, labels, side):
    dataset, teacher, signature = load(root, "gj")
    ids, refs, clip = reference(side)
    lookup = {x: i for i, x in enumerate(ids)}
    loc = np.array([lookup[x] for x in teacher.ids])
    truth = refs[loc]
    if not np.array_equal(teacher.images(side), truth):
        raise ValueError("unexpected reference")
    out = root / "identity"
    out.mkdir(exist_ok=True)
    for label in labels:
        path = out / f"{label}-{side}.json"
        then = time.monotonic()
        predicted, report, file = query(root, label, side, signature, len(loc))
        records = []
        for i, (other, score, count) in enumerate(rivals(refs, predicted, loc)):
            self_score = iou(truth[i], predicted[i])
            src = report["rows"][i]
            if (
                teacher.ids[i] != src["id"]
                or abs(src[str(side)]["iou"] - self_score) > 1e-9
            ):
                raise ValueError("source ordering or cached rendering mismatch")
            detail = retention(truth[i], refs[other], predicted[i])
            records.append(
                {
                    "id": teacher.ids[i],
                    "rival": ids[other],
                    "target_iou": self_score,
                    "rival_iou": score,
                    "target_to_rival": iou(truth[i], refs[other]),
                    "gap": self_score - score,
                    "evaluated": count,
                    "cursive": dataset[i]["cursive"],
                    **detail,
                }
            )
            if i % 512 == 511:
                print(label, side, i + 1, round(time.monotonic() - then, 1), flush=True)
        gaps = np.array([r["gap"] for r in records])
        overall = {
            "n": len(records),
            "closer": int(np.sum(gaps < 0)),
            "ties": int(np.sum(gaps == 0)),
            "near_002": int(np.sum(gaps < 0.02)),
            "identical_references": sum(r["margin"] is None for r in records),
            "p01": float(np.quantile(gaps, 0.01)),
            "median": float(np.median(gaps)),
        }
        save_json(
            path,
            {
                "cohort": signature,
                "reference": digest(ACGJM),
                "dictionary": len(ids),
                "clipped": clip,
                "masks": digest(file),
                "size": side,
                "label": label,
                "stats": overall,
                "rows": records,
            },
        )
        print(
            label,
            side,
            overall,
            "dictionary",
            len(ids),
            "clipped",
            len(clip),
            flush=True,
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("labels", nargs="+")
    ap.add_argument("--size", type=int, choices=[24, 48, 128, 256], default=128)
    args = ap.parse_args()
    audit(args.root, args.labels, args.size)
