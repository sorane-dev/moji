"""Constrain near-contact on rings under quantized point motion."""

import numpy as np


def collision_groups(item, value, weight):
    """Group the vertices around a rounding contact, including separate rings."""
    import shapely as shp
    from motion_select import scaled
    from outline_health import basis
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    start = item.handles[item.segments[:, 0]]
    end = item.handles[item.segments[:, -1]]
    assert np.array_equal(start, np.arange(len(start)))
    samples = basis(32, True)
    for radius in (2.0, 6.0, 18.0, 50.0):
        hit = set()
        for w in (weight, weight + 1, weight - 1, 300, 500, 600, 700):
            if not 300 <= w <= 700:
                continue
            xy = item.base + item.extend(scaled(value, w))
            paths = shp.linestrings(samples @ xy[item.segments])
            a, b = shp.STRtree(paths).query(paths, predicate="dwithin", distance=radius)
            mask = (a < b) & (start[a] != end[b]) & (start[b] != end[a])
            hit.update(zip(a[mask].tolist(), b[mask].tolist(), strict=True))
            hit.update((i, i) for i in np.flatnonzero(~shp.is_simple(paths)))
        if not hit:
            continue
        src = []
        dst = []
        for i, j in hit:
            src.extend((i, j, i))
            dst.extend((end[i], end[j], j))
        matrix = coo_matrix((np.ones(len(src)), (src, dst)), (len(start), len(start)))
        n, labels = connected_components(matrix, directed=False)
        sums = np.zeros((n, 3, 2))
        np.add.at(sums, labels, value)
        grouped = (sums / np.bincount(labels)[:, None, None])[labels]
        yield f"contact-{radius}", grouped
