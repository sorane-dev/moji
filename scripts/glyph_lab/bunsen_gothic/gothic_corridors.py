"""Learn which neighboring strokes of the Mincho source stay separate in Gothic."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

if __package__:
    from .gothic_contacts import assign, pairs
    from .gothic_data import digest
    from .gothic_fit import compile_face, resolve, stabilize
    from .gothic_quality import (
        compare_components,
        components,
        fit_error,
        render,
        soft_iou,
    )
    from .gothic_train import masks, read_split
else:
    from gothic_contacts import assign, pairs
    from gothic_data import digest
    from gothic_fit import compile_face, resolve, stabilize
    from gothic_quality import (
        compare_components,
        components,
        fit_error,
        render,
        soft_iou,
    )
    from gothic_train import masks, read_split


N_FEATURES = 47
CUTOFF = 0.96
LEVEL = 140


def regions(src):
    """Find neighboring components by the boundary where their nearest labels change.

    Features use only the Mincho input. Measure bounding boxes, strokes, density
    around the narrowest point, and the shape and distance of the intervening gap.
    """
    binary = (src >= 128).astype(np.uint8)
    _n, labels, boxes, centers = cv2.connectedComponentsWithStats(
        binary, connectivity=8
    )
    areas = boxes[1:, 4]
    uses = areas >= 20
    if uses.sum() < 2:
        return None
    d, nearest = cv2.distanceTransformWithLabels(
        (~np.r_[False, uses][labels]).astype(np.uint8),
        cv2.DIST_L2,
        5,
        labelType=cv2.DIST_LABEL_CCOMP,
    )
    # Map packed labels to the source component indices.
    order = np.zeros(int(nearest.max()) + 1, int)
    yy, xx = np.where((labels != 0) & (d == 0))
    order[nearest[yy, xx]] = np.r_[-1, np.cumsum(uses) - 1][labels[yy, xx]]
    near = order[nearest]
    m = near.astype(np.float32)
    lo, hi = cv2.erode(m, None), cv2.dilate(m, None)
    keep = (lo != hi) & (d <= 12.5)
    codes = lo.astype(np.int32) * int(uses.sum()) + hi.astype(np.int32)
    keys, counts = np.unique(codes[keep], return_counts=True)
    neighbors = []
    box = boxes[1:][uses]
    cent = centers[1:][uses]
    for key, count in zip(keys, counts):
        if count < 3:
            continue
        a, b = divmod(int(key), len(box))
        v, u = np.where(keep & (codes == key))
        z = d[v, u]
        least = z.min()
        if least > 10:
            continue
        local = z <= least + 1.5
        x, y = u[local].mean(), v[local].mean()

        # Describe both strokes independently of label order.
        def describe(i, x=x, y=y):
            l, t, w, h, area = box[i]
            cx, cy = cent[i]
            return [
                w,
                h,
                area,
                area / w / h,
                (x - l) / w,
                (y - t) / h,
                (x - cx) / w,
                (y - cy) / h,
            ]

        def density(im, x=x, y=y):
            out = []
            for radius in (6, 14, 32):
                patch = im[
                    max(0, int(y) - radius) : int(y) + radius + 1,
                    max(0, int(x) - radius) : int(x) + radius + 1,
                ]
                out.append(patch.mean())
            return out

        if box[a, 4] > box[b, 4]:
            a, b = b, a
        near_c = near[
            max(0, int(y) - 10) : int(y) + 11, max(0, int(x) - 10) : int(x) + 11
        ]
        f = [
            len(box),
            int(binary.sum()),
            x,
            y,
            least,
            float(z.mean()),
            len(z),
            local.sum(),
            u[local].std(),
            v[local].std(),
            u.std(),
            v.std(),
            int(np.ptp(u)),
            int(np.ptp(v)),
            (z < 3).sum(),
            (z < 6).sum(),
            *describe(a),
            *describe(b),
            np.mean(near_c == a),
            np.mean(near_c == b),
            *density(src),
        ]
        for axis in (0, 1):
            l1, l2 = box[a, axis], box[b, axis]
            r1 = l1 + box[a, axis + 2]
            r2 = l2 + box[b, axis + 2]
            o = min(r1, r2) - max(l1, l2)
            f.extend(
                [
                    l2 - l1,
                    r2 - r1,
                    o,
                    abs(cent[a, axis] - cent[b, axis]),
                    o / min(r1 - l1, r2 - l2),
                ]
            )
        neighbors.append((f, a, b, (v, u, z)))
    return (labels, areas), neighbors


def datum(pair):
    cv2.setNumThreads(1)
    src, target = pair
    r = regions(src)
    if r is None:
        return []
    ref, items = r
    match = assign(ref, target)
    return [
        [*feat, int(match[a] != match[b])]
        for feat, a, b, _ in items
        if match[a] and match[b]
    ]


def samples(data, name, workers):
    rows = read_split(data, name)
    src = masks(data / name / "input.raw")
    target = masks(data / name / "target.raw")
    features = []
    jobs = zip(src, target, strict=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for batch in pool.map(datum, jobs, chunksize=16):
            features.extend(batch)
    table = np.asarray(features, dtype=np.float32)
    print(name, len(rows), table.shape, flush=True)
    return table


def prepare(data, out, workers):
    if out.exists() or out.suffix != ".npz" or workers < 1:
        raise ValueError("Named .npz output must be new and workers positive")
    before = digest(data / "manifest.json")
    implementation = digest(Path(__file__))
    ipa = samples(data, "train", workers)
    noto = samples(data, "noto-train", workers)
    if before != digest(data / "manifest.json") or implementation != digest(
        Path(__file__)
    ):
        raise ValueError("Training sources changed while measuring gaps")
    meta = {
        "manifest": before,
        "implementation": implementation,
        "sklearn": sklearn.__version__,
        "cv": cv2.__version__,
    }
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open("xb") as stream:
        np.savez_compressed(
            stream, ipa=ipa, noto=noto, meta=json.dumps(meta, sort_keys=True)
        )


def train(ipa, noto):
    for x in (ipa, noto):
        if (
            x.ndim != 2
            or x.shape[1] != N_FEATURES + 1
            or not np.isfinite(x).all()
            or x.dtype != np.float32
            or not np.array_equal(np.unique(x[:, -1]), [0, 1])
        ):
            raise ValueError("Malformed feature table or missing contact class")
    # Twice as much weight for IPAex, whose Mincho designs match the MJ source.
    a = np.vstack([noto, ipa, ipa])
    model = HistGradientBoostingClassifier(
        max_iter=130,
        learning_rate=0.09,
        max_leaf_nodes=22,
        min_samples_leaf=30,
        l2_regularization=0.25,
        random_state=133,
        early_stopping=False,
    )
    with threadpool_limits(limits=1):
        model.fit(a[:, :-1], a[:, -1])
    return model


def validate_features(path, manifest=None):
    with np.load(path, allow_pickle=False) as ar:
        meta = json.loads(ar["meta"].item())
    if (
        meta.get("implementation") != digest(Path(__file__))
        or meta.get("cv") != cv2.__version__
        or meta.get("sklearn") != sklearn.__version__
        or (manifest is not None and meta.get("manifest") != digest(manifest))
    ):
        raise ValueError("Stale or incompatible contact features")
    return digest(path)


@lru_cache(maxsize=1)
def classifier(path):
    # One fit per worker, no Python object deserialization or device-dependent weights.
    validate_features(path)
    with np.load(path, allow_pickle=False) as ar:
        return train(ar["ipa"], ar["noto"])


def pressure(shape, items, probabilities, actual):
    support = np.zeros(shape, dtype=np.float32)
    for (_, i, j, (v, u, d)), p in zip(items, probabilities, strict=True):
        if p >= CUTOFF and actual[i] and actual[i] == actual[j]:
            support[v, u] = np.maximum(support[v, u], np.clip((10.0 - d) / 4.5, 0, 1))
    return support


def separates(actual, new):
    """Resolve a contact without replacing it with a different accidental join."""
    if len(new) != len(actual) or (new == 0).any() or pairs(actual) <= pairs(new):
        return False
    groups = {}
    return all(
        not a or groups.setdefault(b, a) == a for a, b in zip(actual, new, strict=True)
    )


def refine(source, raw, original, features):
    """Retry a high-confidence accidental join while retaining the original mask check."""
    if __package__:
        from .gothic_regular import validate
    else:
        from gothic_regular import validate
    if original.glyph is None or original.params.get("image") != "standard":
        return original
    before = components(source, False)
    if np.count_nonzero(before[1] >= 20) < 2:
        return original
    initial = render(compile_face([original.glyph]), 1)
    actual = assign(before, initial)
    if not pairs(actual):
        return original
    data = regions(source)
    if not data or not data[1]:
        return original
    items = data[1]
    model = classifier(features)
    x = np.asarray([it[0] for it in items], dtype=np.float32)
    with threadpool_limits(limits=1):
        confidence = model.predict_proba(x)[:, 1]
    support = pressure(source.shape, items, confidence, actual)
    if not support.any():
        return original
    amount = cv2.GaussianBlur(support, (0, 0), 1.45)
    amount = np.clip(amount * 1.5 * (1 - 0.85 * source / 255.0), 0, 1)
    img = stabilize(source, raw)
    filtered = cv2.subtract(img, np.rint(amount * LEVEL).astype(np.uint8))
    r = resolve(source, filtered, padded=False, cut=120.0)
    if r.glyph is None:
        return original
    got = render(compile_face([r.glyph]), 1)
    if validate(source, got) or fit_error(original.target, got):
        return original
    new = assign(before, got)
    if not separates(actual, new) or soft_iou(got, initial) < 0.972:
        return original
    if compare_components(
        components(initial, True), components(got, True), True
    ).merged:
        return original
    r.params.update(
        image="separated",
        original_iou=soft_iou(got, original.target),
        joins_before=pairs(actual),
        joins_after=pairs(new),
    )
    return r


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    prepare(args.data, args.out, args.workers)


if __name__ == "__main__":
    main()
