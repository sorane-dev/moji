"""Compare every visible Duo MJ Regular outline to the unmodified original."""

import argparse
from collections import defaultdict
from pathlib import Path

import freetype as ft
import numpy as np
from fontTools.ttLib import TTFont

from duo_master import SPACES, TOTAL, paths
from pan_open_check import equivalent, signature, soft
from pan_package import guard
from pan_plan import digest, reach, store
from pan_trace import mask


def inspect(root, pub, out):
    original, _, _ = paths(root)
    candidate = pub / "Duo/BunsenMinchoDuo-MJ.otf"
    groups = defaultdict(set)
    with TTFont(candidate, lazy=True) as f:
        for key, gid in reach(f).items():
            groups[key[0]].add(gid)
    a, b = [ft.Face(str(path)) for path in (original, candidate)]
    guard(a.num_glyphs == b.num_glyphs == TOTAL, "incorrect coverage")
    scores = {}
    reference, rendered = {}, {}
    for size in (24, 128):
        data = {}
        for gid in range(1, TOTAL):
            if gid in SPACES:
                continue
            x, y = mask(a, gid, size), mask(b, gid, size)
            data[gid] = soft(x, y)
            if size == 128:
                reference[gid] = signature(x)
                rendered[gid] = signature(y)
        values = np.array(list(data.values()))
        scores[size] = {
            "mean": float(values.mean()),
            "p01": float(np.quantile(values, 0.01)),
            "min": float(values.min()),
            "worst": sorted(data, key=data.get)[:20],
        }
        print(size, len(data), scores[size], flush=True)
    pairs = {k: v for k, v in groups.items() if len(v) > 1}
    old = equivalent(pairs, reference)
    new = equivalent(pairs, rendered)
    result = {
        "source": digest(original),
        "regular": digest(candidate),
        "count": len(rendered),
        "scores": scores,
        "comparison": "FreeType unhinted, grayscale IoU, all visible glyphs",
        "variant_groups": len(pairs),
        "same_before": len(old),
        "same_after": len(new),
        "new_identical_pairs": sorted(new - old),
    }
    store(out, result)
    guard(
        len(rendered) == TOTAL - 1 - len(SPACES) and not result["new_identical_pairs"], "inspect variants"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("pub", type=Path)
    p.add_argument("out", type=Path)
    inspect(**vars(p.parse_args()))
