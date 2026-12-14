"""Reference-dependent targets for training or auditing a proofreader.

The reference mask is available ONLY here, after the proposals and their
features have been computed. A defect is a disagreement of significant
components. The designated site is a reproducible proxy, not a human label.
"""

import cv2
import numpy as np
from structure import groups

ISSUES = ("merged", "split", "lost", "added", "lost_counter", "extra_counter")


def position(mask):
    # Point inside a set nearest its area centroid, even for loops.
    y, x = np.where(mask)
    j = ((x - x.mean()) ** 2 + (y - y.mean()) ** 2).argmin()
    return [int(x[j]) - 1, int(y[j]) - 1]


def junction(a, b):
    # A bridge or break: pick a nearest pair of points in the two
    # correspondences, selecting a central example on a long shared edge.
    dist, indices = cv2.distanceTransformWithLabels(
        (~a).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
    )
    idx = np.column_stack(np.where(a))
    targets = np.column_stack(np.where(b))
    score = dist[b]
    near = score <= score.min() + 0.36
    pairs = idx[indices[b][near] - 1] + targets[near]
    return (np.rint(0.5 * np.median(pairs, axis=0)).astype(int)[::-1] - 1).tolist()


def sites(out, truth):
    locations = []
    for white in [False, True]:
        a = groups(out, white)
        b = groups(truth, white)
        n, m = int(a.max() + 1), int(b.max() + 1)
        common = np.bincount((a * m + b).ravel(), minlength=n * m).reshape(n, m)
        hits = common[1:, 1:] >= np.maximum(
            2.0, 0.125 * np.minimum(common.sum(1)[1:, None], common.sum(0)[None, 1:])
        )
        for i in (0, 1):
            matrix, base, other = (hits, a, b) if i == 0 else (hits.T, b, a)
            counts = matrix.sum(1)
            for row in np.where(counts == 0)[0]:
                name = (("added", "lost"), ("extra_counter", "lost_counter"))[int(white)][i]
                locations.append((name, *position(base == row + 1)))
            if white:
                continue
            for row in np.where(counts >= 2)[0]:
                # Multiple-way merges have more than one true join. Select
                # nearest pairs by a small minimum spanning tree.
                labels = np.where(matrix[row])[0] + 1
                areas = [(base == row + 1) & (other == label) for label in labels]
                chosen = [0]
                rest = list(range(1, len(labels)))
                while rest:
                    q = areas[chosen[0]]
                    for j in chosen[1:]:
                        q = q | areas[j]
                    d = cv2.distanceTransform((~q).astype(np.uint8), cv2.DIST_L2, 5)
                    k = min(rest, key=lambda j: d[areas[j]].min())
                    locations.append((("merged", "split")[i], *junction(q, areas[k])))
                    rest.remove(k)
                    chosen.append(k)
    return locations


def scores(img, truth):
    a = img >= 128
    b = truth >= 128
    points = sites(a, b)
    return dict(
        sites=points,
        iou=float(np.sum(a & b) / max(1, np.sum(a | b))),
        area_pp=abs(float(a.mean() - b.mean())) * 100,
        black_pp=abs(float(img.mean() - truth.mean())) / 2.55,
    )


def grid(points, size=8):
    result = np.zeros((size, size), np.float32)
    for _, x, y in points:
        result[min(size - 1, max(0, y * size // 128)), min(size - 1, max(0, x * size // 128))] = 1.0
    return result


def validate(out, truth):
    from structure import spatial

    for a, b in zip(out, truth, strict=True):
        ref = spatial(a >= 128, b >= 128)
        labels = sites(a >= 128, b >= 128)
        assert ref["gap_error"] == bool(labels)
        for k in ISSUES:
            assert ref[k] == any(loc[0] == k for loc in labels)
        assert all(min(x, y) >= 0 and max(x, y) < 128 for _, x, y in labels)
