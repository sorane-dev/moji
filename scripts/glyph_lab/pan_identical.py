"""Check actual compiled outlines for merges of visibly distinct variants.

Only compare distinct glyph IDs sharing a base scalar. Logged similarities
are soft raster IoUs at identical origin and scale, without clipping to em.
If a renderer runs out of raster cells, retry both fonts on a smaller grid.
"""

import argparse
from itertools import combinations
from pathlib import Path

import freetype as ft
import numpy as np
from pan_font import prefix
from pan_open_check import aligned, soft
from pan_plan import GROUPS, digest, read, sources, store
from pan_trace import mask
from pan_variants import families


def ink_pair(f, i, j, size):
    a, b = aligned(mask(f, i, size), mask(f, j, size))
    d = np.abs(a.astype(np.int16) - b)
    return [
        round(1 - float(d.sum()) / max(1, int(np.maximum(a, b).sum())), 8),
        int(np.count_nonzero(d)),
        int(np.count_nonzero((a >= 128) != (b >= 128))),
    ]


def compare(old, new, i, j):
    for size in (2000, 1536, 1024, 768, 512):
        try:
            before = ink_pair(old, i, j, size)
            after = ink_pair(new, i, j, size)
            return dict(size=size, before=before, after=after)
        except ft.FT_Exception as e:
            if e.errcode != 98:
                raise
    raise ValueError(f"cannot check {i}, {j}")


def scan(root, style, group, variable):
    path = root / f"pan/plan-{group}.json"
    font = root / "pan" / style / "fonts" / (prefix(style, group) + ("-VF" if variable else "") + ".otf")
    info = read(font.with_suffix(".json"))
    if info["sha"] != digest(font) or info["plan"] != digest(path):
        raise ValueError("wrong edition")
    compare_files(path, font, sources(root)[style], style, group, variable, font.with_suffix(".variants.json"))


def compare_files(path, font, previous, style, group, variable, output):
    """Compare a final font without staging it as an older study build."""
    groups = families(read(path)["rows"])
    prev = ft.Face(str(previous), index=GROUPS.index(group))
    f = ft.Face(str(font))
    if variable:
        f.set_var_design_coords([400])
    tested = set()
    near = []
    collapsed = []
    exact = []
    for cp, gids in groups.items():
        src = {i: mask(prev, i, 128) for i in gids}
        dst = {i: mask(f, i, 128) for i in gids}
        for i, j in combinations(gids, 2):
            if (i, j) in tested:
                continue
            tested.add((i, j))
            new = soft(dst[i], dst[j])
            if new < 0.99:
                continue
            before = soft(src[i], src[j])
            if new == 1:
                exact.append([i, j])
            if before < new - 0.0000001:
                detail = compare(prev, f, i, j)
                r = dict(base=cp, i=i, j=j, old=before, new=new, detail=detail)
                near.append(r)
                if detail["after"][0] > 0.995 and detail["before"][0] < 0.99:
                    collapsed.append(r)
    report = dict(
        font=digest(font),
        reference=digest(previous),
        groups=len(groups),
        tested=len(tested),
        same128=exact,
        changed=near,
        collapsed=collapsed,
    )
    store(output, report)
    print(
        "variants",
        style,
        group,
        len(groups),
        len(tested),
        len(exact),
        len(near),
        "collapsed",
        len(collapsed),
        [(q["i"], q["j"]) for q in collapsed[:20]],
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("style", choices=["Mincho", "Gothic"])
    p.add_argument("group", choices=GROUPS)
    p.add_argument("--variable", action="store_true")
    scan(**vars(p.parse_args()))
