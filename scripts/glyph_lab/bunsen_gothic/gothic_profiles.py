"""Cross-check stem widths and edge curvature away from the 256px fitting grid."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import freetype as ft
import numpy as np

if __package__:
    from .gothic_contacts import assign, pairs
    from .gothic_data import digest, save
    from .gothic_quality import components, render, soft_iou
    from .gothic_screen import WEIGHTS, instance
    from .gothic_train import masks, read_split
else:
    from gothic_contacts import assign, pairs
    from gothic_data import digest, save
    from gothic_quality import components, render, soft_iou
    from gothic_screen import WEIGHTS, instance
    from gothic_train import masks, read_split


SIZES = (192, 384)


class Sections:
    """Run index and fractional edge positions for three separated scanlines."""

    def __init__(self, mask, step):
        n = len(mask)
        binary = (mask >= 128).astype(np.uint8)
        scan, edge = np.nonzero(np.diff(np.pad(binary, ((0, 0), (1, 1))), axis=1))
        y, a, b = scan[::2], edge[::2], edge[1::2]
        use = (a > 0) & (b < n) & (b - a >= n * 0.018) & (b - a <= n * 0.11)
        y, a, b = (x[use] for x in (y, a, b))
        # A zero index denotes whitespace or a run which is outside our width band.
        ordinal = np.arange(1, len(y) + 1)
        lookup = np.zeros((n, n), np.int32)
        lookup[y, a] = ordinal
        lookup[y, b] = -ordinal
        np.cumsum(lookup, axis=1, out=lookup)
        self.index = lookup
        self.mid = (y, (a + b) // 2)
        left = a + 1 - (mask[y, a].astype(float) + mask[y, a - 1]) / 255.0
        right = b - 1 + (mask[y, b].astype(float) + mask[y, b - 1]) / 255.0
        self.edges = np.column_stack((np.r_[0, left], np.r_[0, right]))
        triplets = np.zeros((len(y) + 1, 3), np.int32)
        inside = (y >= step) & (y < n - step)
        triplets[ordinal[inside]] = lookup[
            y[inside, None] + [-step, 0, step], self.mid[1][inside, None]
        ]
        pos = self.edges[triplets]
        # Ignore junctions and lines steeper than this scan direction can resolve.
        ok = (triplets > 0).all(1) & (
            np.max(abs(np.diff(pos, axis=1)), axis=(1, 2)) <= step * 1.1
        )
        triplets[~ok] = 0
        self.ids = triplets
        self.count = int(ok.sum())

    def map_to(self, other):
        return np.r_[0, other.index[self.mid]]


def matched(a, b):
    """All six transitions must agree in both directions, even at a crossing."""
    ab, ba = a.map_to(b), b.map_to(a)
    left = a.ids[a.ids[:, 1] > 0]
    right = b.ids[ab[left[:, 1]]]
    shared = (ab[left] == right).all(1) & (ba[right] == left).all(1)
    return a.edges[left[shared]], b.edges[right[shared]]


def changes(samples, step):
    widths = samples[:, :, 1] - samples[:, :, 0]
    # First difference of width, second difference of each outline edge.
    # Both are normalized by the distance travelled along the nominal stem.
    slope = abs(widths[:, 2] - widths[:, 0]) / (2 * step)
    turn = abs(samples[:, 0] - 2 * samples[:, 1] + samples[:, 2]).mean(1) / step
    return np.array([slope.sum(), turn.sum()])


def compare(original, candidate):
    n = len(original)
    if n not in SIZES or any(
        a.dtype != np.uint8 or a.shape != (n, n) for a in (original, candidate)
    ):
        raise ValueError("Expected two same-size 192px or 384px grayscale renders")
    step = round(n * 6.5 / 256)
    out = np.zeros(7)
    for before, after in ((original, candidate), (original.T, candidate.T)):
        a, b = Sections(before, step), Sections(after, step)
        first, second = matched(a, b)
        out[:3] += [a.count, b.count, len(first)]
        out[3:5] += changes(first, step)
        out[5:] += changes(second, step)
    return out


def summarize(values, radicals):
    if values.shape != (len(radicals), 7) or not np.isfinite(values).all():
        raise ValueError("Expected one finite paired measurement per GID")
    used = values[:, 2] > 0
    if not used.any():
        raise ValueError("No comparable stroke triplets")
    counts = values[:, :3].sum(0).astype(int)
    if (values[:, 2, None] > values[:, :2]).any():
        raise ValueError("More correspondences than samples")
    report = {
        "base_samples": int(counts[0]),
        "candidate_samples": int(counts[1]),
        "matched_samples": int(counts[2]),
        "matched_glyphs": int(used.sum()),
        "coverage": round(float(counts[2] / max(counts[:2])), 7),
    }
    paired = values[used, 3:] / values[used, 2, None]
    labels, group = np.unique(np.asarray(radicals)[used], return_inverse=True)
    draws = np.random.default_rng(301).integers(0, len(labels), (10000, len(labels)))
    sizes = np.bincount(group)[draws].sum(1)
    for j, name in enumerate(("width", "turn")):
        a, b = paired[:, j], paired[:, j + 2]
        delta = a - b
        samples = np.bincount(group, weights=delta)[draws].sum(1) / sizes
        report[name] = {
            "base": round(float(a.mean()), 8),
            "candidate": round(float(b.mean()), 8),
            "less": int((delta > 1.0e-9).sum()),
            "more": int((delta < -1.0e-9).sum()),
            "gain95": np.quantile(samples, [0.025, 0.975]).round(8).tolist(),
        }
    return report


@lru_cache(maxsize=6)
def face(path, w):
    return instance(path, w)


def sample(job):
    paths, w, n, gid = job
    return compare(*(render(face(path, w), gid, n) for path in paths))


def joint(*labels):
    """Number of pairs connected in every assignment on the same support."""
    identity = np.unique(np.stack(labels, axis=1), axis=0, return_inverse=True)[1]
    return pairs(identity + 1)


def transitions(teacher, original, candidate):
    """Compare the same pairs and report lost correspondences separately."""
    shared = (teacher > 0) & (original > 0) & (candidate > 0)
    t, a, b = (v[shared] for v in (teacher, original, candidate))
    at, bt, ab, all_three = joint(a, t), joint(b, t), joint(a, b), joint(a, b, t)
    teacher_pairs = pairs(t)
    joins = ab - all_three
    splits = teacher_pairs - at - bt + all_three
    return {
        "reference_regions": int(np.count_nonzero(teacher)),
        "newly_missing": int(
            np.count_nonzero((teacher > 0) & (original > 0) & (candidate == 0))
        ),
        "recovered": int(
            np.count_nonzero((teacher > 0) & (original == 0) & (candidate > 0))
        ),
        "missing_both": int(
            np.count_nonzero((teacher > 0) & (original == 0) & (candidate == 0))
        ),
        "compared_pairs": len(t) * (len(t) - 1) // 2,
        "joined_both": joins,
        "join_fixed": pairs(a) - at - joins,
        "join_added": pairs(b) - bt - joins,
        "split_both": splits,
        "split_fixed": teacher_pairs - at - splits,
        "split_added": teacher_pairs - bt - splits,
    }


@lru_cache(maxsize=1)
def references(folder):
    return masks(folder / "mj.raw"), masks(folder / "target.raw")


def white_regions(mask):
    field = np.pad(mask < 128, 1, constant_values=True).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(field, connectivity=4)
    # Padded outside is 1. Retain only the closed white regions.
    return np.maximum(labels[1:-1, 1:-1] - 1, 0), stats[2:]


def rectangles(source):
    labels, stats = white_regions(source)
    valid = (stats[:, 2:4].min(1) >= 8) & (
        stats[:, 4] >= stats[:, 2] * stats[:, 3] * 0.984
    )
    return [np.flatnonzero(labels.ravel() == i + 1) for i in np.flatnonzero(valid)]


def fills(ref, mask):
    """Require appreciable overlap on both sides and reject ambiguous merged areas."""
    labels, stats = white_regions(mask)
    top = []
    for indices in ref:
        counts = np.bincount(labels.ravel()[indices], minlength=2)[1:]
        j = int(counts.argmax())
        if counts[j] < 0.18 * len(indices) or counts[j] < 0.4 * stats[j, 4]:
            top.append(-1)
        else:
            top.append(j)
    return np.array(
        [
            stats[j, 4] / float(stats[j, 2] * stats[j, 3])
            if j >= 0 and top.count(j) == 1
            else 0.0
            for j in top
        ]
    )


def counters(ref, images):
    if not ref:
        return np.zeros(9)
    a, b = (fills(ref, mask) for mask in images)
    ok = (a > 0) & (b > 0)
    return np.array(
        [
            len(a),
            ok.sum(),
            ((a > 0) & (b == 0)).sum(),
            ((a == 0) & (b > 0)).sum(),
            (a[ok] >= 0.99).sum(),
            (b[ok] >= 0.99).sum(),
            a[ok].sum(),
            b[ok].sum(),
            (b[ok] < a[ok] - 0.02).sum(),
        ]
    )


def counter_report(ids, rows):
    result = {}
    for k, w in enumerate(WEIGHTS):
        m = np.stack([row[k] for row in rows])
        n, same, lost, recovered, before, after, x, y, worse = m.sum(0)
        result[str(w)] = {
            "reference": int(n),
            "matched": int(same),
            "newly_missing": int(lost),
            "recovered": int(recovered),
            "base_rectangular": int(before),
            "candidate_rectangular": int(after),
            "base_fill": round(float(x / same), 8) if same else None,
            "candidate_fill": round(float(y / same), 8) if same else None,
            "fill_drop_002": int(worse),
            "inspect": [i for i, v in zip(ids, m, strict=True) if v[2] or v[8]],
        }
    return result


def contacts(job):
    paths, folder, k, gid = job
    source, target = references(folder)
    ref = components(source[k], False)
    teacher = target[k]
    images = [render(face(p, 400), gid) for p in paths]
    result = transitions(*(assign(ref, mask) for mask in [teacher, *images]))
    result.update(
        base_iou=soft_iou(images[0], teacher),
        candidate_iou=soft_iou(images[1], teacher),
    )
    refs = rectangles(source[k])
    shapes = [
        counters(refs, images if w == 400 else [render(face(p, w), gid) for p in paths])
        for w in WEIGHTS
    ]
    return result, shapes


def contact_report(ids, rows):
    if not rows or len(ids) != len(rows):
        raise ValueError("Missing contact readings")
    out = {key: sum(v[key] for v in rows) for key in rows[0]}
    for key in ("base_iou", "candidate_iou"):
        out[key] = round(float(out[key] / len(rows)), 8)
    out["changed"] = [
        {"gid": gid, **v}
        for gid, v in zip(ids, rows, strict=True)
        if any(
            v[k]
            for k in (
                "newly_missing",
                "recovered",
                "join_added",
                "join_fixed",
                "split_added",
                "split_fixed",
            )
        )
    ]
    review = []
    for what in ("join", "split"):
        if out[f"{what}_added"] > out[f"{what}_fixed"]:
            review.append(what)
    if out["newly_missing"] or not out["compared_pairs"]:
        review.append("contacts_support")
    return out, review


def evaluate(args):
    files = {
        "base": args.base,
        "candidate": args.font,
        "data": args.data / "manifest.json",
    }
    prior = json.loads(args.style.read_text())
    split = prior["split"]

    def check():
        if split not in ("noto-valid", "noto-test") or prior["sources"] != {
            key: digest(p) for key, p in files.items()
        }:
            raise ValueError("Supply the matching saved style comparison")
        return read_split(args.data, split)

    rows = check()
    ids = [r["id"] for r in rows]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("Expected distinct GIDs")
    if (
        [r["gid"] for r in prior["rows"]] != ids
        or prior["weight"] != 400
        or prior["size"] != 256
    ):
        raise ValueError("Style report and sample set do not match")
    groups = [r["radical"] for r in rows]
    paths = (args.base, args.font)
    report = {
        "sources": prior["sources"],
        "split": split,
        "freetype": list(ft.version()),
        "count": len(ids),
        "samples": {},
        "review": [],
    }
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for weight in WEIGHTS:
            for size in SIZES:
                label = f"{weight}_{size}"
                jobs = ((paths, weight, size, i) for i in ids)
                stats = summarize(
                    np.vstack(list(pool.map(sample, jobs, chunksize=12))), groups
                )
                report["samples"][label] = stats
                if stats["coverage"] < 0.95 or stats["matched_glyphs"] != len(ids):
                    report["review"].append(f"{label}_support")
                for key in ("width", "turn"):
                    if stats[key]["gain95"][0] <= 0:
                        report["review"].append(f"{label}_{key}")
                print(label, stats, flush=True)
        jobs = ((paths, args.data / split, k, i) for k, i in enumerate(ids))
        paired, shapes = zip(*pool.map(contacts, jobs, chunksize=12), strict=True)
        report["contacts"], flags = contact_report(ids, paired)
        report["counters"] = counter_report(ids, shapes)
        report["review"].extend(flags)
    if rows != check():
        raise ValueError("Inputs changed")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("font", type=Path)
    for name in ("base", "data", "style", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--require-improvement", action="store_true")
    args = p.parse_args()
    if args.workers < 1 or args.out.exists():
        p.error("Use positive workers and a new output file")
    report = evaluate(args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    save(args.out, report)
    print("review", report["review"])
    if args.require_improvement and report["review"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
