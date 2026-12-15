"""Audit component mergers, splits and lost counters in vector or bitmap proofs.

Paths are normalized with the nonzero fill rule. The 'vector' counts include
tiny contour fragments, the 'substantial' counts drop fragments below 0.01%
of the em square. Spatial correspondences are assessed on re-rendered ink.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

import cv2
from fontTools.ttLib import TTFont
import numpy as np

from metrics import topology
from outline_data import FAMILIES, HENTA
from print_data import Face, KANA
from sources import ROOT, FACES, fonts


def rings(path):
    import pathops

    # On integer paths Skia occasionally encounters a degeneracy on an
    # axis-aligned segment. A rigid rotation preserves winding and areas.
    for angle in (0.0, 0.17, 0.49, 1.064):
        c, s = np.cos(angle), np.sin(angle)
        work = path if not angle else path.transform(c, s, -s, c)
        try:
            result = pathops.simplify(work, clockwise=True)
            return [[int(t.clockwise), t.area] for t in result.contours]
        except pathops.PathOpsError:
            if angle == 1.064:
                raise


def outline(gs, glyph, upm):
    import pathops

    path = pathops.Path()
    gs[glyph].draw(path.getPen(glyphSet=gs))
    sizes = np.array(rings(path), float).reshape(-1, 2)
    sizes[:, 1] *= (1000.0 / upm) ** 2
    keep = sizes[:, 1] >= 100.0
    ink = sizes[:, 0] == 1.0
    return np.array(
        [ink.sum(), (~ink).sum(), (ink & keep).sum(), (~ink & keep).sum(), (~keep).sum()]
    )


def groups(x, white=False):
    # Index 0 is everything excluded. For counters discard exterior white.
    padded = np.pad(x.astype(np.uint8), 1)
    n, a, stats, _ = cv2.connectedComponentsWithStats(
        1 - padded if white else padded, connectivity=4 if white else 8
    )
    ok = stats[:, cv2.CC_STAT_AREA] >= max(3.0, x.size * 0.0004)
    ok[0] = False
    if white:
        ok[a[0, 0]] = False
    return (ok.cumsum() * ok).astype("int32")[a]


def spatial(out, goal):
    # Correspondence requires at least one eighth of the smaller component.
    # Two different strokes can be both split and merged in the same letter.
    ans = {}
    for white in [False, True]:
        a = groups(out, white)
        b = groups(goal, white)
        n, m = int(a.max() + 1), int(b.max() + 1)
        common = np.bincount((a * m + b).ravel(), minlength=n * m).reshape(n, m)
        hits = common[1:, 1:] >= np.maximum(
            2.0, 0.125 * np.minimum(common.sum(1)[1:, None], common.sum(0)[None, 1:])
        )
        prop = hits.sum(1)
        ref = hits.sum(0)
        if not white:
            ans.update(
                merged=(prop >= 2).any(),
                split=(ref >= 2).any(),
                lost=(ref == 0).any(),
                added=(prop == 0).any(),
            )
        else:
            ans.update(lost_counter=(ref == 0).any(), extra_counter=(prop == 0).any())
    ans["gap_error"] = any(ans.values())
    return ans


def inspect(out, truth):
    raw = out >= 128
    actual = truth >= 128
    metrics = spatial(raw, actual)
    metrics["iou"] = np.sum(raw & actual) / max(1, np.sum(raw | actual))
    for t in (96, 128, 160):
        metrics["err" + str(t)] = topology(out >= t) != topology(truth >= t)
    return metrics


def inspect_font(job):
    import pathops

    name, original, model, weight, code, size = job
    a = Face(model, size, weight=weight)
    b = Face(original, size, weight=weight)
    with TTFont(model) as x, TTFont(original, fontNumber=0) as y:
        locations = {"wght": weight} if weight is not None else None
        gs = x.getGlyphSet(location=locations)
        gt = y.getGlyphSet(location=locations)
        src, tgt = x.getBestCmap(), y.getBestCmap()
        report = []
        for u in code:
            try:
                pred = outline(gs, src[u], x["head"].unitsPerEm)
                ref = outline(gt, tgt[u], y["head"].unitsPerEm)
                info = inspect(a.draw(chr(u)), b.draw(chr(u)))
                info.update(
                    vector=(pred[:2] != ref[:2]).any(),
                    substantial=(pred[2:4] != ref[2:4]).any(),
                    vector_ink=pred[0] != ref[0],
                    vector_white=pred[1] != ref[1],
                    tiny_pred=pred[4] > 0,
                    tiny_true=ref[4] > 0,
                )
                report.append(dict(code=int(u), values={k: float(v) for k, v in info.items()}))
            except pathops.PathOpsError as err:
                report.append(dict(code=int(u), error=str(err)))
    print(name, weight, len(report), flush=True)
    return name, weight, report


def summary(rows):
    good = [r["values"] for r in rows if "values" in r]
    keys = list(good[0])
    return dict(
        n=len(good),
        failed=len(rows) - len(good),
        **{k: round(float(np.mean([g[k] for g in good])), 6) for k in keys},
    )


def run(a):
    jobs = []
    root, src = a.root, fonts(a.root)
    if a.compound:
        folder = a.folder or root / "cubic-test"
        for j, name in enumerate(["Sans", "Serif"]):
            font = folder / "fonts" / ("InkLabCompose" + name + ".otf")
            with TTFont(font) as f:
                codes = sorted(set(f.getBestCmap()) - {32})
            jobs.append((name, src[FACES["content"][j]], font, None, codes, a.size))
    else:
        folder = a.folder or root / "graph-axis-test"
        names = [p for p in sorted((folder / "fonts").glob("*-VF.ttf"))]
        assert len(names) == len(FAMILIES)
        for w in a.weights:
            for i, name in enumerate(FAMILIES):
                with np.load(folder / (name + ".npz")) as v:
                    codes = v["codes"].tolist()
                jobs.append((name, src[name + "[wght]"], names[i], w, codes, a.size))
    stats = {}
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        for name, w, result in ex.map(inspect_font, jobs):
            key = str(w or "regular")
            stats.setdefault(key, {})[name] = result
    out = folder / ("structure-" + str(a.size))
    out.mkdir(exist_ok=True)
    (out / "detail.json").write_text(json.dumps(stats, separators=(",", ":")))
    reported = {}
    for key, data in stats.items():
        groups = {name: summary(t) for name, t in data.items()}
        rows = [e for part in data.values() for e in part]
        groups["all"] = summary(rows)
        if not a.compound:
            groups["kanji"] = summary(
                [
                    e
                    for name, t in data.items()
                    for e in t
                    if name != FAMILIES[HENTA] and chr(e["code"]) not in KANA
                ]
            )
            groups["kana"] = summary(
                [e for t in data.values() for e in t if chr(e["code"]) in KANA]
            )
        reported[key] = groups
        print(key, groups["all"])
    (out / "summary.json").write_text(json.dumps(reported, indent=1) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--compound", action="store_true")
    p.add_argument("--folder", type=Path)
    p.add_argument("--weights", type=int, nargs="+", default=[400, 550, 700, 900])
    p.add_argument("--size", type=int, default=256)
    p.add_argument("--workers", type=int, default=3)
    run(p.parse_args())
